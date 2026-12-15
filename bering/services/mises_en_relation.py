"""
Le double opt-in (spécification § 4.4 à 4.7) : de la proposition à A jusqu'à
l'échange des numéros, avec ses délais, sa relance et ses refus.

    propose_a ──oui──> attente_admin ──✅──> propose_b ──oui──> presente
        │                   │                  │
       non                  ❌                 non ──> (pourquoi ?) ──> relais à A
        │                   │                  │
     refuse_a          refuse_admin         refuse_b
                                     sans réponse ──> expire (refus doux)

Règles tenues ici :
- chaque transition vérifie le statut de départ : un bouton cliqué deux fois,
  une tâche rejouée ou deux admins qui valident ensemble ne font rien de plus ;
- les messages partent par la boîte d'envoi, DANS la transaction de la
  transition (la proposition existe si et seulement si son message est au fil) ;
- aucune identité avant le double accord : les cartes ne portent que l'aperçu
  anonyme et le vocabulaire fermé ; la fiche de contact n'est écrite qu'à
  « presente ».

Les fonctions prennent la session de l'appelant (qui valide, puis vide les
boîtes) et rendent les membres dont la boîte a reçu quelque chose.
"""
from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bering.contexte import Contexte
from bering.core.temps import maintenant
from bering.db.models import (
    AdminAction,
    Match,
    MatchRequest,
    MatchStatus,
    Member,
    MemberProfile,
    RequestStatus,
)
from bering.llm.quarantaine import citer
from bering.llm.types import LLMMessage, LLMRequest, Role
from bering.prompts import classement, refus
from bering.services import envoi, membres, profil, reglages, retours, taches
from bering.textes import t

logger = logging.getLogger(__name__)

async def par_code(session: AsyncSession, code: str, *, verrou: bool = True) -> Match | None:
    requete = select(Match).where(Match.code == code.strip().upper())
    if verrou:
        requete = requete.with_for_update()
    return (await session.execute(requete)).scalar_one_or_none()


async def par_id(session: AsyncSession, match_id: uuid.UUID) -> Match | None:
    return (await session.execute(
        select(Match).where(Match.id == match_id).with_for_update())).scalar_one_or_none()


async def _parties(session: AsyncSession, match: Match
                   ) -> tuple[Member, MemberProfile, Member, MemberProfile]:
    a = await session.get(Member, match.member_a_id)
    b = await session.get(Member, match.member_b_id)
    assert a is not None and b is not None
    return a, await profil.obtenir(session, a.id), b, await profil.obtenir(session, b.id)


def _prenom(membre: Member) -> str:
    prenom = membre.first_name or membre.wa_profile_name
    return f" {prenom}" if prenom else ""


async def _rouvrir(session: AsyncSession, match: Match) -> MatchRequest | None:
    """La demande du match repart en recherche (si elle attendait ce match)."""
    if match.request_id is None:
        return None
    demande = await session.get(MatchRequest, match.request_id, with_for_update=True)
    if demande is not None and demande.status == RequestStatus.MATCHING:
        demande.status = RequestStatus.OPEN
    return demande


async def _relancer_recherche(session: AsyncSession, demande: MatchRequest | None,
                              delai: timedelta = timedelta(0)) -> None:
    if demande is not None and demande.status == RequestStatus.OPEN:
        await taches.chercher(session, demande.id, delai=delai, avancer=True)


async def relancer_apres_annulation(session: AsyncSession, match: Match) -> None:
    """B a disparu (effacé) : la demande de A repart en recherche, tout de suite."""
    await _relancer_recherche(session, await _rouvrir(session, match))


# ── A répond ──────────────────────────────────────────────────────────────────

async def repondre_a(ctx: Contexte, session: AsyncSession, match: Match,
                     oui: bool) -> set[uuid.UUID]:
    a, _pa, _b, _pb = await _parties(session, match)
    la = membres.langue(a)
    if match.status != MatchStatus.PROPOSED_A:
        envoi.deposer(session, a.id, t("deja_traite", la, code=match.code))
        return {a.id}
    match.answered_a_at = maintenant()
    if not oui:
        match.status = MatchStatus.DECLINED_A
        demande = await _rouvrir(session, match)
        envoi.deposer(session, a.id, t("a_refuse", la))
        # On cherche de nouveau plus tard ; plus tôt si A dit ce qui n'allait pas.
        await _relancer_recherche(session, demande,
                                  timedelta(hours=ctx.settings.refusal_relay_hours))
        return {a.id}
    if await reglages.validation_admin(session, ctx.settings.admin_validation_default):
        match.status = MatchStatus.AWAITING_ADMIN
        envoi.deposer(session, a.id, t("attente_equipe", la, code=match.code))
        return {a.id} | await _demander_validation(ctx, session, match)
    envoi.deposer(session, a.id, t("a_accepte", la))
    return {a.id} | await proposer_b(ctx, session, match)


