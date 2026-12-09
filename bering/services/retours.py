"""
Le retour après une rencontre (spécification § 4.6, § 7.4, § 8).

Quelques jours après la présentation (`FEEDBACK_DAYS`), chacun des deux reçoit
sur WhatsApp un lien UNIQUE vers une page de trente secondes : la rencontre
a-t-elle eu lieu, était-elle utile (1 à 5), un commentaire facultatif. Le
jeton du lien n'est gardé qu'en empreinte (SHA-256).

Ce qu'on en fait :
- un AGRÉGAT par membre (« 3 rencontres, jugées utiles 4,3/5 »), montré aux
  futurs membres sur la carte anonyme et donné au classement — seulement à
  partir de `MIN_AGREGAT` retours : un seul retour serait l'avis d'une
  personne, pas un agrégat ;
- le commentaire reste à l'équipe (`fiche`), jamais cité à un autre membre.
"""
from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from bering.contexte import Contexte
from bering.core.temps import maintenant
from bering.db.models import (
    Consent,
    ConsentKind,
    Feedback,
    Match,
    MatchStatus,
    Member,
    MemberStatus,
)
from bering.jobs import file
from bering.services import envoi, membres
from bering.textes import t

TACHE = "demander_retour"
MIN_AGREGAT = 2


@dataclass(frozen=True)
class Agregat:
    rencontres: int
    moyenne: float


def empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode()).hexdigest()


def lien(ctx: Contexte, jeton: str) -> str:
    return f"{ctx.settings.public_url.rstrip('/')}/retour/{jeton}"


async def planifier(ctx: Contexte, session: AsyncSession, match_id: uuid.UUID) -> None:
    await file.ajouter(session, TACHE, {"match_id": str(match_id)},
                       dedup_key=f"{TACHE}:{match_id}",
                       delai=timedelta(days=ctx.settings.feedback_days))


async def demander(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de `demander_retour` : un lien à chacun des deux, une seule fois."""
    match_id = uuid.UUID(payload["match_id"])
    vises: list[uuid.UUID] = []
    async with ctx.sessions() as session:
        match = await session.get(Match, match_id, with_for_update=True)
        if match is None or match.status != MatchStatus.INTRODUCED:
            return
        a = await session.get(Member, match.member_a_id)
        b = await session.get(Member, match.member_b_id)
        assert a is not None and b is not None
        for membre, autre in ((a, b), (b, a)):
            if membre.status == MemberStatus.DELETED:
                continue
            deja = (await session.execute(select(Feedback.id).where(
                Feedback.match_id == match.id, Feedback.member_id == membre.id))
            ).scalar_one_or_none()
            if deja is not None:
                continue
            jeton = secrets.token_urlsafe(32)
            session.add(Feedback(
                id=uuid.uuid4(), match_id=match.id, member_id=membre.id,
                token_hash=empreinte(jeton),
                expires_at=maintenant() + timedelta(days=ctx.settings.feedback_link_days)))
            langue = membres.langue(membre)
            prenom = membre.first_name or membre.wa_profile_name
            envoi.deposer(session, membre.id, t(
                "retour_demande", langue, nom=f" {prenom}" if prenom else "",
                autre=membres.nom_complet(autre), lien=lien(ctx, jeton)))
            vises.append(membre.id)
        await session.commit()
    for membre_id in vises:
        await envoi.expedier(ctx, membre_id)


async def par_jeton(session: AsyncSession, jeton: str) -> Feedback | None:
    """Le retour de ce lien, s'il existe et n'a pas expiré."""
    if not jeton or len(jeton) > 100:
        return None
    retour = (await session.execute(select(Feedback).where(
        Feedback.token_hash == empreinte(jeton)).with_for_update())).scalar_one_or_none()
    if retour is None or retour.expires_at < maintenant():
        return None
    return retour


def enregistrer(retour: Feedback, *, eu_lieu: bool, note: int | None,
                commentaire: str) -> None:
    """Une réponse (modifiable tant que le lien vit). Pas de note sans rencontre."""
    retour.happened = eu_lieu
    retour.rating = note if eu_lieu and note is not None and 1 <= note <= 5 else None
    retour.comment = commentaire.strip()[:1000] or None
    retour.answered_at = maintenant()


def _accepte_l_agregat():
    """
    L'auteur du retour n'a pas REFUSÉ que ses retours servent, agrégés (accord
    facultatif du site) : sa dernière décision n'est pas un « non ». Sans
    décision rangée, le retour compte (l'accord WhatsApp les donne tous).
    """
    derniere = (select(Consent.granted)
                .where(Consent.member_id == Feedback.member_id,
                       Consent.kind == ConsentKind.AGGREGATED_FEEDBACK)
                .order_by(Consent.recorded_at.desc()).limit(1)
                .correlate(Feedback).scalar_subquery())
    return func.coalesce(derniere, True).is_(True)


async def agregats(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, Agregat]:
    """
    Pour chaque membre : les rencontres notées PAR L'AUTRE (qui ont eu lieu),
    et leur note moyenne. Absent sous `MIN_AGREGAT`.
    """
    if not ids:
        return {}
    sujet = func.coalesce(
        func.nullif(Match.member_a_id, Feedback.member_id), Match.member_b_id)
    lignes = (await session.execute(
        select(sujet.label("sujet"), func.count(), func.avg(Feedback.rating))
        .join(Match, Match.id == Feedback.match_id)
        .where(Feedback.happened.is_(True), Feedback.rating.is_not(None),
               _accepte_l_agregat(),
               or_(and_(Match.member_a_id.in_(ids), Feedback.member_id == Match.member_b_id),
                   and_(Match.member_b_id.in_(ids), Feedback.member_id == Match.member_a_id)))
        .group_by(sujet))).all()
    return {sujet_id: Agregat(n, round(float(moyenne), 1)) for sujet_id, n, moyenne in lignes
            if sujet_id in ids and n >= MIN_AGREGAT}


async def recus(session: AsyncSession, membre_id: uuid.UUID) -> list[Feedback]:
    """Les retours REÇUS (donnés par l'autre membre de chaque rencontre), les plus récents d'abord."""
    return list((await session.execute(
        select(Feedback).join(Match, Match.id == Feedback.match_id)
        .where(Feedback.answered_at.is_not(None), Feedback.member_id != membre_id,
               or_(Match.member_a_id == membre_id, Match.member_b_id == membre_id))
        .order_by(Feedback.answered_at.desc()))).scalars())


async def agregat(session: AsyncSession, membre_id: uuid.UUID) -> Agregat | None:
    return (await agregats(session, [membre_id])).get(membre_id)


def ligne(agregat_: Agregat | None, langue: str) -> str:
    """« 3 rencontres via BeRing, jugées utiles (4,3/5) », dans la langue du lecteur."""
    if agregat_ is None:
        return ""
    moyenne = f"{agregat_.moyenne:.1f}"
    if langue != "en":
        moyenne = moyenne.replace(".", ",")
    return t("retours_agreges", langue, n=str(agregat_.rencontres), moyenne=moyenne)
