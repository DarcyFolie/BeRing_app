"""
`GET /appel/{code}` — la salle d'appel, comme un vrai appel (Meet, Teams) :
une salle d'attente (votre aperçu, micro et caméra), puis l'écran d'appel —
BeRing en grand, votre vignette en bas à droite (caméra, ou vos initiales),
les sous-titres en direct, une barre de boutons (micro, caméra, sous-titres,
messages, raccrocher) — et un écran de fin.
`WS /appel/{code}/ws` — la ligne : du PCM 16 kHz monte, du PCM 24 kHz descend,
et quelques messages JSON (partie, texte, fin ; `ecrit` et `raccrocher` montent).

La caméra ne quitte JAMAIS le navigateur : elle sert à l'aperçu, rien n'est
envoyé. Le code du lien EST l'autorisation (comme pour les retours) : la page
ne fuit ni par le Referer, ni dans un cache, ni chez un moteur de recherche, et
ne charge rien d'ailleurs. La ligne n'accepte que la page de NOTRE adresse
(en-tête Origin) : un autre site ne peut pas l'ouvrir avec un code volé.
"""
from __future__ import annotations

import json
from html import escape
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Request, WebSocket
from fastapi.responses import HTMLResponse
from starlette.websockets import WebSocketDisconnect, WebSocketState

from bering.db.models import Member
from bering.services import appels, membres

router = APIRouter()

ENTETES = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
                               "img-src 'self' data:; connect-src 'self'; "
                               "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    # La caméra sert l'aperçu, dans le navigateur seulement.
    "Permissions-Policy": "microphone=(self), camera=(self)",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
}

