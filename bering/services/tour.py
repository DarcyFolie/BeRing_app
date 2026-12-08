"""
Le tour : un membre a écrit, BeRing répond. Version de la PHASE 0.

La phase 0 ne fait que prouver la chaîne de bout en bout : le message entre,
il est rangé, un tour le lit, une réponse rédigée par le modèle (ou un texte
fixe s'il n'est pas là) repart, et sa livraison est suivie. L'orchestrateur
de la phase 1 (accueil, profil, demandes, commandes admin) remplacera
`_rediger` ; tout le reste — file, verrou par membre, accusés, fenêtre de 24 h,
journal — est déjà celui du produit.

Ce que fait un tour, dans l'ordre :
1. prend les messages « reçus » du membre et les marque « en cours » ;
2. coches bleues et « en train d'écrire… » sur le dernier ;
3. rédige UNE réponse à l'ensemble (une rafale de trois messages appelle une
   réponse, pas trois) ;
4. l'envoie, puis marque les messages « traités ».

Une panne passagère de Meta rend les messages à la file et fait réessayer la
tâche ; un refus définitif les marque « en échec ». Un tour tombé en route
(processus arrêté) laisse des messages « en cours » : le tour suivant les
reprend, sauf si la réponse était déjà partie. Un message trop ancien
(BeRing arrêté des heures) ne reçoit pas de réponse d'office : répondre
« Bonjour ! » six heures plus tard sonne faux.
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
from bering.llm.types import LLMMessage, LLMRequest, Role
from bering.services import envoi, langue
from bering.whatsapp.client import ErreurWhatsApp
from bering.whatsapp.evenements import LISIBLES

logger = logging.getLogger(__name__)

TROP_ANCIEN = timedelta(hours=6)
HISTORIQUE = 12   # messages du fil donnés au modèle

TEXTES = {
    "accueil": {
        "fr": "Bonjour{nom} ! Ici BeRing. Nous avons bien reçu votre message. Le service "
              "ouvre très bientôt : l'équipe revient vers vous ici même.",
        "nl": "Hallo{nom}! Hier BeRing. We hebben uw bericht goed ontvangen. De dienst opent "
              "binnenkort: het team neemt hier contact met u op.",
        "en": "Hello{nom}! BeRing here. We have received your message. The service opens very "
              "soon: the team will get back to you right here.",
    },
    "non_lisible": {
        "fr": "Je ne lis encore que les messages écrits. Pouvez-vous me l'écrire ?",
        "nl": "Ik lees voorlopig alleen geschreven berichten. Kunt u het mij schrijven?",
        "en": "For now I can only read written messages. Could you type it for me?",
    },
}

# La consigne de langue va EN DERNIER, rédigée dans la langue visée (leçon de
# Bhoa : en tête ou en français, elle perdait contre la langue du message).
CONSIGNE_LANGUE = {
    "fr": "Réponds en français, en vouvoyant.",
    "nl": "Antwoord in het Nederlands (zoals in België gebruikelijk), en spreek de persoon aan met 'u'.",
    "en": "Reply in English.",
}

SYSTEME = """Tu es BeRing, un superconnecteur pour dirigeants de PME et de startups en Belgique : \
on parle avec toi sur WhatsApp, et tu mets en relation les bonnes personnes, toujours avec \
l'accord des deux.

Le service n'est PAS encore ouvert. Pour l'instant, ton seul rôle est d'accueillir la personne \
qui t'écrit : la remercier, lui dire que le service ouvre très bientôt et que l'équipe \
reviendra vers elle ici, sur WhatsApp.

Règles :
- Deux ou trois phrases au plus, sur le ton d'un club exigeant mais chaleureux. Pas de liste, \
pas de titre, pas d'émoji en rafale (un au plus).
- Ne promets aucune mise en relation, aucun délai, aucune fonctionnalité précise.
- Si la personne décrit déjà un besoin, montre que tu l'as compris en une demi-phrase, sans \
proposer de solution.
- Tu n'as accès à aucune base de membres pour l'instant : n'invente ni nom ni profil.
- Si on te demande qui tu es : une intelligence artificielle, conçue par une équipe belge."""


async def jouer(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de la tâche `tour_whatsapp`."""
    membre_id = uuid.UUID(payload["member_id"])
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
        statut = await _repondre(ctx, membre, messages)
    except Exception:
        # Panne passagère de Meta ou imprévu : les messages retournent à la
        # file, et la tâche sera rejouée après un recul.
        await _clore(ctx, ids, MessageStatus.RECEIVED)
        raise
    await _clore(ctx, ids, statut)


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


