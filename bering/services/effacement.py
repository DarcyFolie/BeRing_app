"""
L'effacement des données d'un membre (spécification § 8, § 4.9) : il le demande
par email, l'équipe l'exécute sur WhatsApp (« effacer +32… confirmer »).

Ce qui disparaît : ses messages (et ce qui attendait dans sa boîte), son profil
(mémoire et vecteurs compris), ses appels (transcriptions et comptes rendus), ses demandes, ses noms et son email, les
commentaires de retours sur ses rencontres, les textes des propositions où il
figure (raisons, aperçus, raison d'un refus, commentaire de l'équipe), et les
messages de l'équipe qui le nommaient (validations, alertes).

Ce qui reste, sans rien qui le raconte : une ligne-témoin (statut `supprime`
et son numéro, pour reconnaître le numéro et ne plus rien lui envoyer), ses
accords et leur retrait (la preuve, § 8), les propositions réduites à leurs
dates et statuts (le plafond et l'historique de l'autre membre en dépendent),
les notes données sans commentaire (l'agrégat de l'autre), le comptage des
appels au modèle (`llm_calls`, sans contenu).

Les propositions en cours tombent : B est prévenu s'il attendait de répondre ;
la demande de A repart en recherche.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from bering.db.models import (
    MATCH_ACTIFS,
    Call,
    ConsentKind,
    Feedback,
    Match,
    MatchRequest,
    MatchStatus,
    Member,
    MemberProfile,
    MemberStatus,
    Message,
)
from bering.services import envoi, membres, mises_en_relation
from bering.textes import t

EFFACE = "[effacé]"
VERSION = "effacement"


@dataclass
class Bilan:
    messages: int = 0
    demandes: int = 0
    annulees: int = 0
    vises: set[uuid.UUID] | None = None


async def _annuler(session: AsyncSession, m: Member) -> tuple[int, set[uuid.UUID]]:
    """Les propositions en cours où il figure tombent ; l'autre est prévenu ou recherché."""
    vises: set[uuid.UUID] = set()
    actifs = list((await session.execute(
        select(Match).where(or_(Match.member_a_id == m.id, Match.member_b_id == m.id),
                            Match.status.in_(MATCH_ACTIFS)).with_for_update())).scalars())
    for match in actifs:
        if match.member_a_id == m.id:
            if match.status == MatchStatus.PROPOSED_B:
                b = await session.get(Member, match.member_b_id)
                assert b is not None
                envoi.deposer(session, b.id, t("annule_pour_b", membres.langue(b), code=match.code))
                vises.add(b.id)
        else:
            await mises_en_relation.relancer_apres_annulation(session, match)
        match.status = MatchStatus.CANCELLED
    return len(actifs), vises


async def _traces_chez_l_equipe(session: AsyncSession, m: Member) -> int:
    """Les messages de l'équipe qui le nomment (ils portent son numéro), effacés."""
    admins = select(Member.id).where(Member.is_admin.is_(True))
    ids = [x.id for x in (await session.execute(
        select(Message).where(Message.member_id.in_(admins)))).scalars()
        if m.phone in "".join(c for c in (x.body or "") if c.isdigit())]
    if ids:
        await session.execute(delete(Message).where(Message.id.in_(ids)))
    return len(ids)


async def effacer(session: AsyncSession, m: Member) -> Bilan:
    """Efface (dans la transaction de l'appelant). Le membre ne doit pas être un admin."""
    assert not m.is_admin
    annulees, vises = await _annuler(session, m)
    ses_matchs = select(Match.id).where(or_(Match.member_a_id == m.id, Match.member_b_id == m.id))
    await session.execute(update(Match).where(Match.id.in_(ses_matchs)).values(
        reason_a=EFFACE, reason_b=EFFACE, preview_a=EFFACE, preview_b=EFFACE,
        refusal_reason=None, admin_comment=None))
    await session.execute(update(Feedback).where(Feedback.match_id.in_(ses_matchs))
                          .values(comment=None))
    messages = (await session.execute(delete(Message).where(Message.member_id == m.id))).rowcount
    messages += await _traces_chez_l_equipe(session, m)
    demandes = (await session.execute(
        delete(MatchRequest).where(MatchRequest.member_id == m.id))).rowcount
    await session.execute(delete(MemberProfile).where(MemberProfile.member_id == m.id))
    await session.execute(delete(Call).where(Call.member_id == m.id))
    for genre in ConsentKind:
        await membres.consentir(session, m.id, genre, accorde=False, version=VERSION,
                                source="admin")
    m.first_name = m.last_name = m.email = m.wa_profile_name = None
    m.status = MemberStatus.DELETED
    return Bilan(messages, demandes, annulees, vises)