async def _demander_validation(ctx: Contexte, session: AsyncSession,
                               match: Match) -> set[uuid.UUID]:
    a, pa, b, pb = await _parties(session, match)
    demande = await session.get(MatchRequest, match.request_id) if match.request_id else None

    def qui(m: Member, p: MemberProfile) -> str:
        detail = ", ".join(x for x in (p.role, p.company) if x)
        return f"{membres.nom_complet(m)} (+{m.phone})" + (f" — {detail}" if detail else "")

    texte = (f"Proposition {match.code} à valider ({classement.verdict(match.score)})\n\n"
             f"A : {qui(a, pa)}\n"
             + (f"Demande : {demande.body}\n\n" if demande else
                f"Sans demande (proposition proactive) — besoins : "
                f"{'; '.join(pa.needs or []) or '—'}\n\n")
             + f"B : {qui(b, pb)}\nApporte : {'; '.join(pb.offers or []) or '—'}\n\n"
             f"Pour A : {match.reason_a}\nPour B : {match.reason_b}\n\n"
             f"« ✅ {match.code} » pour valider, « ❌ {match.code} raison » pour refuser.")
    vises: set[uuid.UUID] = set()
    for admin in await membres.admins_en_base(session, ctx.admins):
        envoi.deposer(session, admin.id, texte,
                      [(f"adm:ok:{match.code}", "✅ Valider"), (f"adm:non:{match.code}", "❌ Refuser")],
                      extra={"match": match.code})
        vises.add(admin.id)
    if not vises:
        logger.warning("[opt-in] Validation demandée pour %s, mais ADMIN_PHONES est vide.", match.code)
    return vises


async def valider(ctx: Contexte, session: AsyncSession, match: Match, admin: Member | None,
                  oui: bool, commentaire: str | None = None) -> tuple[str, set[uuid.UUID]]:
    """La décision de l'équipe. Rend le compte rendu pour l'admin, et les boîtes touchées."""
    if match.status != MatchStatus.AWAITING_ADMIN:
        return (f"La proposition {match.code} n'attend pas de validation "
                f"(statut : {match.status.value}).", set())
    session.add(AdminAction(admin_id=admin.id if admin else None,
                            action="valider" if oui else "refuser", match_id=match.id,
                            target_member_id=match.member_a_id, comment=commentaire or None))
    if commentaire:
        match.admin_comment = commentaire
    if oui:
        return (f"✅ {match.code} validée : la proposition part chez B.",
                await proposer_b(ctx, session, match))
    match.status = MatchStatus.REJECTED_ADMIN
    a = await session.get(Member, match.member_a_id)
    assert a is not None
    envoi.deposer(session, a.id, t("refus_admin_pour_a", membres.langue(a)))
    await _relancer_recherche(session, await _rouvrir(session, match))
    return f"❌ {match.code} refusée : A est prévenu, je cherche un autre profil.", {a.id}


# ── B ─────────────────────────────────────────────────────────────────────────

async def proposer_b(ctx: Contexte, session: AsyncSession, match: Match) -> set[uuid.UUID]:
    a, pa, b, _pb = await _parties(session, match)
    lb = membres.langue(b)
    match.status = MatchStatus.PROPOSED_B
    match.proposed_b_at = maintenant()
    carte = profil.carte_proposition(pa, match.preview_a, lb,
                                     retours.ligne(await retours.agregat(session, a.id), lb))
    envoi.deposer(session, b.id,
                  t("proposition_b", lb, nom=_prenom(b), carte=carte, raison=match.reason_b,
                    code=match.code),
                  [(f"b:oui:{match.code}", t("bouton_b_oui", lb)),
                   (f"b:non:{match.code}", t("bouton_b_non", lb))],
                  extra={"match": match.code, "pour": "b"})
    s = ctx.settings
    await taches.plus_tard(session, taches.RELANCER_B, match.id, timedelta(hours=s.reminder_b_hours))
    await taches.plus_tard(session, taches.EXPIRER_B, match.id, timedelta(hours=s.answer_b_hours))
    return {b.id}


