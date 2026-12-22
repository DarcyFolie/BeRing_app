"""
Ce qui part vers un membre : JOURNALISÉ avant l'envoi, mis à jour après.

Trois temps, sans transaction ouverte pendant l'appel à Meta :
1. on écrit la ligne « à envoyer » et on valide — le contenu est au fil du
   membre même si l'envoi échoue, et l'on sait ce qu'on a voulu dire ;
2. on appelle Meta ;
3. on écrit le résultat : envoyé (avec le `wamid`) ou en échec (avec le code).

Les envois DIRECTS (`envoyer_texte`, `envoyer_boutons`, `envoyer_modele`)
servent aux commandes de l'équipe. Ce que décident un tour ou une tâche passe
par la BOÎTE D'ENVOI (`deposer`, puis `vider_boite`), plus bas.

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
from bering.jobs import file
from bering.services import membres
from bering.textes import t
from bering.whatsapp.client import HORS_FENETRE, LONGUEUR_MAX, LONGUEUR_MAX_BOUTONS, ErreurWhatsApp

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
        # La plus belle coupe qui ne laisse pas un morceau trop court ; à défaut, la dernière.
        coupes = [texte.rfind(sep, 0, longueur) for sep in ("\n\n", "\n", ". ", " ")]
        coupe = next((c for c in coupes if c >= longueur // 2), max(coupes))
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
                                reply_to=en_reponse_a, created_at=maintenant()))
        await session.commit()
    return ids


async def _resultat(ctx: Contexte, message_id: uuid.UUID, *, wamid: str | None = None,
                    erreur: ErreurWhatsApp | None = None) -> None:
    if erreur is None:
        valeurs: dict = {"wa_message_id": wamid, "status": MessageStatus.SENT, "error_title": None}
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


def _boutons_payload(boutons: list[tuple[str, str]], extra: dict[str, Any] | None) -> dict[str, Any]:
    return {"boutons": [{"id": i, "titre": t} for i, t in boutons], **(extra or {})}


async def envoyer_boutons(ctx: Contexte, membre_id: uuid.UUID, texte: str,
                          boutons: list[tuple[str, str]], *, en_reponse_a: str | None = None,
                          extra: dict[str, Any] | None = None) -> Envoye:
    """
    Un message à boutons (dans la fenêtre de 24 h). `extra` se range avec le
    message (ex. le code de la proposition) : une réponse « en citant » ce
    message le retrouve par `reply_to`.
    """
    if ctx.whatsapp is None:
        raise CanalIndisponible("WhatsApp n'est pas configuré")
    membre = await _membre(ctx, membre_id)
    if not dans_la_fenetre(membre):
        raise HorsFenetre("plus de 24 h depuis le dernier message du membre")
    texte = texte.strip()[:LONGUEUR_MAX_BOUTONS]
    [message_id] = await _journaliser(ctx, membre_id, "interactive", [texte],
                                      _boutons_payload(boutons, extra), en_reponse_a=en_reponse_a)
    try:
        wamid = await ctx.whatsapp.envoyer_boutons(membre.phone, texte, boutons,
                                                   en_reponse_a=en_reponse_a)
    except ErreurWhatsApp as exc:
        await _resultat(ctx, message_id, erreur=exc)
        raise
    await _resultat(ctx, message_id, wamid=wamid)
    return Envoye([message_id], [wamid])


# ── La boîte d'envoi : déposer dans la transaction, envoyer après ─────────────
#
# Ce qui part d'un TOUR ou d'une TÂCHE (réponse, proposition, présentation) est
# DÉPOSÉ dans la même transaction que la décision qui le motive : la mise en
# relation existe si et seulement si son message est au fil. On envoie ensuite
# (`vider_boite`). Une panne passagère de Meta rejoue l'ENVOI, jamais la
# décision : pas de seconde demande, pas de second match.
#
# Une ligne de la boîte est « à envoyer » avec `error_title = BOITE`. L'envoi la
# RÉCLAME d'abord (`EN_ENVOI`, sous verrou) : deux envois concurrents pour le
# même membre ne la prennent jamais tous les deux. Un processus qui tombe
# pendant l'envoi la laisse « en envoi » : on ne sait pas si elle est partie,
# et elle ne repart pas (un doublon chez un membre vaut moins qu'un silence
# qu'on voit dans le journal).

BOITE = "boite"
EN_ENVOI = "envoi"
TACHE_BOITE = "boite"
# Le code de langue des modèles chez Meta, par langue de membre.
LANGUE_MODELE = {"fr": "fr", "nl": "nl", "en": "en"}


def deposer(session, membre_id: uuid.UUID, texte: str,
            boutons: list[tuple[str, str]] | None = None, *,
            extra: dict[str, Any] | None = None, en_reponse_a: str | None = None) -> None:
    """
    Dépose un message dans la boîte, DANS la transaction de l'appelant (qui
    valide). Un texte trop long est découpé ; les boutons vont au dernier
    morceau (1024 caractères au plus pour un message à boutons).
    """
    texte = texte.strip()
    if not texte:
        return
    morceaux = decouper(texte, LONGUEUR_MAX_BOUTONS if boutons else LONGUEUR_MAX)
    for i, morceau in enumerate(morceaux):
        dernier = i == len(morceaux) - 1
        genre, payload = (("interactive", _boutons_payload(boutons, extra))
                          if boutons and dernier else ("text", extra if dernier else None))
        session.add(Message(id=uuid.uuid4(), member_id=membre_id, direction=Direction.OUT,
                            kind=genre, body=morceau, payload=payload,
                            status=MessageStatus.PENDING, error_title=BOITE,
                            reply_to=en_reponse_a if i == 0 else None,
                            # L'heure de Python, pas `now()` : plusieurs dépôts dans
                            # une transaction gardent leur ordre.
                            created_at=maintenant()))


async def _reclamer(ctx: Contexte, membre_id: uuid.UUID) -> list[Message]:
    async with ctx.sessions() as session:
        lignes = list((await session.execute(
            select(Message).where(Message.member_id == membre_id,
                                  Message.direction == Direction.OUT,
                                  Message.status == MessageStatus.PENDING,
                                  Message.error_title == BOITE)
            .order_by(Message.created_at, Message.id)
            .with_for_update(skip_locked=True))).scalars())
        if lignes:
            await session.execute(update(Message).where(Message.id.in_([m.id for m in lignes]))
                                  .values(error_title=EN_ENVOI))
        await session.commit()
    return lignes


async def _rendre_a_la_boite(ctx: Contexte, ids: list[uuid.UUID]) -> None:
    if not ids:
        return
    async with ctx.sessions() as session:
        await session.execute(update(Message).where(Message.id.in_(ids))
                              .values(error_title=BOITE))
        await session.commit()


async def vider_boite(ctx: Contexte, membre_id: uuid.UUID) -> int:
    """
    Envoie, dans l'ordre, ce qui attend dans la boîte du membre. Rend le nombre
    envoyé. Hors de la fenêtre de 24 h, rien ne part : le modèle « nouvelles »
    (s'il est approuvé) invite le membre à répondre, et la boîte partira à son
    prochain message. Lève `ErreurWhatsApp` sur une panne PASSAGÈRE (ce qui
    n'est pas parti retourne à la boîte : à l'appelant de réessayer).
    """
    if ctx.whatsapp is None:
        return 0
    membre = await _membre(ctx, membre_id)
    if not dans_la_fenetre(membre):
        if await _boite_non_vide(ctx, membre_id):
            await _inviter_a_repondre(ctx, membre)
        return 0
    reclames = await _reclamer(ctx, membre_id)
    envoyes = 0
    for i, message in enumerate(reclames):
        boutons = [(b["id"], b["titre"]) for b in (message.payload or {}).get("boutons", [])] \
            if message.kind == "interactive" else []
        try:
            if boutons:
                wamid = await ctx.whatsapp.envoyer_boutons(membre.phone, message.body or "",
                                                           boutons, en_reponse_a=message.reply_to)
            else:
                wamid = await ctx.whatsapp.envoyer_texte(membre.phone, message.body or "",
                                                         en_reponse_a=message.reply_to)
        except ErreurWhatsApp as exc:
            restants = [m.id for m in reclames[i + 1:]]
            if exc.peut_etre_parti:
                # Parti ou non, on ne sait pas : il ne repart pas.
                await _resultat(ctx, message.id, erreur=exc)
                await _rendre_a_la_boite(ctx, restants)
                raise
            if exc.passagere or exc.code == HORS_FENETRE:
                await _rendre_a_la_boite(ctx, [message.id, *restants])
                if exc.passagere:
                    raise
                logger.warning("[envoi] Meta voit la fenêtre fermée (%s) : la boîte attend.",
                               telephone.masquer(membre.phone))
                await _inviter_a_repondre(ctx, membre)
                return envoyes
            await _resultat(ctx, message.id, erreur=exc)
            logger.warning("[envoi] Refus définitif de Meta pour %s : code %s.",
                           telephone.masquer(membre.phone), exc.code)
            continue
        await _resultat(ctx, message.id, wamid=wamid)
        envoyes += 1
    return envoyes


async def _boite_non_vide(ctx: Contexte, membre_id: uuid.UUID) -> bool:
    async with ctx.sessions() as session:
        return (await session.execute(
            select(Message.id).where(Message.member_id == membre_id,
                                     Message.direction == Direction.OUT,
                                     Message.status == MessageStatus.PENDING,
                                     Message.error_title == BOITE).limit(1))
        ).scalar_one_or_none() is not None


async def expedier(ctx: Contexte, membre_id: uuid.UUID) -> int:
    """
    `vider_boite` sans jamais lever : pour une tâche dont la décision est déjà
    validée (proposition, présentation). Une panne passagère confie la boîte à
    une tâche `boite`, rejouée avec recul.
    """
    try:
        return await vider_boite(ctx, membre_id)
    except (ErreurWhatsApp, EnvoiImpossible) as exc:
        logger.warning("[envoi] Boîte de %s non vidée (%s) : confiée à la file.", membre_id, exc)
        async with ctx.sessions() as session:
            await file.ajouter(session, TACHE_BOITE, {"member_id": str(membre_id)},
                               dedup_key=f"boite:{membre_id}",
                               concurrency_key=f"membre:{membre_id}", delai=timedelta(seconds=30))
            await session.commit()
        return 0


async def jouer_boite(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de la tâche `boite` : lève sur panne passagère (la file réessaie)."""
    await vider_boite(ctx, uuid.UUID(payload["member_id"]))


async def notifier(ctx: Contexte, membre_id: uuid.UUID, texte: str,
                   boutons: list[tuple[str, str]] | None = None, *,
                   extra: dict[str, Any] | None = None) -> int:
    """Dépose un message à NOTRE initiative et tente de l'envoyer (jamais d'exception)."""
    async with ctx.sessions() as session:
        deposer(session, membre_id, texte, boutons, extra=extra)
        await session.commit()
    return await expedier(ctx, membre_id)


async def _inviter_a_repondre(ctx: Contexte, membre: Member) -> None:
    nom = ctx.settings.whatsapp_template_news.strip()
    if not nom:
        logger.info("[envoi] Message en attente de fenêtre pour %s (pas de modèle « nouvelles »).",
                    telephone.masquer(membre.phone))
        return
    async with ctx.sessions() as session:
        deja = (await session.execute(
            select(Message.id).where(Message.member_id == membre.id,
                                     Message.direction == Direction.OUT,
                                     Message.kind == "template",
                                     Message.created_at > maintenant() - FENETRE).limit(1))
        ).scalar_one_or_none()
    if deja is not None:
        return   # une invitation par jour suffit
    try:
        await envoyer_modele(ctx, membre.id, nom,
                             LANGUE_MODELE.get(membre.preferred_language or "fr", "fr"),
                             resume=t("modele_nouvelles", membre.preferred_language or "fr"))
    except (EnvoiImpossible, ErreurWhatsApp) as exc:
        logger.warning("[envoi] Invitation à répondre impossible (%s) : %s.",
                       telephone.masquer(membre.phone), exc)
