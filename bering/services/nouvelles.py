"""
Le POINT DE LA SEMAINE (spécification § 4.8) : une fois par semaine, BeRing
demande à un membre où il en est — ses avancées, ce qui a changé. Il répond
par message (le tour ordinaire retient ce qu'il dit : projets, besoins,
mémoire), ou demande un appel : la phrase fixe qui suit le lui propose, et
l'intention `appel` lui envoie le lien de la salle.

- **La ronde** (`ronde_nouvelles`, une fois par jour) choisit les membres et
  planifie pour chacun une tâche `nouvelles`. Elle se replanifie elle-même ;
  le démarrage la sème (`semer`).
- **Qui** (`eligibles`) : membre actif, demandeur ou hybride (pas d'expert,
  § 4.8), accueil terminé (résumé du profil envoyé), inscrit depuis au moins
  `checkin_interval_days` jours, sans point depuis autant, et qui ne nous a
  pas écrit depuis `checkin_quiet_days` jours (une conversation en cours vaut
  mieux qu'une question de plus).
- **Le message** : rédigé par le modèle sur la situation du membre (profil,
  mémoire, dernier appel, demandes) ; à défaut, un texte fixe. Puis la phrase
  fixe de l'appel. Hors de la fenêtre de 24 h, la boîte attend son prochain
  message (le modèle « nouvelles », s'il est approuvé, l'invite à répondre).
"""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from bering.contexte import Contexte
from bering.core.temps import maintenant
from bering.db.models import Member, MemberProfile, MemberStatus, MemberType
from bering.jobs import file
from bering.llm.types import LLMMessage, LLMRequest, Role
from bering.prompts import nouvelles as prompt
from bering.services import envoi, membres, orchestrateur, profil
from bering.textes import t

logger = logging.getLogger(__name__)

RONDE = "ronde_nouvelles"
TACHE = "nouvelles"
PERIODE = timedelta(days=1)
# Au plus tant de membres par ronde : chacun coûte une rédaction par le modèle.
PAR_RONDE = 50


def eligibles(ctx: Contexte):
    """Les membres à qui demander des nouvelles (requête), les plus anciens points d'abord."""
    s = ctx.settings
    avant = maintenant() - timedelta(days=s.checkin_interval_days)
    calme = maintenant() - timedelta(days=s.checkin_quiet_days)
    return (
        select(Member.id)
        .join(MemberProfile, MemberProfile.member_id == Member.id)
        .where(Member.status == MemberStatus.ACTIVE, Member.is_admin.is_(False),
               Member.member_type.in_([MemberType.SEEKER, MemberType.HYBRID]),
               MemberProfile.summary_sent_at.is_not(None), Member.created_at < avant,
               or_(MemberProfile.checkin_at.is_(None), MemberProfile.checkin_at < avant),
               or_(Member.last_inbound_at.is_(None), Member.last_inbound_at < calme))
        .order_by(MemberProfile.checkin_at.asc().nulls_first(), Member.created_at))


async def _eligible(ctx: Contexte, session: AsyncSession, membre_id: uuid.UUID) -> bool:
    return (await session.execute(
        eligibles(ctx).where(Member.id == membre_id).limit(1))).first() is not None


async def semer(ctx: Contexte, session: AsyncSession,
                delai: timedelta = timedelta(minutes=10)) -> None:
    """Planifie la prochaine ronde (une seule en attente). Au démarrage, et par la ronde."""
    if ctx.settings.checkin_enabled:
        await file.ajouter(session, RONDE, {}, dedup_key=RONDE, delai=delai)


async def ronde(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de `ronde_nouvelles` : une tâche par membre, puis la ronde suivante."""
    if not ctx.settings.checkin_enabled:
        return
    async with ctx.sessions() as session:
        ids = list((await session.execute(eligibles(ctx).limit(PAR_RONDE))).scalars())
        for membre_id in ids:
            await file.ajouter(session, TACHE, {"member_id": str(membre_id)},
                               dedup_key=f"{TACHE}:{membre_id}",
                               concurrency_key=f"membre:{membre_id}")
        await semer(ctx, session, PERIODE)
        await session.commit()
    if ids:
        logger.info("[nouvelles] Ronde : %d membre(s) à qui demander des nouvelles.", len(ids))


async def _rediger(ctx: Contexte, membre_id: uuid.UUID, langue: str) -> str | None:
    """Le message personnalisé, ou None (le texte fixe prendra le relais)."""
    if not ctx.llm.disponible(Role.WRITER):
        return None
    async with ctx.sessions() as session:
        situation = await orchestrateur.situation(session, membre_id, langue)
        await session.commit()
    r = await ctx.llm.complete(Role.WRITER, LLMRequest(
        system=prompt.systeme(situation.texte, langue),
        messages=[LLMMessage("user", prompt.DECLENCHEUR)], purpose="nouvelles",
        member_id=membre_id, max_output_tokens=8000, effort="low"))
    if not r.ok or not r.text.strip():
        return None
    if profil.fuite(r.text, situation.a_taire):
        logger.warning("[nouvelles] Message écarté : il aurait trahi une identité (membre %s).",
                       membre_id)
        return None
    return r.text.strip()


async def demander(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de `nouvelles` : rédiger, déposer le point et la phrase de l'appel, envoyer."""
    if not ctx.settings.checkin_enabled:
        return
    membre_id = uuid.UUID(payload["member_id"])
    async with ctx.sessions() as session:
        if not await _eligible(ctx, session, membre_id):
            return
        m = await session.get(Member, membre_id)
        await session.commit()
    assert m is not None
    langue = membres.langue(m)
    prenom = m.first_name or m.wa_profile_name
    texte = await _rediger(ctx, membre_id, langue) or t(
        "nouvelles", langue, nom=f" {prenom}" if prenom else "")

    async with ctx.sessions() as session:
        # Il a pu écrire, ou se mettre en pause, pendant la rédaction.
        if not await _eligible(ctx, session, membre_id):
            return
        pm = await session.get(MemberProfile, membre_id, with_for_update=True)
        assert pm is not None
        pm.checkin_at = maintenant()
        envoi.deposer(session, membre_id, f"{texte}\n\n{t('nouvelles_appel', langue)}")
        await session.commit()
    await envoi.expedier(ctx, membre_id)
