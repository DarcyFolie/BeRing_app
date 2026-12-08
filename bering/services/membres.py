"""
Les membres : retrouver par le numéro, créer, marquer les admins, consentir.
"""
from __future__ import annotations

import logging
import uuid

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from bering.core import telephone
from bering.db.models import Consent, ConsentKind, Member

logger = logging.getLogger(__name__)


def numeros_admins(csv: str) -> set[str]:
    """Les numéros d'admins de la configuration, normalisés ; les invalides sont signalés."""
    numeros: set[str] = set()
    for brut in csv.split(","):
        if not brut.strip():
            continue
        try:
            numeros.add(telephone.normaliser(brut))
        except telephone.NumeroInvalide:
            logger.error("[membres] ADMIN_PHONES contient un numéro invalide (%s).",
                         telephone.masquer(brut))
    return numeros


async def trouver_ou_creer(session: AsyncSession, numero: str, *, source: str,
                           admins: set[str] | frozenset[str] = frozenset()) -> Member:
    """
    Le membre de ce numéro, créé s'il n'existe pas. Sûr sous concurrence :
    l'insertion ignore le conflit sur `phone`, puis on relit — deux
    notifications simultanées du même inconnu ne créent qu'un membre.
    """
    await session.execute(
        insert(Member)
        .values(id=uuid.uuid4(), phone=numero, source=source, is_admin=numero in admins)
        .on_conflict_do_nothing(index_elements=[Member.phone]))
    return (await session.execute(select(Member).where(Member.phone == numero))).scalar_one()


async def synchroniser_admins(session: AsyncSession, admins: set[str]) -> None:
    """Le drapeau admin suit la configuration (ajout ET retrait)."""
    await session.execute(update(Member).where(Member.phone.in_(admins), ~Member.is_admin)
                          .values(is_admin=True))
    await session.execute(update(Member).where(Member.phone.not_in(admins), Member.is_admin)
                          .values(is_admin=False))


async def consentir(session: AsyncSession, membre_id: uuid.UUID, genre: ConsentKind, *,
                    accorde: bool, version: str, source: str) -> None:
    """Ajoute une ligne au registre (on n'en modifie jamais)."""
    session.add(Consent(member_id=membre_id, kind=genre, granted=accorde,
                        text_version=version, source=source))


async def consentement_actuel(session: AsyncSession, membre_id: uuid.UUID,
                              genre: ConsentKind) -> bool:
    """La DERNIÈRE décision enregistrée pour ce type ; aucun enregistrement = non."""
    ligne = (await session.execute(
        select(Consent.granted)
        .where(Consent.member_id == membre_id, Consent.kind == genre)
        .order_by(Consent.recorded_at.desc())
        .limit(1))).scalar_one_or_none()
    return bool(ligne)