async def repondre_b(ctx: Contexte, session: AsyncSession, match: Match,
                     oui: bool) -> set[uuid.UUID]:
    a, pa, b, pb = await _parties(session, match)
    lb = membres.langue(b)
    if match.status != MatchStatus.PROPOSED_B:
        envoi.deposer(session, b.id, t("deja_traite", lb, code=match.code))
        return {b.id}
    match.answered_b_at = maintenant()
    if not oui:
        match.status = MatchStatus.DECLINED_B
        envoi.deposer(session, b.id, t("b_refuse", lb))
        await taches.plus_tard(session, taches.RELAYER_REFUS, match.id,
                               timedelta(hours=ctx.settings.refusal_relay_hours))
        return {b.id}
    # Les deux ont dit oui : les identités, enfin.
    match.status = MatchStatus.INTRODUCED
    match.introduced_at = maintenant()
    if match.request_id:
        demande = await session.get(MatchRequest, match.request_id, with_for_update=True)
        if demande is not None and demande.status in (RequestStatus.MATCHING, RequestStatus.OPEN):
            demande.status = RequestStatus.SATISFIED
    la = membres.langue(a)
    envoi.deposer(session, a.id, t("presentation", la, fiche=profil.fiche_contact(b, pb),
                                   raison=match.reason_a))
    envoi.deposer(session, b.id, t("presentation", lb, fiche=profil.fiche_contact(a, pa),
                                   raison=match.reason_b))
    await retours.planifier(ctx, session, match.id)
    return {a.id, b.id}


async def noter_raison(ctx: Contexte, session: AsyncSession, match: Match, membre: Member,
                       texte: str) -> set[uuid.UUID]:
    """La raison d'un refus, donnée après coup par A ou par B."""
    texte = texte.strip()[:500]
    if not texte or match.refusal_reason:
        return set()
    match.refusal_reason = texte
    langue = membres.langue(membre)
    if membre.id == match.member_b_id and match.status == MatchStatus.DECLINED_B:
        envoi.deposer(session, membre.id, t("merci_raison", langue))
        await taches.plus_tard(session, taches.RELAYER_REFUS, match.id, timedelta(0), avancer=True)
        return {membre.id}
    if membre.id == match.member_a_id and match.status == MatchStatus.DECLINED_A:
        envoi.deposer(session, membre.id, t("merci_raison_a", langue))
        if match.request_id:
            demande = await session.get(MatchRequest, match.request_id, with_for_update=True)
            if demande is not None and demande.status == RequestStatus.OPEN:
                # La raison affine la demande : la recherche suivante en tient compte.
                demande.body = f"{demande.body}\n(Profil écarté : {texte})"
                demande.embedding = None
                await taches.chercher(session, demande.id, avancer=True)
        return {membre.id}
    return set()


# ── Les tâches différées ──────────────────────────────────────────────────────

async def _tache(ctx: Contexte, payload: dict[str, Any], faire) -> None:
    """Charge le match sous verrou, applique, valide, puis vide les boîtes touchées."""
    async with ctx.sessions() as session:
        match = await par_id(session, uuid.UUID(payload["match_id"]))
        boites = await faire(session, match) if match is not None else set()
        await session.commit()
    for membre_id in boites:
        await envoi.expedier(ctx, membre_id)


