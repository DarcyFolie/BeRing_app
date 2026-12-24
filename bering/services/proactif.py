"""
Les propositions proactives (spécification § 4.7) : sans qu'on lui ait rien
demandé, BeRing regarde qui serait utile à l'entreprise d'un membre — vu son
secteur, son stade et ses besoins — et le lui propose, même double opt-in
qu'une demande (§ 4.4 à 4.5).

- **La ronde** (`ronde_proactive`, une fois par jour) choisit les membres à
  revoir et planifie pour chacun une tâche `proactif`. Elle se replanifie
  elle-même ; le démarrage la sème (`semer`).
- **Qui est revu** (`eligibles`) : membre actif, demandeur ou hybride (un
  expert demande quand il veut, on ne le démarche pas), profil suffisant avec ses vecteurs,
  accord de partage anonymisé en vigueur, sans demande en cours (elle est
  déjà cherchée), sans proposition en cours, et pas revu depuis
  `proactive_interval_days` jours.
- **Le plafond** (§ 4.7, § 9) : une mise en relation tous les `cap_days` jours
  par membre, TOUTES SOURCES CONFONDUES — ni sollicité (en B, ou en A par une
  proposition proactive), ni proposé, ni présenté depuis. Une proposition
  proactive compte à son tour comme une sollicitation (`matching.sollicites`).
- **La recherche** va dans les deux sens (`matching.dans_les_deux_sens`) :
  ceux qui apportent ce qu'il cherche, et ceux qui cherchent ce qu'il apporte
  (ses clients potentiels). Le classement sait que A n'a rien demandé
  (`prompts/classement.PROACTIF`) : seul un verdict « exact » part, une
  proposition non sollicitée doit tomber juste. Rien d'assez bon : on se tait.

Les tâches `proactif` passent une à une avec les recherches (`CLE_MATCHING`) :
elles réservent des membres B comme elles.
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
from bering.db.models import (
    MATCH_ACTIFS,
    Match,
    MatchRequest,
    Member,
    MemberProfile,
    MemberStatus,
    MemberType,
    RequestStatus,
)
from bering.jobs import file
from bering.services import envoi, matching, taches

logger = logging.getLogger(__name__)

RONDE = "ronde_proactive"
TACHE = "proactif"
PERIODE = timedelta(days=1)
# Au plus tant de membres revus par ronde : chacun coûte un classement par le
# modèle. Valeur de départ, à confirmer avec le volume réel.
PAR_RONDE = 25


def eligibles(ctx: Contexte, *, revu: bool = True):
    """
    Les membres à revoir (requête), les moins récemment revus d'abord. `revu` :
    pas ceux déjà revus cette semaine (la suggestion, elle, part de nouvelles fraîches).
    """
    s = ctx.settings
    limite = maintenant() - timedelta(days=s.cap_days)
    en_cours = select(MatchRequest.member_id).where(MatchRequest.status.in_(
        [RequestStatus.DRAFT, RequestStatus.OPEN, RequestStatus.MATCHING]))
    proposes = select(Match.member_a_id).where(
        or_(Match.status.in_(MATCH_ACTIFS), Match.proposed_a_at > limite))
    presentes = (select(Match.member_a_id).where(Match.introduced_at > limite)
                 .union(select(Match.member_b_id).where(Match.introduced_at > limite)))
    revu_avant = maintenant() - timedelta(days=s.proactive_interval_days)
    requete = (
        select(Member.id)
        .join(MemberProfile, MemberProfile.member_id == Member.id)
        .where(Member.status == MemberStatus.ACTIVE, Member.is_admin.is_(False),
               Member.member_type.in_([MemberType.SEEKER, MemberType.HYBRID]),
               MemberProfile.needs_embedding.is_not(None),
               MemberProfile.sector.is_not(None), MemberProfile.region.is_not(None),
               matching.accord_de_partage().is_(True),
               Member.id.not_in(en_cours), Member.id.not_in(proposes),
               Member.id.not_in(matching.sollicites(s.cap_days)), Member.id.not_in(presentes))
        .order_by(MemberProfile.proactive_checked_at.asc().nulls_first(), Member.created_at))
    if revu:
        requete = requete.where(or_(MemberProfile.proactive_checked_at.is_(None),
                                    MemberProfile.proactive_checked_at < revu_avant))
    return requete


async def eligible(ctx: Contexte, session: AsyncSession, membre_id: uuid.UUID, *,
                   revu: bool = True) -> bool:
    return (await session.execute(
        eligibles(ctx, revu=revu).where(Member.id == membre_id).limit(1))).first() is not None


async def semer(ctx: Contexte, session: AsyncSession, delai: timedelta = timedelta(minutes=5)) -> None:
    """Planifie la prochaine ronde (une seule en attente). Au démarrage, et par la ronde."""
    if ctx.settings.proactive_enabled:
        await file.ajouter(session, RONDE, {}, dedup_key=RONDE, delai=delai)


async def ronde(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de `ronde_proactive` : une tâche par membre à revoir, puis la ronde suivante."""
    if not ctx.settings.proactive_enabled:
        return
    async with ctx.sessions() as session:
        ids = list((await session.execute(eligibles(ctx).limit(PAR_RONDE))).scalars())
        for membre_id in ids:
            await file.ajouter(session, TACHE, {"member_id": str(membre_id)},
                               dedup_key=f"{TACHE}:{membre_id}",
                               concurrency_key=taches.CLE_MATCHING)
        await semer(ctx, session, PERIODE)
        await session.commit()
    if ids:
        logger.info("[proactif] Ronde : %d membre(s) à revoir.", len(ids))


