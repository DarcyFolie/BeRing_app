"""
La SUGGESTION DE LA SEMAINE (spécification § 4.8) : le membre vient de donner de
ses nouvelles (réponse au point de la semaine, ou appel) ; BeRing lui montre
UNE chose utile, tirée de ce qu'il a dit.

1. **Une personne**, si elle tombe juste : même recherche, même exigence
   (« exact ») et mêmes plafonds qu'une proposition proactive (`proactif`).
2. **Sinon, une recherche à lancer** (« je peux chercher un dirigeant qui est
   déjà passé par là. Je lance ? »), seulement si le cercle peut la servir. Elle
   attend sa réponse au statut SUGGESTED : ni une demande en cours, ni un
   brouillon. Un bouton, ou un simple « oui », l'ouvre.
3. **Sinon, rien.**

Une par `suggestion_interval_days` jours au plus, et jamais au milieu d'une
conversation. Pas pour un expert : BeRing ne le démarche pas.
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from bering.contexte import Contexte
from bering.core.temps import maintenant
from bering.db.models import (
    MATCH_ACTIFS,
    Call,
    Direction,
    Match,
    MatchRequest,
    Member,
    MemberProfile,
    MemberStatus,
    MemberType,
    Message,
    RequestStatus,
)
from bering.llm.quarantaine import citer
from bering.llm.types import LLMMessage, LLMRequest, Role
from bering.prompts import suggestion as prompt
from bering.services import envoi, matching, membres, proactif, profil, questions, taches
from bering.textes import t

logger = logging.getLogger(__name__)

CALME = timedelta(minutes=10)       # il vient d'écrire : on le laisse finir
FRAICHES = timedelta(days=3)        # au-delà, ce ne sont plus des nouvelles
SOURCE = "suggestion"
MAX_DEMANDES = 3                    # comme `orchestrateur.MAX_DEMANDES` (testé)


class SuggestionIndisponible(Exception):
    """Le modèle n'a pas répondu : la tâche sera rejouée (avec recul)."""


# ── Qui, et sur quoi ──────────────────────────────────────────────────────────

async def _eligible(ctx: Contexte, session: AsyncSession, membre_id: uuid.UUID) -> bool:
    """
    Demandeur ou hybride actif, accueil fini, accord de partage, rien reçu cette
    semaine ; et rien qui l'occupe déjà : ni demande faite ces dernières 24 h ou
    en précision, ni proposition en cours.
    """
    avant = maintenant() - timedelta(days=ctx.settings.suggestion_interval_days)
    if (await session.execute(
            select(Member.id).join(MemberProfile, MemberProfile.member_id == Member.id)
            .where(Member.id == membre_id, Member.status == MemberStatus.ACTIVE,
                   Member.is_admin.is_(False),
                   Member.member_type.in_([MemberType.SEEKER, MemberType.HYBRID]),
                   MemberProfile.summary_sent_at.is_not(None),
                   (MemberProfile.suggested_at.is_(None)) | (MemberProfile.suggested_at < avant),
                   matching.accord_de_partage().is_(True)))).first() is None:
        return False
    hier = maintenant() - timedelta(days=1)
    occupe = select(MatchRequest.id).where(
        MatchRequest.member_id == membre_id,
        (MatchRequest.created_at > hier)
        | MatchRequest.status.in_([RequestStatus.DRAFT, RequestStatus.MATCHING]))
    propose = select(Match.id).where(
        (Match.member_a_id == membre_id) | (Match.member_b_id == membre_id),
        Match.status.in_(MATCH_ACTIFS))
    for requete in (occupe, propose):
        if (await session.execute(requete.limit(1))).first() is not None:
            return False
    return True


def _anonyme(texte: str, termes: list[str]) -> str:
    """Le texte sans ce qui désigne le membre : ses noms et ses entreprises."""
    for terme in termes:
        texte = re.sub(rf"(?<!\w){re.escape(terme)}(?!\w)", "…", texte, flags=re.IGNORECASE)
    return texte


