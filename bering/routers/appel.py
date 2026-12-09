"""
`GET /appel/{code}` — la salle d'appel : le logo, qui vit avec les voix, un
bouton pour raccrocher, la transcription si on veut la voir. Rien d'autre.
`WS /appel/{code}/ws` — la ligne : du PCM 16 kHz monte, du PCM 24 kHz descend,
et quelques messages JSON (partie, texte, fin).

Le code du lien EST l'autorisation (comme pour les retours) : la page ne fuit
ni par le Referer, ni dans un cache, ni chez un moteur de recherche, et ne
charge rien d'ailleurs. La ligne n'accepte que la page de NOTRE adresse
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
    "Permissions-Policy": "microphone=(self), camera=()",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "X-Robots-Tag": "noindex, nofollow",
}

# Les textes de la salle ; la page les lit dans un bloc JSON (aucun script en ligne).
TEXTES = {
    "fr": {"titre": "Appel avec BeRing", "entrer": "Commencer l'appel",
           "avant": "Une dizaine de minutes, en trois temps. Votre micro sera demandé.",
           "connexion": "Connexion…", "ecoute": "BeRing vous écoute", "parle": "BeRing parle",
           "raccrocher": "Raccrocher", "voir": "Afficher la transcription",
           "cacher": "Masquer la transcription", "vous": "Vous",
           "parties": ["Accueil", "Vos nouvelles", "Vos questions"],
           "fin_termine": "Merci ! L'appel est terminé. La suite se passe sur WhatsApp.",
           "fin_raccroche": "Appel terminé. Merci, à bientôt sur WhatsApp.",
           "fin_temps": "Le temps de l'appel est écoulé. Merci, à bientôt sur WhatsApp.",
           "fin_indisponible": "La voix de BeRing n'est pas disponible pour l'instant. "
                               "Réessayez plus tard avec le même lien.",
           "fin_deja_en_ligne": "Cet appel est déjà ouvert sur un autre écran.",
           "fin_introuvable": "Ce lien n'est plus valide.",
           "coupe": "La connexion a été perdue.", "reprendre": "Reprendre l'appel",
           "micro": "Le micro est nécessaire pour l'appel. Autorisez-le, puis réessayez.",
           "invalide": "Ce lien n'est plus valide. Demandez-en un nouveau à BeRing sur "
                       "WhatsApp."},
    "nl": {"titre": "Gesprek met BeRing", "entrer": "Gesprek starten",
           "avant": "Een tiental minuten, in drie delen. Uw microfoon wordt gevraagd.",
           "connexion": "Verbinden…", "ecoute": "BeRing luistert", "parle": "BeRing spreekt",
           "raccrocher": "Ophangen", "voir": "Transcriptie tonen",
           "cacher": "Transcriptie verbergen", "vous": "U",
           "parties": ["Welkom", "Uw nieuws", "Uw vragen"],
           "fin_termine": "Bedankt! Het gesprek is afgelopen. Het vervolg gebeurt via WhatsApp.",
           "fin_raccroche": "Gesprek beëindigd. Bedankt, tot binnenkort op WhatsApp.",
           "fin_temps": "De tijd is om. Bedankt, tot binnenkort op WhatsApp.",
           "fin_indisponible": "De stem van BeRing is momenteel niet beschikbaar. "
                               "Probeer later opnieuw met dezelfde link.",
           "fin_deja_en_ligne": "Dit gesprek is al geopend op een ander scherm.",
           "fin_introuvable": "Deze link is niet meer geldig.",
           "coupe": "De verbinding is verbroken.", "reprendre": "Gesprek hervatten",
           "micro": "De microfoon is nodig voor het gesprek. Sta hem toe en probeer opnieuw.",
           "invalide": "Deze link is niet meer geldig. Vraag BeRing op WhatsApp om een nieuwe."},
    "en": {"titre": "Call with BeRing", "entrer": "Start the call",
           "avant": "About ten minutes, in three parts. Your microphone will be requested.",
           "connexion": "Connecting…", "ecoute": "BeRing is listening",
           "parle": "BeRing is speaking", "raccrocher": "Hang up",
           "voir": "Show transcript", "cacher": "Hide transcript", "vous": "You",
           "parties": ["Welcome", "Your news", "Your questions"],
           "fin_termine": "Thank you! The call has ended. We'll continue on WhatsApp.",
           "fin_raccroche": "Call ended. Thank you, talk soon on WhatsApp.",
           "fin_temps": "Time is up. Thank you, talk soon on WhatsApp.",
           "fin_indisponible": "BeRing's voice is not available right now. "
                               "Try again later with the same link.",
           "fin_deja_en_ligne": "This call is already open on another screen.",
           "fin_introuvable": "This link is no longer valid.",
           "coupe": "The connection was lost.", "reprendre": "Resume the call",
           "micro": "The microphone is needed for the call. Allow it, then try again.",
           "invalide": "This link is no longer valid. Ask BeRing on WhatsApp for a new one."},
}

# Le logo du site (deux anneaux : celle qui cherche, celle qui aide), en grand.
LOGO = """<svg class="anneaux" viewBox="0 0 64 64" fill="none" aria-hidden="true">
<circle class="halo halo-a" cx="24" cy="32" r="15"/>
<circle class="halo halo-b" cx="40" cy="32" r="15"/>
<circle class="anneau anneau-a" cx="24" cy="32" r="15" stroke="#5B5CF6" stroke-width="5"/>
<circle class="anneau anneau-b" cx="40" cy="32" r="15" stroke="#FF6B3D" stroke-width="5"/>
<path class="anneau anneau-a" d="M32 19.3a15 15 0 0 1 0 25.4" stroke="#5B5CF6" stroke-width="5"/>
</svg>"""


def _page(langue: str, corps: str, statut: int = 200) -> HTMLResponse:
    x = TEXTES[langue]
    # Du JSON dans un <script> : seul « </ » pourrait le refermer.
    textes = json.dumps(x, ensure_ascii=False).replace("</", "<\\/")
    html = (f'<!doctype html><html lang="{langue}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="robots" content="noindex, nofollow">'
            f"<title>{escape(x['titre'])}</title>"
            '<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">'
            '<link rel="stylesheet" href="/salle.css"></head>'
            f'<body>{corps}<script id="textes" type="application/json">{textes}</script>'
            '<script src="/salle.js" defer></script></body></html>')
    return HTMLResponse(html, status_code=statut, headers=ENTETES)


def _salle(langue: str) -> str:
    x = TEXTES[langue]
    parties = "".join(f'<li data-n="{i}">{escape(nom)}</li>'
                      for i, nom in enumerate(x["parties"], start=1))
    return (f'<main class="salle" data-etat="attente">'
            f'<div class="logo-vivant">{LOGO}</div>'
            f'<p class="etat" id="etat" aria-live="polite">{escape(x["avant"])}</p>'
            f'<ol class="parties" id="parties">{parties}</ol>'
            f'<div class="actions">'
            f'<button type="button" class="btn entrer" id="entrer">{escape(x["entrer"])}</button>'
            f'<button type="button" class="btn raccrocher" id="raccrocher" hidden>'
            f'<span aria-hidden="true">✆</span> {escape(x["raccrocher"])}</button>'
            f'<button type="button" class="lien" id="voir" hidden>{escape(x["voir"])}</button>'
            f"</div>"
            f'<section class="transcription" id="transcription" hidden aria-live="polite">'
            f"</section></main>")


@router.get("/appel/{code}")
async def salle(code: str, request: Request) -> HTMLResponse:
    ctx = request.app.state.ctx
    async with ctx.sessions() as session:
        appel = await appels.par_code(session, code)
        membre = await session.get(Member, appel.member_id) if appel else None
    if appel is None or membre is None:
        return _page("fr", f'<main class="salle fini"><div class="logo-vivant">{LOGO}</div>'
                           f'<p class="etat">{escape(TEXTES["fr"]["invalide"])}</p></main>', 404)
    return _page(membres.langue(membre), _salle(membres.langue(membre)))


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
    await appels.Seance(ctx, appel.id, _NavigateurWS(ws)).jouer()
    if ws.application_state == WebSocketState.CONNECTED:
        try:
            await ws.close()
        except RuntimeError:
            pass