# Les textes de la salle ; la page les lit dans un bloc JSON (aucun script en ligne).
NOMS_LANGUES = {"fr": "Français", "nl": "Nederlands", "en": "English"}
TEXTES = {
    "fr": {"titre": "Appel avec BeRing", "langue": "Langue de l'appel", "pret": "Prêt pour votre appel ?",
           "avant": "Une dizaine de minutes avec BeRing, en trois temps. Votre micro sera "
                    "demandé ; la caméra est facultative et ne quitte pas votre écran.",
           "entrer": "Commencer l'appel", "connexion": "Connexion…",
           "ecoute": "vous écoute", "parle": "parle", "vous": "Vous",
           "raccrocher": "Raccrocher", "micro_off": "Couper le micro",
           "micro_on": "Réactiver le micro", "camera_on": "Activer la caméra",
           "camera_off": "Désactiver la caméra", "soustitres": "Sous-titres",
           "messages": "Messages et transcription", "fermer": "Fermer",
           "ecrire": "Écrire à BeRing…", "envoyer": "Envoyer",
           "vide": "La transcription de l'appel s'affiche ici. Vous pouvez aussi écrire à "
                   "BeRing si vous ne pouvez pas parler.",
           "muet": "Votre micro est coupé",
           "parties": ["Accueil", "Vos nouvelles", "Vos questions"],
           "fini": "Appel terminé", "duree": "Durée",
           "fin_termine": "Merci ! La suite se passe sur WhatsApp.",
           "fin_raccroche": "Merci, à bientôt sur WhatsApp.",
           "fin_temps": "Le temps de l'appel est écoulé. Merci, à bientôt sur WhatsApp.",
           "fin_indisponible": "La voix de BeRing n'est pas disponible pour l'instant. "
                               "Réessayez plus tard avec le même lien.",
           "fin_deja_en_ligne": "Cet appel est déjà ouvert sur un autre écran.",
           "fin_introuvable": "Ce lien n'est plus valide.",
           "coupe": "La connexion a été perdue.", "reprendre": "Reprendre l'appel",
           "micro": "Le micro est nécessaire pour l'appel. Autorisez-le, puis réessayez.",
           "camera_refusee": "La caméra n'est pas disponible.",
           "invalide": "Ce lien n'est plus valide. Demandez-en un nouveau à BeRing sur "
                       "WhatsApp."},
    "nl": {"titre": "Gesprek met BeRing", "langue": "Taal van het gesprek", "pret": "Klaar voor uw gesprek?",
           "avant": "Een tiental minuten met BeRing, in drie delen. Uw microfoon wordt "
                    "gevraagd; de camera is optioneel en verlaat uw scherm niet.",
           "entrer": "Gesprek starten", "connexion": "Verbinden…",
           "ecoute": "luistert", "parle": "spreekt", "vous": "U",
           "raccrocher": "Ophangen", "micro_off": "Microfoon uitzetten",
           "micro_on": "Microfoon aanzetten", "camera_on": "Camera aanzetten",
           "camera_off": "Camera uitzetten", "soustitres": "Ondertitels",
           "messages": "Berichten en transcriptie", "fermer": "Sluiten",
           "ecrire": "Schrijf aan BeRing…", "envoyer": "Versturen",
           "vide": "De transcriptie van het gesprek verschijnt hier. U kunt BeRing ook "
                   "schrijven als u niet kunt spreken.",
           "muet": "Uw microfoon staat uit",
           "parties": ["Welkom", "Uw nieuws", "Uw vragen"],
           "fini": "Gesprek beëindigd", "duree": "Duur",
           "fin_termine": "Bedankt! Het vervolg gebeurt via WhatsApp.",
           "fin_raccroche": "Bedankt, tot binnenkort op WhatsApp.",
           "fin_temps": "De tijd is om. Bedankt, tot binnenkort op WhatsApp.",
           "fin_indisponible": "De stem van BeRing is momenteel niet beschikbaar. "
                               "Probeer later opnieuw met dezelfde link.",
           "fin_deja_en_ligne": "Dit gesprek is al geopend op een ander scherm.",
           "fin_introuvable": "Deze link is niet meer geldig.",
           "coupe": "De verbinding is verbroken.", "reprendre": "Gesprek hervatten",
           "micro": "De microfoon is nodig voor het gesprek. Sta hem toe en probeer opnieuw.",
           "camera_refusee": "De camera is niet beschikbaar.",
           "invalide": "Deze link is niet meer geldig. Vraag BeRing op WhatsApp om een nieuwe."},
    "en": {"titre": "Call with BeRing", "langue": "Call language", "pret": "Ready for your call?",
           "avant": "About ten minutes with BeRing, in three parts. Your microphone will be "
                    "requested; the camera is optional and never leaves your screen.",
           "entrer": "Start the call", "connexion": "Connecting…",
           "ecoute": "is listening", "parle": "is speaking", "vous": "You",
           "raccrocher": "Hang up", "micro_off": "Mute microphone",
           "micro_on": "Unmute microphone", "camera_on": "Turn camera on",
           "camera_off": "Turn camera off", "soustitres": "Captions",
           "messages": "Messages and transcript", "fermer": "Close",
           "ecrire": "Write to BeRing…", "envoyer": "Send",
           "vide": "The call transcript appears here. You can also write to BeRing if you "
                   "can't speak.",
           "muet": "Your microphone is off",
           "parties": ["Welcome", "Your news", "Your questions"],
           "fini": "Call ended", "duree": "Duration",
           "fin_termine": "Thank you! We'll continue on WhatsApp.",
           "fin_raccroche": "Thank you, talk soon on WhatsApp.",
           "fin_temps": "Time is up. Thank you, talk soon on WhatsApp.",
           "fin_indisponible": "BeRing's voice is not available right now. "
                               "Try again later with the same link.",
           "fin_deja_en_ligne": "This call is already open on another screen.",
           "fin_introuvable": "This link is no longer valid.",
           "coupe": "The connection was lost.", "reprendre": "Resume the call",
           "micro": "The microphone is needed for the call. Allow it, then try again.",
           "camera_refusee": "The camera is not available.",
           "invalide": "This link is no longer valid. Ask BeRing on WhatsApp for a new one."},
}

