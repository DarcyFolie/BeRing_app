"""
Le tour : un membre a écrit, BeRing répond.

Ce que fait un tour, dans l'ordre :
1. envoie d'abord ce qui attendait dans la boîte du membre (une réponse dont
   l'envoi a échoué, une proposition arrivée hors de la fenêtre de 24 h) ;
2. prend les messages « reçus » du membre et les marque « en cours » ;
3. coches bleues et « en train d'écrire… » sur le dernier ;
4. confie l'ensemble à l'orchestrateur (une rafale de trois messages appelle
   une réponse, pas trois), qui DÉCIDE, dépose les réponses dans la boîte et
   marque les messages traités ;
5. vide la boîte du membre, puis celles des autres membres touchés
   (proposition à B, présentation, alerte à l'équipe).

Une panne passagère de Meta au point 5 fait rejouer la tâche : le point 1
renvoie ce qui n'est pas parti, sans refaire la décision. Une panne AVANT la
décision rend les messages à la file. Un tour tombé en route (processus
arrêté) laisse des messages « en cours » : le tour suivant les reprend, sauf si
la réponse était déjà partie. Un message trop ancien (BeRing arrêté des heures)
ne reçoit pas de réponse d'office : répondre « Bonjour ! » six heures plus tard
sonne faux.
"""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from bering.contexte import Contexte
from bering.core.temps import maintenant
from bering.db.models import Direction, Member, Message, MessageStatus
from bering.services import envoi, langue, orchestrateur
from bering.whatsapp.client import ErreurWhatsApp
from bering.whatsapp.evenements import LISIBLES

logger = logging.getLogger(__name__)

TROP_ANCIEN = timedelta(hours=6)


async def jouer(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de la tâche `tour_whatsapp`."""
    membre_id = uuid.UUID(payload["member_id"])
    await _vider(ctx, membre_id)
    async with ctx.sessions() as session:
        membre = await session.get(Member, membre_id)
        messages = list((await session.execute(
            select(Message)
            .where(Message.member_id == membre_id, Message.direction == Direction.IN,
                   Message.status.in_([MessageStatus.RECEIVED, MessageStatus.PROCESSING]))
            .order_by(Message.created_at)
            .with_for_update(skip_locked=True))).scalars())
        messages = await _sans_orphelins_repondus(session, membre_id, messages)
        if membre is None or not messages:
            await session.commit()
            return
        ids = [m.id for m in messages]
        await session.execute(update(Message).where(Message.id.in_(ids))
                              .values(status=MessageStatus.PROCESSING))
        await session.commit()

    try:
        boites = await _repondre(ctx, membre, messages)
    except Exception:
        # Un imprévu AVANT la décision : les messages retournent à la file, et
        # la tâche sera rejouée après un recul.
        await _clore(ctx, ids, MessageStatus.RECEIVED)
        raise
    # La décision est prise et validée : une panne passagère ici fait rejouer
    # la tâche, qui renverra la boîte (point 1) sans rien redécider.
    await _vider(ctx, membre_id)
    for autre in boites - {membre_id}:
        await envoi.expedier(ctx, autre)


async def _sans_orphelins_repondus(session, membre_id: uuid.UUID,
                                   messages: list[Message]) -> list[Message]:
    """
    Un tour n'en voit jamais un autre du même membre tourner (`concurrency_key`) :
    un message « en cours » au début d'un tour est donc l'orphelin d'un tour
    tombé en route (processus arrêté, bail expiré). S'il a déjà reçu sa réponse,
    on le clôt ; sinon il est repris avec les autres.
    """
    orphelins = [m for m in messages if m.status == MessageStatus.PROCESSING]
    if not orphelins:
        return messages
    repondu = (await session.execute(
        select(Message.id).where(Message.member_id == membre_id,
                                 Message.direction == Direction.OUT,
                                 Message.created_at > max(m.created_at for m in orphelins))
        .limit(1))).scalar_one_or_none() is not None
    if not repondu:
        return messages
    # Par identifiant : la mise à jour ORM change aussi le statut des objets déjà chargés.
    clos = {m.id for m in orphelins}
    await session.execute(update(Message).where(Message.id.in_(clos))
                          .values(status=MessageStatus.DONE))
    return [m for m in messages if m.id not in clos]


async def _repondre(ctx: Contexte, membre: Member,
                    messages: list[Message]) -> set[uuid.UUID]:
    """Accusé, langue, puis l'orchestrateur. Rend les boîtes à vider."""
    dernier = messages[-1]
    if maintenant() - (dernier.wa_timestamp or dernier.created_at) > TROP_ANCIEN:
        logger.info("[tour] Messages trop anciens, pas de réponse d'office (membre %s).", membre.id)
        await _clore(ctx, [m.id for m in messages], MessageStatus.IGNORED)
        return set()

    if ctx.whatsapp is not None and dernier.wa_message_id:
        try:
            await ctx.whatsapp.marquer_lu(dernier.wa_message_id)
        except ErreurWhatsApp as exc:   # un accusé raté n'empêche pas de répondre
            logger.info("[tour] Accusé de lecture refusé (code %s).", exc.code)

    textes = [m.body for m in messages
              if m.kind in LISIBLES and m.body and not (m.payload or {}).get("choix_id")]
    devinee = langue.deviner(" ".join(textes))
    # La langue du message l'emporte : on répond dans celle où l'on nous écrit.
    # La langue rangée ne sert que si le message ne la dit pas (« ok », « 👍 »).
    # Devinée, elle devient la langue rangée : ce qui part ensuite hors d'un tour
    # (la salle d'appel et sa voix, les modèles, les propositions) suit la
    # conversation, pas la langue d'une inscription ou d'un ancien échange.
    code_langue = devinee or membre.preferred_language or "fr"
    if devinee and devinee != membre.preferred_language:
        async with ctx.sessions() as session:
            await session.execute(update(Member).where(Member.id == membre.id)
                                  .values(preferred_language=devinee))
            await session.commit()
    return await orchestrateur.traiter(ctx, membre, messages, code_langue)


async def _vider(ctx: Contexte, membre_id: uuid.UUID) -> None:
    """La boîte du membre ; lève sur panne passagère (la tâche sera rejouée)."""
    try:
        await envoi.vider_boite(ctx, membre_id)
    except envoi.EnvoiImpossible as exc:
        logger.warning("[tour] Boîte non vidée (membre %s) : %s.", membre_id, exc)


async def _clore(ctx: Contexte, ids: list[uuid.UUID], statut: MessageStatus) -> None:
    async with ctx.sessions() as session:
        await session.execute(update(Message).where(Message.id.in_(ids)).values(status=statut))
        await session.commit()