async def _nouvelles(session: AsyncSession, membre_id: uuid.UUID) -> str:
    """Ce qu'il a raconté ces derniers jours : le compte rendu d'un appel, ses messages."""
    depuis = maintenant() - FRAICHES
    appel = (await session.execute(
        select(Call.summary).where(Call.member_id == membre_id, Call.summary.is_not(None),
                                   Call.summarized_at > depuis)
        .order_by(Call.summarized_at.desc()).limit(1))).scalar_one_or_none()
    corps = list((await session.execute(
        select(Message.body).where(Message.member_id == membre_id,
                                   Message.direction == Direction.IN, Message.body.is_not(None),
                                   Message.created_at > depuis)
        .order_by(Message.created_at.desc()).limit(10))).scalars())
    return "\n".join([appel] * bool(appel) + corps[::-1])


# ── La tâche ──────────────────────────────────────────────────────────────────

async def suggerer(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de `suggerer`."""
    if not ctx.settings.suggestion_enabled:
        return
    membre_id = uuid.UUID(payload["member_id"])
    async with ctx.sessions() as session:
        if not await _eligible(ctx, session, membre_id):
            return
        a = await session.get(Member, membre_id)
        assert a is not None
        if a.last_inbound_at and maintenant() - a.last_inbound_at < CALME:
            await taches.suggerer(session, membre_id)      # il écrit encore : plus tard
            await session.commit()
            return
        pa = await profil.obtenir(session, membre_id)
        nouvelles = _anonyme(await _nouvelles(session, membre_id), profil.identifiants(a, pa))
        une_personne = await proactif.eligible(ctx, session, membre_id, revu=False)
        liste = await matching.dans_les_deux_sens(ctx, session, a, pa)
        deja = list((await session.execute(
            select(MatchRequest.body).where(MatchRequest.member_id == membre_id)
            .order_by(MatchRequest.created_at.desc()).limit(10))).scalars())
        await session.commit()
    if not nouvelles.strip():
        return

    retenu = idee = None
    if liste and une_personne:
        besoin = f"Ses nouvelles de la semaine :\n{nouvelles}"
        if pa.needs:
            besoin += "\n\nSes besoins :\n" + "\n".join(f"- {n}" for n in pa.needs)
        choix, _ = await matching.classer(ctx, besoin, a, pa, liste, mode="proactif")
        retenu = next((c for c in choix if c.verdict == "exact"), None)
    if liste and retenu is None:
        idee = await _idee(ctx, a, pa, nouvelles, deja, liste)
    logger.info("[suggestion] Membre %s : %d candidat(s), %s.", membre_id, len(liste),
                "une personne" if retenu else "une recherche" if idee else "rien de pertinent")

    async with ctx.sessions() as session:
        pa = await session.get(MemberProfile, membre_id, with_for_update=True)
        # Il a pu écrire une demande, ou être sollicité, pendant les appels au modèle.
        if pa is None or not await _eligible(ctx, session, membre_id):
            return
        if retenu is not None and await proactif.eligible(ctx, session, membre_id, revu=False):
            await matching.proposer_a(ctx, session, None, a, retenu)
        elif idee is not None:
            _deposer(session, a, *idee)
        if une_personne and liste:
            pa.proactive_checked_at = maintenant()         # la ronde n'a pas à recommencer
        pa.suggested_at = maintenant()
        await session.commit()
    await envoi.expedier(ctx, membre_id)


async def _idee(ctx: Contexte, a: Member, pa: MemberProfile, nouvelles: str, deja: list[str],
                liste: list[matching.Candidat]) -> tuple[str, str] | None:
    """(recherche, message), ou `None` si rien de pertinent, ou si un texte trahirait quelqu'un."""
    la = membres.langue(a)
    etiquettes = {f"C{i}": c for i, c in enumerate(liste, start=1)}
    r = await ctx.llm.complete(Role.WRITER, LLMRequest(
        system=prompt.SYSTEME, messages=[LLMMessage("user", prompt.message(
            citer(nouvelles, "nouvelles du membre", 5000),
            citer(profil.fiche_anonyme(pa), "fiche anonyme du membre", 3000),
            citer("\n".join(f"- {x}" for x in deja), "demandes du membre", 3000) if deja else "",
            [(e, citer(profil.fiche_anonyme(c.profil), f"fiche anonyme {e}", 3000))
             for e, c in etiquettes.items()], la))],
        purpose="suggestion", member_id=a.id, max_output_tokens=8000,
        json_schema=prompt.SCHEMA, effort="medium"))
    if not r.ok or r.data is None:
        raise SuggestionIndisponible(r.error_kind or "?")
    recherche = str(r.data.get("recherche") or "").strip()[:500]
    texte = str(r.data.get("message") or "").strip()[:600]
    if str(r.data.get("candidat") or "").strip().upper() not in etiquettes or not recherche:
        return None
    du_cercle = [x for c in liste for x in profil.identifiants(c.membre, c.profil)]
    if (profil.fuite(f"{recherche}\n{texte}", du_cercle)
            or profil.fuite(recherche, profil.identifiants(a, pa))):
        logger.warning("[suggestion] Écartée : un texte aurait trahi une identité.")
        return None
    if not texte or questions.doubles(texte):
        texte = t("suggestion", la, recherche=recherche)
    return recherche, texte


def _deposer(session: AsyncSession, a: Member, recherche: str, texte: str) -> None:
    la = membres.langue(a)
    demande = MatchRequest(id=uuid.uuid4(), member_id=a.id, status=RequestStatus.SUGGESTED,
                           body=recherche, source=SOURCE)
    session.add(demande)
    envoi.deposer(session, a.id, texte,
                  [(f"s:oui:{demande.id}", t("bouton_suggestion_oui", la)),
                   (f"s:non:{demande.id}", t("bouton_suggestion_non", la))],
                  extra={"suggestion": str(demande.id)})


# ── Sa réponse ────────────────────────────────────────────────────────────────

async def repondre(ctx: Contexte, session: AsyncSession, m: Member, brut: str, oui: bool) -> None:
    """Le bouton, ou un simple « oui » : la recherche s'ouvre, ou la suggestion tombe."""
    la = membres.langue(m)
    try:
        demande = await session.get(MatchRequest, uuid.UUID(brut), with_for_update=True)
    except ValueError:
        demande = None
    if demande is None or demande.member_id != m.id or demande.status != RequestStatus.SUGGESTED:
        envoi.deposer(session, m.id, t("suggestion_traitee", la))
        return
    if not oui:
        demande.status = RequestStatus.CANCELLED
        envoi.deposer(session, m.id, t("suggestion_refusee", la))
        return
    en_cours = (await session.execute(select(MatchRequest.id).where(
        MatchRequest.member_id == m.id, MatchRequest.status.in_(
            [RequestStatus.DRAFT, RequestStatus.OPEN, RequestStatus.MATCHING])))).all()
    if len(en_cours) >= MAX_DEMANDES:
        envoi.deposer(session, m.id, t("trop_de_demandes", la))
        return
    await matching.ouvrir(ctx, session, demande)
    envoi.deposer(session, m.id, t("recherche_lancee", la))


async def en_suspens(session: AsyncSession, membre_id: uuid.UUID) -> str | None:
    """La suggestion que porte NOTRE dernier message, s'il n'y a rien eu depuis."""
    payload = (await session.execute(
        select(Message.payload).where(Message.member_id == membre_id,
                                      Message.direction == Direction.OUT)
        .order_by(Message.created_at.desc()).limit(1))).scalar_one_or_none()
    return (payload or {}).get("suggestion")


async def recente(session: AsyncSession, membre_id: uuid.UUID) -> str | None:
    """La recherche suggérée ces derniers jours et restée sans réponse."""
    return (await session.execute(
        select(MatchRequest.body).where(MatchRequest.member_id == membre_id,
                                        MatchRequest.status == RequestStatus.SUGGESTED,
                                        MatchRequest.created_at > maintenant() - FRAICHES)
        .order_by(MatchRequest.created_at.desc()).limit(1))).scalar_one_or_none()


async def remplacer(session: AsyncSession, membre_id: uuid.UUID) -> None:
    """Il a formulé sa demande lui-même : le bouton resté affiché n'en ouvrira pas une seconde."""
    await session.execute(update(MatchRequest).where(
        MatchRequest.member_id == membre_id, MatchRequest.status == RequestStatus.SUGGESTED)
        .values(status=RequestStatus.CANCELLED))
