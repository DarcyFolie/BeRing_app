"""
Le point de la semaine (§ 4.8) : qui reçoit la question, le message rédigé
(ou son texte fixe) suivi de la proposition d'appel, et l'espacement.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from bering.core.temps import maintenant
from bering.db.models import Direction, Member, MemberProfile, MemberType, Message
from bering.services import nouvelles, profil
from bering.textes import t
from tests.conftest import adherent
from tests.faux import brancher

IL_Y_A_LONGTEMPS = timedelta(days=30)


async def _ancien(ctx, numero: str = "32470123456", *, accueil_fini: bool = True,
                  ecrit_il_y_a: timedelta = timedelta(days=5), **champs) -> Member:
    """Un membre inscrit depuis un mois, accueil terminé, silencieux depuis `ecrit_il_y_a`."""
    m = await adherent(ctx, numero, **champs)
    async with ctx.sessions() as session:
        membre = await session.get(Member, m.id)
        membre.created_at = maintenant() - IL_Y_A_LONGTEMPS
        membre.last_inbound_at = maintenant() - ecrit_il_y_a
        p = await profil.obtenir(session, m.id)
        p.role, p.projects = "fondatrice", "Prépare une levée seed"
        if accueil_fini:
            p.summary_sent_at = maintenant() - IL_Y_A_LONGTEMPS
        await session.commit()
    return m


async def _eligibles(ctx) -> set:
    async with ctx.sessions() as session:
        return set((await session.execute(nouvelles.eligibles(ctx))).scalars())


async def _sortis(ctx, membre_id) -> list[str]:
    async with ctx.sessions() as session:
        return list((await session.execute(
            select(Message.body).where(Message.member_id == membre_id,
                                       Message.direction == Direction.OUT)
            .order_by(Message.created_at))).scalars())


async def test_qui_recoit_le_point(ctx):
    brancher(ctx)
    oui = await _ancien(ctx, "32470000001")
    expert = await _ancien(ctx, "32470000002", member_type=MemberType.EXPERT)
    accueil = await _ancien(ctx, "32470000003", accueil_fini=False)
    bavard = await _ancien(ctx, "32470000004", ecrit_il_y_a=timedelta(hours=5))
    nouveau = await adherent(ctx, "32470000005")
    recent = await _ancien(ctx, "32470000006")
    async with ctx.sessions() as session:
        (await session.get(MemberProfile, recent.id)).checkin_at = maintenant() - timedelta(days=2)
        await session.commit()
    ids = await _eligibles(ctx)
    assert oui.id in ids
    for exclu in (expert, accueil, bavard, nouveau, recent):
        assert exclu.id not in ids


async def test_le_point_redige_puis_l_appel_propose(ctx):
    s = brancher(ctx)
    m = await _ancien(ctx)
    await nouvelles.demander(ctx, {"member_id": str(m.id)})
    [message] = await _sortis(ctx, m.id)
    assert message == ("Bonjour Camille ! Où en est votre levée seed ?\n\n"
                       + t("nouvelles_appel", "fr"))
    [redaction] = s.appels("nouvelles")
    assert "Prépare une levée seed" in redaction.system
    assert redaction.system.rstrip().endswith("Réponds en français, en vouvoyant.")
    async with ctx.sessions() as session:
        assert (await session.get(MemberProfile, m.id)).checkin_at is not None

    # Une fois par semaine : la tâche rejouée ne repart pas.
    await nouvelles.demander(ctx, {"member_id": str(m.id)})
    assert len(await _sortis(ctx, m.id)) == 1


async def test_sans_redacteur_le_texte_fixe(ctx):
    s = brancher(ctx)
    s.pannes.add("nouvelles")
    m = await _ancien(ctx, first_name="Camille")
    await nouvelles.demander(ctx, {"member_id": str(m.id)})
    [message] = await _sortis(ctx, m.id)
    assert message == (t("nouvelles", "fr", nom=" Camille") + "\n\n"
                       + t("nouvelles_appel", "fr"))


async def test_la_reponse_suivante_sait_que_le_point_a_ete_demande(ctx, client):
    from tests.conftest import ecrire
    s = brancher(ctx)
    m = await _ancien(ctx)
    await nouvelles.demander(ctx, {"member_id": str(m.id)})
    await ecrire(client, "On a signé deux clients, la levée avance")
    await ctx.travailleur.vider()
    [redaction] = s.appels("reponse_membre")
    assert "Tu lui as demandé de ses nouvelles récemment" in redaction.system
