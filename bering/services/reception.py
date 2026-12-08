"""
Ce qui arrive de Meta : RANGER, puis rendre la main.

Le webhook ne joue aucun tour. Il range le message et crée la tâche du tour
dans UNE transaction, puis répond 200. Un 200 dit à Meta « reçu », pas
« traité » : c'est pourquoi on range AVANT de répondre. Une panne entre les
deux fait échouer la notification, que Meta rejouera — au lieu de perdre un
message déjà acquitté.

Un message rejoué par Meta (même `wamid`) n'insère rien et ne crée aucune
tâche : l'idempotence tient à l'index unique.
"""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from bering.core import telephone
from bering.db.models import Direction, Member, Message, MessageStatus
from bering.jobs import file
from bering.services import membres
from bering.whatsapp.evenements import Evenement, MessageEntrant, StatutLivraison

logger = logging.getLogger(__name__)

TACHE_TOUR = "tour_whatsapp"
# On laisse finir une rafale (« Bonjour » / « je cherche… » / « un CFO ») avant
# de répondre : le tour lit tout ce qui est arrivé, comme une personne qui lit
# trois messages d'affilée avant d'écrire.
REGROUPEMENT = timedelta(seconds=1.5)

# L'ordre de la livraison : un statut ne recule jamais (Meta peut annoncer
# « délivré » après « lu » quand les notifications se croisent).
_RANG = {MessageStatus.PENDING: 0, MessageStatus.SENT: 1, MessageStatus.DELIVERED: 2,
         MessageStatus.READ: 3}
_STATUTS_META = {"sent": MessageStatus.SENT, "delivered": MessageStatus.DELIVERED,
                 "read": MessageStatus.READ, "failed": MessageStatus.UNDELIVERED}


async def ranger(session: AsyncSession, evenements: list[Evenement], *,
                 admins: set[str]) -> int:
    """Range une notification. Rend le nombre de tours mis en file (l'appelant valide)."""
    tours = 0
    for ev in evenements:
        if isinstance(ev, MessageEntrant):
            tours += await _message(session, ev, admins)
        elif isinstance(ev, StatutLivraison):
            await _statut(session, ev)
    return tours


async def _message(session: AsyncSession, ev: MessageEntrant, admins: set[str]) -> int:
    membre = await membres.trouver_ou_creer(session, ev.telephone, source="whatsapp",
                                            admins=admins)
    nouveau = (await session.execute(
        insert(Message)
        .values(id=uuid.uuid4(), member_id=membre.id, direction=Direction.IN,
                wa_message_id=ev.wamid, kind=ev.genre, body=ev.texte,
                payload={"choix_id": ev.choix_id} if ev.choix_id else None,
                status=MessageStatus.RECEIVED, reply_to=ev.en_reponse_a,
                wa_timestamp=ev.horodatage)
        .on_conflict_do_nothing(index_elements=[Message.wa_message_id])
        .returning(Message.id))).scalar_one_or_none()
    if nouveau is None:
        logger.info("[réception] Notification rejouée ignorée (%s).", telephone.masquer(ev.telephone))
        return 0

    # La fenêtre de 24 h part du message le plus RÉCENT (les notifications
    # peuvent arriver dans le désordre).
    valeurs: dict = {"last_inbound_at": func.greatest(
        func.coalesce(Member.last_inbound_at, ev.horodatage), ev.horodatage)}
    if ev.nom_profil:
        valeurs["wa_profile_name"] = ev.nom_profil
    await session.execute(update(Member).where(Member.id == membre.id).values(**valeurs))

    ajoute = await file.ajouter(session, TACHE_TOUR, {"member_id": str(membre.id)},
                                dedup_key=f"tour:{membre.id}", concurrency_key=f"membre:{membre.id}",
                                delai=REGROUPEMENT)
    return int(ajoute)


async def _statut(session: AsyncSession, ev: StatutLivraison) -> None:
    nouveau = _STATUTS_META[ev.statut]
    actuel = (await session.execute(
        select(Message.status).where(Message.wa_message_id == ev.wamid,
                                     Message.direction == Direction.OUT))).scalar_one_or_none()
    if actuel is None:
        return   # un message envoyé hors de BeRing (WhatsApp Manager), ou purgé
    if nouveau != MessageStatus.UNDELIVERED and _RANG.get(nouveau, 0) <= _RANG.get(actuel, 0):
        return
    valeurs: dict = {"status": nouveau}
    if nouveau == MessageStatus.UNDELIVERED:
        valeurs |= {"error_code": ev.code_erreur, "error_title": ev.titre_erreur}
        logger.warning("[réception] Message non délivré, code Meta %s (%s).",
                       ev.code_erreur, ev.titre_erreur)
    await session.execute(update(Message).where(Message.wa_message_id == ev.wamid).values(**valeurs))
