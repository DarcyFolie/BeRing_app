"""
Ce qui part vers un membre : JOURNALISÉ avant l'envoi, mis à jour après.

Trois temps, sans transaction ouverte pendant l'appel à Meta :
1. on écrit la ligne « à envoyer » et on valide — le contenu est au fil du
   membre même si l'envoi échoue, et l'on sait ce qu'on a voulu dire ;
2. on appelle Meta ;
3. on écrit le résultat : envoyé (avec le `wamid`) ou en échec (avec le code).

Deux règles de Meta tenues ICI, pour que personne ne puisse les oublier :
- un message LIBRE ne part que dans la fenêtre de 24 h (`HorsFenetre`) ;
- un MODÈLE (prise de contact à notre initiative) ne part que vers quelqu'un
  qui a accepté d'être contacté sur WhatsApp, ou qui nous a déjà écrit.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from bering.contexte import Contexte
from bering.core import telephone
from bering.core.temps import maintenant
from bering.db.models import ConsentKind, Direction, Member, MemberStatus, Message, MessageStatus
from bering.services import membres
from bering.whatsapp.client import LONGUEUR_MAX, ErreurWhatsApp

logger = logging.getLogger(__name__)

FENETRE = timedelta(hours=24)
# Une marge : un message parti à 23 h 59 min 58 s arriverait hors fenêtre.
MARGE = timedelta(minutes=2)


class EnvoiImpossible(Exception):
    """Le message ne peut pas partir, et réessayer n'y changera rien."""


class HorsFenetre(EnvoiImpossible):
    """Plus de 24 h depuis le dernier message du membre : il faut un modèle."""


class CanalIndisponible(EnvoiImpossible):
    """WhatsApp n'est pas configuré sur ce déploiement."""


@dataclass(frozen=True)
class Envoye:
    message_ids: list[uuid.UUID]
    wamids: list[str]


def decouper(texte: str, longueur: int = LONGUEUR_MAX) -> list[str]:
    """Coupe un texte trop long aux paragraphes, puis aux phrases, puis au mot."""
    texte = texte.strip()
    if len(texte) <= longueur:
        return [texte]
    morceaux: list[str] = []
    while len(texte) > longueur:
        coupe = max(texte.rfind(sep, 0, longueur) for sep in ("\n\n", "\n", ". ", " "))
        if coupe <= 0:
            coupe = longueur
        morceaux.append(texte[:coupe].strip())
        texte = texte[coupe:].strip()
    if texte:
        morceaux.append(texte)
    return morceaux


def dans_la_fenetre(membre: Member) -> bool:
    if membre.last_inbound_at is None:
        return False
    return maintenant() - membre.last_inbound_at < FENETRE - MARGE


async def _membre(ctx: Contexte, membre_id: uuid.UUID) -> Member:
    async with ctx.sessions() as session:
        membre = await session.get(Member, membre_id)
    if membre is None or membre.status == MemberStatus.DELETED:
        raise EnvoiImpossible("membre inconnu ou supprimé")
    return membre


async def _journaliser(ctx: Contexte, membre_id: uuid.UUID, genre: str, corps: list[str],
                       payload: Any = None, en_reponse_a: str | None = None) -> list[uuid.UUID]:
    ids = [uuid.uuid4() for _ in corps]
    async with ctx.sessions() as session:
        for i, texte in zip(ids, corps, strict=True):
            session.add(Message(id=i, member_id=membre_id, direction=Direction.OUT, kind=genre,
                                body=texte, payload=payload, status=MessageStatus.PENDING,
                                reply_to=en_reponse_a))
        await session.commit()
    return ids


async def _resultat(ctx: Contexte, message_id: uuid.UUID, *, wamid: str | None = None,
                    erreur: ErreurWhatsApp | None = None) -> None:
    if erreur is None:
        valeurs: dict = {"wa_message_id": wamid, "status": MessageStatus.SENT}
    elif erreur.peut_etre_parti:
        # On ne sait pas : la ligne reste « à envoyer », avec la raison.
        valeurs = {"error_title": str(erreur)[:200]}
    else:
        valeurs = {"status": MessageStatus.UNDELIVERED, "error_code": erreur.code,
                   "error_title": str(erreur)[:200]}
    async with ctx.sessions() as session:
        await session.execute(update(Message).where(Message.id == message_id).values(**valeurs))
        await session.commit()


async def envoyer_texte(ctx: Contexte, membre_id: uuid.UUID, texte: str, *,
                        en_reponse_a: str | None = None) -> Envoye:
    """
    Un message libre, découpé s'il dépasse 4096 caractères. Lève `HorsFenetre`
    hors des 24 h, `ErreurWhatsApp` si Meta refuse (l'appelant décide de
    réessayer selon `passagere`).
    """
    if ctx.whatsapp is None:
        raise CanalIndisponible("WhatsApp n'est pas configuré")
    membre = await _membre(ctx, membre_id)
    if not dans_la_fenetre(membre):
        raise HorsFenetre("plus de 24 h depuis le dernier message du membre")

    morceaux = decouper(texte)
    ids = await _journaliser(ctx, membre_id, "text", morceaux, en_reponse_a=en_reponse_a)
    wamids: list[str] = []
    for i, (message_id, morceau) in enumerate(zip(ids, morceaux, strict=True)):
        try:
            wamid = await ctx.whatsapp.envoyer_texte(
                membre.phone, morceau, en_reponse_a=en_reponse_a if i == 0 else None)
        except ErreurWhatsApp as exc:
            await _resultat(ctx, message_id, erreur=exc)
            logger.warning("[envoi] Refus de Meta pour %s : code %s.",
                           telephone.masquer(membre.phone), exc.code)
            raise
        await _resultat(ctx, message_id, wamid=wamid)
        wamids.append(wamid)
    return Envoye(ids, wamids)


async def envoyer_modele(ctx: Contexte, membre_id: uuid.UUID, nom: str, langue: str,
                         composants: list[dict[str, Any]] | None = None, *,
                         resume: str | None = None) -> Envoye:
    """
    Un modèle de message approuvé par Meta. `resume` est ce qu'on range comme
    corps lisible dans le fil (le texte du modèle n'existe que chez Meta).
    """
    if ctx.whatsapp is None:
        raise CanalIndisponible("WhatsApp n'est pas configuré")
    membre = await _membre(ctx, membre_id)
    async with ctx.sessions() as session:
        accord = await membres.consentement_actuel(session, membre_id, ConsentKind.WHATSAPP_CONTACT)
        nous_a_ecrit = (await session.execute(
            select(Message.id).where(Message.member_id == membre_id,
                                     Message.direction == Direction.IN).limit(1))
        ).scalar_one_or_none() is not None
    if not (accord or nous_a_ecrit):
        raise EnvoiImpossible("aucun accord pour être contacté sur WhatsApp")

    payload = {"modele": nom, "langue": langue, "composants": composants or []}
    [message_id] = await _journaliser(ctx, membre_id, "template",
                                      [resume or f"[modèle {nom}]"], payload)
    try:
        wamid = await ctx.whatsapp.envoyer_modele(membre.phone, nom, langue, composants)
    except ErreurWhatsApp as exc:
        await _resultat(ctx, message_id, erreur=exc)
        raise
    await _resultat(ctx, message_id, wamid=wamid)
    return Envoye([message_id], [wamid])
