"""
La mémoire résumée d'un membre (spécification § 6.1, § 7.5).

Un tour ne montre au modèle que les `HISTORIQUE` derniers messages. Ce qui
sort de cette fenêtre se PLIE dans `member_profiles.memory`, avec la mémoire
d'avant, dès qu'il y en a assez (`A_PLIER`) : une note de quinze lignes au
plus, en français, que l'analyse et la rédaction reçoivent avec la situation.

La tâche `resumer` passe APRÈS le tour (dix minutes, une seule en attente par
membre) : elle ne retarde jamais une réponse. Le modèle rapide échoue ? La
tâche est rejouée par la file ; les messages restent là en attendant.
"""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from bering.contexte import Contexte
from bering.db.models import Direction, Member, MemberProfile, MemberStatus, Message, MessageStatus
from bering.jobs import file
from bering.llm.quarantaine import citer
from bering.llm.types import LLMMessage, LLMRequest, Role
from bering.prompts import memoire as prompt
from bering.services import profil

logger = logging.getLogger(__name__)

TACHE = "resumer"
# Les derniers messages montrés tels quels au modèle à chaque tour.
HISTORIQUE = 12
# Pas d'appel pour deux messages sortis de la fenêtre : on attend d'en avoir six.
A_PLIER = 6
LONGUEUR_MAX = 2500
DELAI = timedelta(minutes=10)


class MemoireIndisponible(Exception):
    """Le modèle rapide n'a pas rendu de mémoire : la file rejouera la tâche."""


def vus():
    """Les messages que le membre a VUS (ou écrits) : ni en attente d'envoi, ni en échec."""
    return or_(Message.direction == Direction.IN,
               Message.status.not_in([MessageStatus.PENDING, MessageStatus.UNDELIVERED]))


async def planifier(session: AsyncSession, membre_id: uuid.UUID) -> None:
    await file.ajouter(session, TACHE, {"member_id": str(membre_id)},
                       dedup_key=f"{TACHE}:{membre_id}", delai=DELAI)


async def resumer(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de la tâche `resumer`."""
    membre_id = uuid.UUID(payload["member_id"])
    async with ctx.sessions() as session:
        m = await session.get(Member, membre_id)
        if m is None or m.status == MemberStatus.DELETED or m.is_admin:
            return
        p = await profil.obtenir(session, membre_id)
        avant, jusque = p.memory, p.memory_until
        requete = (select(Message.direction, Message.body, Message.created_at)
                   .where(Message.member_id == membre_id, Message.body.is_not(None), vus())
                   .order_by(Message.created_at, Message.id))
        if jusque is not None:
            requete = requete.where(Message.created_at > jusque)
        lignes = list((await session.execute(requete)).all())
        await session.commit()

    a_plier = lignes[:-HISTORIQUE]
    if len(a_plier) < A_PLIER:
        return
    echanges = "\n".join(f"{'Membre' if d == Direction.IN else 'BeRing'} : {corps}"
                         for d, corps, _ in a_plier)
    r = await ctx.llm.complete(Role.FAST, LLMRequest(
        system=prompt.systeme(),
        messages=[LLMMessage("user", prompt.message(
            avant, citer(echanges, "échanges du membre avec BeRing", 30000)))],
        purpose="memoire", member_id=membre_id, max_output_tokens=4000))
    texte = r.text.strip() if r.ok else ""
    if not texte:
        if r.error_kind == "non_configure":
            return
        raise MemoireIndisponible(r.error_kind or "vide")

    async with ctx.sessions() as session:
        p = await session.get(MemberProfile, membre_id, with_for_update=True)
        if p is None or p.memory_until != jusque:
            return   # pliée entre-temps par une autre tâche : on ne l'écrase pas
        p.memory = texte[:LONGUEUR_MAX]
        p.memory_until = a_plier[-1].created_at
        await session.commit()
    logger.info("[mémoire] %d message(s) pliés pour le membre %s.", len(a_plier), membre_id)
