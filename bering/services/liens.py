"""
Les liens du répertoire (`bering/repertoire.py`), vérifiés une fois par semaine :
l'équipe est prévenue de ceux qui ne répondent plus. À la main :
`python -m bering.cli verifier-liens`. Rien d'un membre ne sort : de simples GET.

Un 401, 403 ou 429 n'est PAS une panne : plusieurs de ces sites (VLAIO, APM,
Malt) refusent les robots et s'ouvrent dans un navigateur.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from bering.contexte import Contexte
from bering.jobs import file
from bering.repertoire import SOURCES
from bering.services import admin, envoi

logger = logging.getLogger(__name__)

TACHE = "verifier_liens"
PERIODE = timedelta(days=7)
REFUS_ROBOTS = {401, 403, 429}
EN_MEME_TEMPS = 8


async def _etat(http: httpx.AsyncClient, url: str) -> str:
    """« » si le lien vit, sinon ce qui ne va pas. Deux essais : une panne passagère arrive."""
    erreur = ""
    for _ in range(2):
        try:
            code = (await http.get(url)).status_code
        except httpx.HTTPError as exc:
            erreur = type(exc).__name__
            continue
        if code < 400 or code in REFUS_ROBOTS:
            return ""
        erreur = f"HTTP {code}"
    return erreur


async def verifier(http: httpx.AsyncClient | None = None) -> dict[str, str]:
    """Les sources dont le lien ne répond plus : clé → erreur."""
    client = http or httpx.AsyncClient(timeout=15, follow_redirects=True,
                                       headers={"User-Agent": "Mozilla/5.0 (compatible)"})
    places = asyncio.Semaphore(EN_MEME_TEMPS)

    async def un(cle: str) -> tuple[str, str]:
        async with places:
            return cle, await _etat(client, SOURCES[cle].url)
    try:
        etats = await asyncio.gather(*(un(cle) for cle in SOURCES))
    finally:
        if http is None:
            await client.aclose()
    return {cle: erreur for cle, erreur in etats if erreur}


async def semer(ctx: Contexte, session: AsyncSession,
                delai: timedelta = timedelta(minutes=15)) -> None:
    """Planifie la prochaine vérification (une seule en attente)."""
    if ctx.settings.link_check_enabled:
        await file.ajouter(session, TACHE, {}, dedup_key=TACHE, delai=delai)


async def ronde(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de `verifier_liens` : vérifier, prévenir l'équipe, replanifier."""
    if not ctx.settings.link_check_enabled:
        return
    morts = await verifier()
    boites = set()
    async with ctx.sessions() as session:
        if morts:
            lignes = "\n".join(f"• {SOURCES[c].nom} ({e}) : {SOURCES[c].url}"
                               for c, e in morts.items())
            boites = await admin.alerter(ctx, session, "Répertoire externe : ces liens ne "
                                                       f"répondent plus.\n\n{lignes}")
        await semer(ctx, session, PERIODE)
        await session.commit()
    logger.info("[liens] %d lien(s) sur %d ne répondent plus.", len(morts), len(SOURCES))
    for membre_id in boites:
        await envoi.expedier(ctx, membre_id)