async def _repondre(ctx: Contexte, membre: Member, messages: list[Message]) -> MessageStatus:
    """Rédige et envoie la réponse ; rend le statut final des messages lus."""
    dernier = messages[-1]
    if maintenant() - (dernier.wa_timestamp or dernier.created_at) > TROP_ANCIEN:
        logger.info("[tour] Messages trop anciens, pas de réponse d'office (membre %s).", membre.id)
        return MessageStatus.IGNORED

    if ctx.whatsapp is not None and dernier.wa_message_id:
        try:
            await ctx.whatsapp.marquer_lu(dernier.wa_message_id)
        except ErreurWhatsApp as exc:   # un accusé raté n'empêche pas de répondre
            logger.info("[tour] Accusé de lecture refusé (code %s).", exc.code)

    textes = [m.body for m in messages if m.kind in LISIBLES and m.body]
    devinee = langue.deviner(" ".join(textes))
    # La langue du message l'emporte : on répond dans celle où l'on nous écrit.
    # La langue rangée ne sert que si le message ne la dit pas (« ok », « 👍 »).
    code_langue = devinee or membre.preferred_language or "fr"
    if membre.preferred_language is None and devinee:
        async with ctx.sessions() as session:
            await session.execute(update(Member).where(Member.id == membre.id)
                                  .values(preferred_language=devinee))
            await session.commit()

    if textes:
        reponse = await _rediger(ctx, membre, code_langue)
    else:
        reponse = TEXTES["non_lisible"][code_langue]

    try:
        await envoi.envoyer_texte(ctx, membre.id, reponse,
                                  en_reponse_a=dernier.wa_message_id if len(messages) > 1 else None)
    except ErreurWhatsApp as exc:
        if exc.passagere:
            raise   # rien n'est parti : on réessaiera
        return MessageStatus.FAILED
    except envoi.EnvoiImpossible as exc:
        logger.warning("[tour] Réponse impossible (membre %s) : %s.", membre.id, exc)
        return MessageStatus.FAILED
    return MessageStatus.DONE


async def _clore(ctx: Contexte, ids: list[uuid.UUID], statut: MessageStatus) -> None:
    async with ctx.sessions() as session:
        await session.execute(update(Message).where(Message.id.in_(ids)).values(status=statut))
        await session.commit()


async def _historique(ctx: Contexte, membre_id: uuid.UUID) -> list[LLMMessage]:
    """Les derniers échanges, dans l'ordre, au format d'une conversation."""
    async with ctx.sessions() as session:
        lignes = list((await session.execute(
            select(Message.direction, Message.body)
            .where(Message.member_id == membre_id, Message.body.is_not(None),
                   Message.status.not_in([MessageStatus.PENDING, MessageStatus.UNDELIVERED])
                   | (Message.direction == Direction.IN))
            .order_by(Message.created_at.desc())
            .limit(HISTORIQUE))).all())
    fil: list[LLMMessage] = []
    for direction, corps in reversed(lignes):
        role = "user" if direction == Direction.IN else "assistant"
        if fil and fil[-1].role == role:
            # Deux messages de suite du même côté : un seul tour de parole.
            fil[-1] = LLMMessage(role, f"{fil[-1].content}\n{corps}")
        else:
            fil.append(LLMMessage(role, corps))
    # Une conversation commence par l'utilisateur.
    while fil and fil[0].role != "user":
        fil.pop(0)
    return fil


async def _rediger(ctx: Contexte, membre: Member, code_langue: str) -> str:
    prenom = membre.first_name or membre.wa_profile_name
    nom = f" {prenom}" if prenom else ""
    repli = TEXTES["accueil"][code_langue].format(nom=nom)
    fil = await _historique(ctx, membre.id)
    if not fil or not ctx.llm.disponible(Role.WRITER):
        return repli
    systeme = SYSTEME
    if nom:
        systeme += f"\n\nLa personne s'appelle{nom} (nom de son profil WhatsApp)."
    systeme += f"\n\n{CONSIGNE_LANGUE[code_langue]}"
    resultat = await ctx.llm.complete(Role.WRITER, LLMRequest(
        system=systeme, messages=fil, purpose="accueil_phase0", member_id=membre.id,
        max_output_tokens=4000, effort="low"))
    return resultat.text if resultat.ok else repli