# Les icônes de la barre d'appel (traits simples, couleur du texte).
_I = ('<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" fill="none" '
      'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">')
ICONES = {
    "micro": _I + '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0'
                  'M12 18v3"/></svg>',
    "micro_off": _I + '<path d="M9 9V6a3 3 0 0 1 5.6-1.5M15 10v1a3 3 0 0 1-4.4 2.6M5 11a7 7 0 0 '
                      '0 11.3 5.5M19 11a7 7 0 0 1-.6 2.8M12 18v3M3 3l18 18"/></svg>',
    "camera": _I + '<rect x="3" y="6" width="13" height="12" rx="2"/><path d="M16 10l5-3v10l-5-3z'
                   '"/></svg>',
    "camera_off": _I + '<path d="M16 16v1a1 1 0 0 1-1 1H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h1M10 '
                       '6h5a1 1 0 0 1 1 1v3l5-3v10M3 3l18 18"/></svg>',
    "cc": _I + '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M10 10.5a2 2 0 1 0 0 '
               '3M16 10.5a2 2 0 1 0 0 3"/></svg>',
    "messages": _I + '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>',
    "raccrocher": ('<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" fill="currentColor">'
                   '<path d="M12 9c-2.7 0-5.2.6-7.4 1.8-.6.3-.9 1-.8 1.7l.4 2.1c.1.7.8 1.1 1.5 '
                   '1l2.6-.6c.6-.1 1-.7 1-1.3v-1.6c1.7-.5 3.7-.5 5.4 0v1.6c0 .6.4 1.2 1 1.3l2.6.6c.7'
                   '.1 1.4-.3 1.5-1l.4-2.1c.1-.7-.2-1.4-.8-1.7C17.2 9.6 14.7 9 12 9z"/></svg>'),
    "envoyer": _I + '<path d="M4 12l16-8-6 16-2-7z"/></svg>',
    "fermer": _I + '<path d="M6 6l12 12M18 6L6 18"/></svg>',
}

# Celui à qui l'on parle : le robot BeRing, en photo de profil, dans un cercle.
# Deux ondes l'entourent et vivent avec les voix (orange : BeRing ; indigo : vous).
ROBOT = """<div class="avatar">
<span class="onde onde-a" aria-hidden="true"></span>
<span class="onde onde-b" aria-hidden="true"></span>
<div class="visage"><img src="/assets/bering-robot.jpg" alt="BeRing" width="512" height="512"></div>
</div>"""


def _initiales(membre: Member) -> str:
    noms = [n for n in (membre.first_name, membre.last_name) if n] or (
        (membre.wa_profile_name or "").split()[:2])
    return "".join(n.strip()[0] for n in noms if n.strip()).upper()[:2] or "?"


def _page(langue: str, corps: str, statut: int = 200, extra: dict[str, Any] | None = None
          ) -> HTMLResponse:
    # Les trois langues : on en change à l'écran sans recharger (l'appel tomberait).
    x = {"langue": langue, "textes": TEXTES} | (extra or {})
    # Du JSON dans un <script> : seul « </ » pourrait le refermer.
    textes = json.dumps(x, ensure_ascii=False).replace("</", "<\\/")
    html = (f'<!doctype html><html lang="{langue}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="robots" content="noindex, nofollow">'
            f"<title>{escape(TEXTES[langue]['titre'])}</title>"
            '<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">'
            '<link rel="stylesheet" href="/salle.css"></head>'
            f'<body>{corps}<script id="textes" type="application/json">{textes}</script>'
            '<script src="/salle.js" defer></script></body></html>')
    return HTMLResponse(html, status_code=statut, headers=ENTETES)


# `data-t` (texte) et `data-titre` (infobulle, lecteur d'écran) : la clé de TEXTES
# que salle.js relit quand on change de langue.
def _bouton(id_: str, icone: str, x: dict[str, Any], cle: str, classe: str = "") -> str:
    titre = escape(x[cle])
    return (f'<button type="button" class="rond {classe}" id="{id_}" data-titre="{cle}" '
            f'title="{titre}" aria-label="{titre}">{ICONES[icone]}</button>')


