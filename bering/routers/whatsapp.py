"""
Le webhook de WhatsApp.

`GET  /whatsapp/webhook` : Meta vérifie que le point d'accès est le nôtre.
`POST /whatsapp/webhook` : ce que Meta envoie — messages et statuts. SIGNÉ ;
                           rangé avant de répondre, le tour se joue après.

Le webhook n'a pas d'utilisateur : c'est la signature qui l'authentifie, et
le numéro qui écrit qui désigne le membre.
"""
from __future__ import annotations

import hmac
import json
import logging

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from bering.services import reception
from bering.whatsapp import evenements
from bering.whatsapp.client import signature_valide

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/whatsapp")

# Une notification de Meta pèse quelques kilo-octets. Au-delà, ce n'est pas lui.
MAX_CORPS = 1_000_000


def _config(request: Request):
    client = request.app.state.ctx.whatsapp
    if client is None:
        raise HTTPException(status_code=404)
    return client.config


@router.get("/webhook")
async def verifier_abonnement(
    request: Request,
    mode: str = Query("", alias="hub.mode"),
    jeton: str = Query("", alias="hub.verify_token"),
    defi: str = Query("", alias="hub.challenge"),
) -> PlainTextResponse:
    config = _config(request)
    if mode == "subscribe" and hmac.compare_digest(jeton.encode(), config.verify_token.encode()):
        return PlainTextResponse(defi)
    raise HTTPException(status_code=403)


@router.post("/webhook")
async def recevoir(request: Request) -> dict[str, str]:
    """
    Range, valide, répond. Un 200 dit à Meta que c'est REÇU ; la réponse au
    membre partira de la file de tâches, une seconde et demie plus tard.
    """
    ctx = request.app.state.ctx
    config = _config(request)
    corps = await request.body()
    if len(corps) > MAX_CORPS:
        raise HTTPException(status_code=413)
    if not signature_valide(corps, request.headers.get("X-Hub-Signature-256"), config.app_secret):
        logger.warning("[webhook] Signature WhatsApp invalide, notification refusée.")
        raise HTTPException(status_code=401)
    try:
        charge = json.loads(corps)
    except ValueError as exc:
        raise HTTPException(status_code=400) from exc

    lus = evenements.lire(charge, config.phone_number_id)
    if lus:
        async with ctx.sessions() as session:
            tours = await reception.ranger(session, lus, admins=set(ctx.admins))
            await session.commit()
        if tours:
            ctx.reveiller_file()
    return {"status": "ok"}
