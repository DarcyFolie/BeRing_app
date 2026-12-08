"""
`GET|POST /retour/{jeton}` — la page du retour après une rencontre (§ 7.4) :
sans compte, sur mobile, en trente secondes. Le jeton du lien EST
l'autorisation : la page ne fuit ni par le Referer, ni dans un cache, ni chez
un moteur de recherche (en-têtes ci-dessous), et ne charge rien d'ailleurs.
"""
from __future__ import annotations

from html import escape
from urllib.parse import parse_qs

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from bering.db.models import Match, Member
from bering.services import membres, retours

router = APIRouter()

ENTETES = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
                               "form-action 'self'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
}

PAGE = {
    "fr": {"titre": "Votre rencontre", "avec": "Votre rencontre avec {autre}",
           "lieu": "La rencontre a-t-elle eu lieu ?", "oui": "Oui", "non": "Non",
           "note": "Était-elle utile ?", "aide": "1 = pas utile · 5 = très utile",
           "commentaire": "Un mot ? (facultatif — seule l'équipe de BeRing le lira)",
           "envoyer": "Envoyer", "merci": "Merci ! Votre retour aide BeRing à mieux choisir.",
           "modifier": "Vous pouvez encore le modifier avec le même lien.",
           "invalide": "Ce lien n'est plus valide.", "manque": "Dites-nous si elle a eu lieu."},
    "nl": {"titre": "Uw ontmoeting", "avec": "Uw ontmoeting met {autre}",
           "lieu": "Heeft de ontmoeting plaatsgevonden?", "oui": "Ja", "non": "Nee",
           "note": "Was ze nuttig?", "aide": "1 = niet nuttig · 5 = heel nuttig",
           "commentaire": "Nog iets kwijt? (optioneel — enkel het BeRing-team leest het)",
           "envoyer": "Versturen", "merci": "Bedankt! Uw feedback helpt BeRing beter te kiezen.",
           "modifier": "U kunt het nog aanpassen met dezelfde link.",
           "invalide": "Deze link is niet meer geldig.",
           "manque": "Laat ons weten of ze heeft plaatsgevonden."},
    "en": {"titre": "Your meeting", "avec": "Your meeting with {autre}",
           "lieu": "Did the meeting take place?", "oui": "Yes", "non": "No",
           "note": "Was it useful?", "aide": "1 = not useful · 5 = very useful",
           "commentaire": "Anything to add? (optional — only the BeRing team will read it)",
           "envoyer": "Send", "merci": "Thank you! Your feedback helps BeRing choose better.",
           "modifier": "You can still change it with the same link.",
           "invalide": "This link is no longer valid.", "manque": "Tell us whether it took place."},
}

STYLE = """body{font-family:system-ui,sans-serif;max-width:30rem;margin:0 auto;padding:1.5rem;
color:#1b1b1b;line-height:1.5}h1{font-size:1.3rem}fieldset{border:0;padding:0;margin:1.2rem 0}
legend{font-weight:600;margin-bottom:.4rem}label{display:inline-block;margin:.2rem .8rem .2rem 0;
font-size:1.05rem}textarea{width:100%;min-height:5rem;font:inherit;padding:.5rem;
box-sizing:border-box}button{font:inherit;font-size:1.05rem;padding:.7rem 1.4rem;border:0;
border-radius:.5rem;background:#1f4e79;color:#fff}.aide{color:#555;font-size:.9rem}
.erreur{color:#a40000}"""


def _page(langue: str, corps: str, statut: int = 200) -> HTMLResponse:
    titre = PAGE[langue]["titre"]
    html = (f'<!doctype html><html lang="{langue}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{escape(titre)} — BeRing</title><style>{STYLE}</style></head>"
            f"<body>{corps}</body></html>")
    return HTMLResponse(html, status_code=statut, headers=ENTETES)


def _formulaire(langue: str, autre: str, jeton: str, erreur: str = "") -> str:
    x = PAGE[langue]
    notes = "".join(f'<label><input type="radio" name="note" value="{n}"> {n}</label>'
                    for n in range(1, 6))
    return (f"<h1>{escape(x['avec'].format(autre=autre))}</h1>"
            + (f'<p class="erreur">{escape(erreur)}</p>' if erreur else "")
            + f'<form method="post" action="/retour/{escape(jeton)}">'
            f"<fieldset><legend>{escape(x['lieu'])}</legend>"
            f'<label><input type="radio" name="lieu" value="oui" required> {escape(x["oui"])}'
            f'</label><label><input type="radio" name="lieu" value="non"> {escape(x["non"])}'
            f"</label></fieldset>"
            f"<fieldset><legend>{escape(x['note'])}</legend>{notes}"
            f'<div class="aide">{escape(x["aide"])}</div></fieldset>'
            f'<fieldset><legend>{escape(x["commentaire"])}</legend>'
            f'<textarea name="commentaire" maxlength="1000"></textarea></fieldset>'
            f"<button type=\"submit\">{escape(x['envoyer'])}</button></form>")


async def _contexte(request: Request, jeton: str):
    """(session ouverte, retour verrouillé, langue, nom de l'autre) — ou None si le lien est mort."""
    ctx = request.app.state.ctx
    session = ctx.sessions()
    retour = await retours.par_jeton(session, jeton)
    if retour is None:
        await session.close()
        return None
    membre = await session.get(Member, retour.member_id)
    match = await session.get(Match, retour.match_id)
    assert membre is not None and match is not None
    autre = await session.get(Member, match.member_b_id if match.member_a_id == membre.id
                              else match.member_a_id)
    return session, retour, membres.langue(membre), membres.nom_complet(autre)


@router.get("/retour/{jeton}")
async def afficher(jeton: str, request: Request) -> HTMLResponse:
    trouve = await _contexte(request, jeton)
    if trouve is None:
        return _page("fr", f"<p>{escape(PAGE['fr']['invalide'])}</p>", 404)
    session, _retour, langue, autre = trouve
    await session.close()
    return _page(langue, _formulaire(langue, autre, jeton))


@router.post("/retour/{jeton}")
async def repondre(jeton: str, request: Request) -> HTMLResponse:
    corps = (await request.body())[:16_000].decode("utf-8", "replace")
    champs = {k: v[0] for k, v in parse_qs(corps).items()}
    trouve = await _contexte(request, jeton)
    if trouve is None:
        return _page("fr", f"<p>{escape(PAGE['fr']['invalide'])}</p>", 404)
    session, retour, langue, autre = trouve
    try:
        lieu = champs.get("lieu")
        if lieu not in ("oui", "non"):
            return _page(langue, _formulaire(langue, autre, jeton, PAGE[langue]["manque"]), 400)
        note = champs.get("note", "")
        retours.enregistrer(retour, eu_lieu=lieu == "oui",
                            note=int(note) if note.isdigit() else None,
                            commentaire=champs.get("commentaire", ""))
        await session.commit()
    finally:
        await session.close()
    x = PAGE[langue]
    return _page(langue, f"<h1>{escape(x['merci'])}</h1><p>{escape(x['modifier'])}</p>")