def _choix_langue(langue: str) -> str:
    options = "".join(f'<option value="{k}"{" selected" if k == langue else ""}>{nom}</option>'
                      for k, nom in NOMS_LANGUES.items())
    titre = escape(TEXTES[langue]["langue"])
    return (f'<select class="langue" data-titre="langue" title="{titre}" '
            f'aria-label="{titre}">{options}</select>')


def _salle(langue: str, initiales: str, prenom: str) -> str:
    x = TEXTES[langue]
    vignette = (f'<div class="vignette" id="moi"><video id="video" autoplay muted playsinline '
                f'hidden></video><div class="initiales" id="initiales">{escape(initiales)}</div>'
                f'<span class="nom-tuile"><span{"" if prenom else ' data-t="vous"'}>'
                f'{escape(prenom or x["vous"])}</span>'
                f'<span class="muet-ico" id="muet-ico" hidden>{ICONES["micro_off"]}</span>'
                f"</span></div>")
    parties = "".join(f'<li data-n="{i}">{escape(nom)}</li>'
                      for i, nom in enumerate(x["parties"], start=1))
    attente = (
        f'<section class="attente" id="attente">{_choix_langue(langue)}'
        f'<div class="apercu">{vignette}<div class="apercu-boutons">'
        f'{_bouton("a-micro", "micro", x, "micro_off")}'
        f'{_bouton("a-camera", "camera_off", x, "camera_on", "eteint")}</div></div>'
        f'<div class="accueil">{ROBOT}<h1 data-t="pret">{escape(x["pret"])}</h1>'
        f'<p class="aide" id="etat" data-t="avant">{escape(x["avant"])}</p>'
        f'<button type="button" class="btn entrer" id="entrer" data-t="entrer">'
        f'{escape(x["entrer"])}</button>'
        "</div></section>")
    appel = (
        '<section class="appel" id="appel" hidden>'
        '<header class="haut"><span class="titre-appel">BeRing</span>'
        '<span class="sep">·</span><span class="minuteur" id="minuteur">00:00</span>'
        f'<ol class="parties" id="parties">{parties}</ol>{_choix_langue(langue)}</header>'
        '<div class="scene"><div class="tuile principale" id="principale">'
        f'{ROBOT}<span class="nom-tuile">BeRing <span class="activite" id="activite">'
        f'{escape(x["connexion"])}</span></span>'
        '<div class="soustitres" id="soustitres" hidden></div>'
        '<div class="muet-bandeau" id="muet-bandeau" hidden>'
        f'{ICONES["micro_off"]} <span data-t="muet">{escape(x["muet"])}</span></div>'
        '<div class="avis" id="avis" role="status" hidden></div>'
        '</div><div class="place-moi" id="place-moi"></div></div>'
        f'<aside class="panneau" id="panneau" hidden data-titre="messages" aria-label="{escape(x["messages"])}">'
        f'<div class="panneau-haut"><h2 data-t="messages">{escape(x["messages"])}</h2>'
        f'{_bouton("fermer", "fermer", x, "fermer", "petit")}</div>'
        f'<div class="fil" id="fil" aria-live="polite">'
        f'<p class="vide" data-t="vide">{escape(x["vide"])}</p>'
        '</div><form class="ecrire" id="ecrire" autocomplete="off">'
        f'<input id="message" maxlength="500" data-titre="ecrire" placeholder="{escape(x["ecrire"])}" '
        f'aria-label="{escape(x["ecrire"])}">'
        f'<button type="submit" class="envoyer" data-titre="envoyer" aria-label="{escape(x["envoyer"])}">'
        f'{ICONES["envoyer"]}</button></form></aside>'
        '<footer class="barre">'
        f'{_bouton("micro", "micro", x, "micro_off")}'
        f'{_bouton("camera", "camera_off", x, "camera_on", "eteint")}'
        f'{_bouton("cc", "cc", x, "soustitres", "actif")}'
        f'{_bouton("bulle", "messages", x, "messages")}'
        f'<button type="button" class="raccrocher" id="raccrocher" data-titre="raccrocher" '
        f'title="{escape(x["raccrocher"])}" aria-label="{escape(x["raccrocher"])}">'
        f'{ICONES["raccrocher"]}</button></footer></section>')
    fin = ('<section class="fin" id="fin" hidden>'
           f'{ROBOT}<h1 id="fin-titre" data-t="fini">{escape(x["fini"])}</h1>'
           '<p class="aide" id="fin-texte"></p><p class="duree" id="fin-duree"></p>'
           f'<button type="button" class="btn entrer" id="reprendre" data-t="reprendre" hidden>'
           f'{escape(x["reprendre"])}</button></section>')
    return f'<main class="salle" data-etat="attente">{attente}{appel}{fin}</main>'