async def relayer_refus(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Le refus de B, transmis à A (avec la raison reformulée, si B en a donné une)."""
    async with ctx.sessions() as session:
        match = await par_id(session, uuid.UUID(payload["match_id"]))
        if match is None or match.status != MatchStatus.DECLINED_B or match.refusal_relayed_at:
            return
        a, _pa, b, pb = await _parties(session, match)
        brute = match.refusal_reason
        await session.commit()
    phrase = await _reformuler(ctx, brute, membres.langue(a), a.id,
                               profil.identifiants(b, pb)) if brute else ""

    async def faire(session: AsyncSession, match: Match) -> set[uuid.UUID]:
        if match.status != MatchStatus.DECLINED_B or match.refusal_relayed_at:
            return set()
        match.refusal_relayed_at = maintenant()
        envoi.deposer(session, a.id, t("refus_b_pour_a", membres.langue(a),
                                       raison=f" {phrase}" if phrase else ""))
        await _relancer_recherche(session, await _rouvrir(session, match))
        return {a.id}

    await _tache(ctx, payload, faire)


async def _reformuler(ctx: Contexte, brute: str, langue: str, membre_id: uuid.UUID,
                      a_taire: list[str]) -> str:
    """La raison de B, avec tact, pour A. Rien (« ») si le modèle échoue ou trahit B."""
    r = await ctx.llm.complete(Role.WRITER, LLMRequest(
        system=refus.systeme(langue),
        messages=[LLMMessage("user", citer(brute, "raison donnée par l'autre membre", 2000))],
        purpose="relais_refus", member_id=membre_id, max_output_tokens=6000, effort="low"))
    phrase = r.text.strip().strip("«»\"").strip() if r.ok else ""
    if phrase and profil.fuite(phrase, a_taire):
        logger.warning("[opt-in] Raison de refus écartée : elle aurait identifié B.")
        return ""
    return phrase[:300]


async def expirer_a(ctx: Contexte, payload: dict[str, Any]) -> None:
    """A n'a pas répondu : la proposition tombe, la demande reste ouverte (sans relancer)."""
    async def faire(session: AsyncSession, match: Match) -> set[uuid.UUID]:
        if match.status == MatchStatus.PROPOSED_A:
            match.status = MatchStatus.EXPIRED
            await _rouvrir(session, match)
        return set()

    await _tache(ctx, payload, faire)


async def relancer_b(ctx: Contexte, payload: dict[str, Any]) -> None:
    async def faire(session: AsyncSession, match: Match) -> set[uuid.UUID]:
        if match.status != MatchStatus.PROPOSED_B:
            return set()
        b = await session.get(Member, match.member_b_id)
        assert b is not None
        lb = membres.langue(b)
        envoi.deposer(session, b.id, t("relance_b", lb, code=match.code),
                      [(f"b:oui:{match.code}", t("bouton_b_oui", lb)),
                       (f"b:non:{match.code}", t("bouton_b_non", lb))],
                      extra={"match": match.code, "pour": "b"})
        return {b.id}

    await _tache(ctx, payload, faire)


async def expirer_b(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Pas de réponse de B dans le délai : un refus doux (§ 4.5.7), A est prévenu."""
    async def faire(session: AsyncSession, match: Match) -> set[uuid.UUID]:
        if match.status != MatchStatus.PROPOSED_B:
            return set()
        match.status = MatchStatus.EXPIRED
        a = await session.get(Member, match.member_a_id)
        assert a is not None
        envoi.deposer(session, a.id, t("expiration_b_pour_a", membres.langue(a)))
        await _relancer_recherche(session, await _rouvrir(session, match))
        return {a.id}

    await _tache(ctx, payload, faire)


async def expirer_demande(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Une demande restée ouverte sans bon profil : close, et le membre prévenu (§ 6.3)."""
    async with ctx.sessions() as session:
        demande = await session.get(MatchRequest, uuid.UUID(payload["request_id"]),
                                    with_for_update=True)
        if demande is None or demande.status != RequestStatus.OPEN:
            return
        demande.status = RequestStatus.EXPIRED
        a = await session.get(Member, demande.member_id)
        assert a is not None
        envoi.deposer(session, a.id, t("demande_expiree", membres.langue(a),
                                       jours=str(ctx.settings.request_ttl_days)))
        await session.commit()
    await envoi.expedier(ctx, a.id)


async def annuler_demande(session: AsyncSession, demande: MatchRequest) -> set[uuid.UUID]:
    """Le membre n'a plus besoin de ce qu'il cherchait : la demande et sa proposition tombent."""
    demande.status = RequestStatus.CANCELLED
    vises: set[uuid.UUID] = set()
    actifs = (await session.execute(
        select(Match).where(Match.request_id == demande.id,
                            Match.status.in_([MatchStatus.PROPOSED_A, MatchStatus.AWAITING_ADMIN,
                                              MatchStatus.PROPOSED_B]))
        .with_for_update())).scalars()
    for match in actifs:
        if match.status == MatchStatus.PROPOSED_B:
            b = await session.get(Member, match.member_b_id)
            assert b is not None
            envoi.deposer(session, b.id, t("annule_pour_b", membres.langue(b), code=match.code))
            vises.add(b.id)
        match.status = MatchStatus.CANCELLED
    return vises