async def _revu(ctx: Contexte, membre_id: uuid.UUID) -> None:
    """Revu, sans proposition : pas avant `proactive_interval_days` jours."""
    async with ctx.sessions() as session:
        pm = await session.get(MemberProfile, membre_id, with_for_update=True)
        if pm is not None:
            pm.proactive_checked_at = maintenant()
        await session.commit()


async def chercher(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de `proactif` : chercher pour un membre, et ne proposer que l'évident."""
    if not ctx.settings.proactive_enabled:
        return
    membre_id = uuid.UUID(payload["member_id"])
    async with ctx.sessions() as session:
        if not await eligible(ctx, session, membre_id):
            return
        a = await session.get(Member, membre_id)
        pa = await session.get(MemberProfile, membre_id)
        await session.commit()
    assert a is not None and pa is not None
    # Pas seulement ses besoins déclarés : ce qui est utile à une entreprise de
    # ce secteur et de ce stade (clients, partenaires, accompagnement…).
    besoin = ("\n".join(f"- {n}" for n in pa.needs) if pa.needs
              else "(aucun besoin déclaré : pense à ce qui lui serait utile, vu sa situation)")
    async with ctx.sessions() as session:
        liste = await matching.dans_les_deux_sens(ctx, session, a, pa)
    choix, _ = (await matching.classer(ctx, besoin, a, pa, liste, mode="proactif")
                if liste else ([], False))
    retenu = next((c for c in choix if c.verdict == "exact"), None)
    logger.info("[proactif] Membre %s : %d candidat(s), %s.", membre_id, len(liste),
                "proposition" if retenu else "rien d'évident")

    async with ctx.sessions() as session:
        pa = await session.get(MemberProfile, membre_id, with_for_update=True)
        if pa is None:
            return
        # Il a pu écrire une demande, ou être sollicité, pendant le classement.
        if retenu is not None and await eligible(ctx, session, membre_id):
            await matching.proposer_a(ctx, session, None, a, retenu)
        else:
            retenu = None
        pa.proactive_checked_at = maintenant()
        await session.commit()
    if retenu is not None:
        await envoi.expedier(ctx, membre_id)