@router.get("/appel/{code}")
async def salle(code: str, request: Request) -> HTMLResponse:
    ctx = request.app.state.ctx
    async with ctx.sessions() as session:
        appel = await appels.par_code(session, code)
        membre = await session.get(Member, appel.member_id) if appel else None
    if appel is None or membre is None:
        return _page("fr", '<main class="salle" data-etat="fin"><section class="fin">'
                           f'{ROBOT}<p class="aide">{escape(TEXTES["fr"]["invalide"])}</p>'
                           "</section></main>", 404)
    langue = membres.langue(membre)
    prenom = membre.first_name or membre.wa_profile_name or ""
    return _page(langue, _salle(langue, _initiales(membre), prenom), extra={"icones": {
        k: ICONES[k] for k in ("micro", "micro_off", "camera", "camera_off")}})


class _NavigateurWS:
    """Le WebSocket de Starlette, vu comme un `appels.Navigateur`."""

    def __init__(self, ws: WebSocket):
        self.ws = ws

    async def recevoir(self) -> bytes | dict[str, Any] | None:
        try:
            message = await self.ws.receive()
        except (WebSocketDisconnect, RuntimeError):
            return None
        if message.get("type") == "websocket.disconnect":
            return None
        if message.get("bytes") is not None:
            return message["bytes"]
        texte = message.get("text") or ""
        try:
            donnees = json.loads(texte[:2000])
        except ValueError:
            return {}
        return donnees if isinstance(donnees, dict) else {}

    async def octets(self, donnees: bytes) -> None:
        try:
            await self.ws.send_bytes(donnees)
        except (WebSocketDisconnect, RuntimeError) as exc:
            raise appels.PageFermee from exc

    async def json(self, donnees: dict[str, Any]) -> None:
        try:
            await self.ws.send_text(json.dumps(donnees, ensure_ascii=False))
        except (WebSocketDisconnect, RuntimeError) as exc:
            raise appels.PageFermee from exc


def meme_origine(ws: WebSocket) -> bool:
    origine = ws.headers.get("origin")
    return bool(origine) and urlparse(origine).netloc == ws.headers.get("host")


@router.websocket("/appel/{code}/ws")
async def ligne(ws: WebSocket, code: str) -> None:
    ctx = ws.app.state.ctx
    if not meme_origine(ws):
        await ws.close(code=4403)
        return
    async with ctx.sessions() as session:
        appel = await appels.par_code(session, code)
    if appel is None:
        await ws.close(code=4404)
        return
    await ws.accept()
    # La langue choisie dans la salle d'attente (absente : celle du membre).
    choisie = ws.query_params.get("langue")
    await appels.Seance(ctx, appel.id, _NavigateurWS(ws),
                        langue=choisie if choisie in TEXTES else None).jouer()
    if ws.application_state == WebSocketState.CONNECTED:
        try:
            await ws.close()
        except RuntimeError:
            pass
