"""La mémoire résumée : ce qui sort de la fenêtre des derniers messages se plie, sans bloquer un tour."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select

from bering.core.temps import maintenant
from bering.db.models import Direction, Job, JobStatus, MemberProfile, Message, MessageStatus
from bering.services import memoire
from tests.conftest import adherent, echu, ecrire, taches_en_attente
from tests.faux import brancher


async def _echanges(ctx, membre_id, n: int, *, en_attente: set[int] = frozenset(),
                    il_y_a: timedelta = timedelta(hours=2)) -> list:
    """`n` messages alternés (membre, BeRing), une minute d'écart ; rend leurs dates."""
    debut = maintenant() - il_y_a
    dates = []
    async with ctx.sessions() as session:
        for i in range(1, n + 1):
            entrant = i % 2 == 1
            statut = (MessageStatus.PENDING if i in en_attente
                      else MessageStatus.DONE if entrant else MessageStatus.SENT)
            date = debut + timedelta(minutes=i)
            session.add(Message(id=uuid.uuid4(), member_id=membre_id,
                                direction=Direction.IN if entrant else Direction.OUT,
                                kind="text", body=f"message n°{i}", status=statut,
                                created_at=date))
            dates.append(date)
        await session.commit()
    return dates


async def _profil(ctx, membre_id) -> MemberProfile:
    async with ctx.sessions() as session:
        return await session.get(MemberProfile, membre_id)


async def test_ce_qui_sort_de_la_fenetre_se_plie(ctx):
    s = brancher(ctx)
    a = await adherent(ctx)
    dates = await _echanges(ctx, a.id, 20, en_attente={4})
    await memoire.resumer(ctx, {"member_id": str(a.id)})

    [appel] = s.appels("memoire")
    contenu = appel.messages[0].content
    # 19 messages vus (le n°4 n'est jamais parti) ; les 12 derniers restent tels quels.
    assert "message n°1\n" in contenu and "message n°8" in contenu
    assert "message n°4" not in contenu and "message n°9" not in contenu
    assert "DONNEES_EXTERNES" in contenu and "(vide)" in contenu
    p = await _profil(ctx, a.id)
    assert p.memory == "- Prépare une levée seed pour Verdure."
    assert p.memory_until == dates[7]

    # Rien de neuf à plier : pas d'appel.
    await memoire.resumer(ctx, {"member_id": str(a.id)})
    assert len(s.appels("memoire")) == 1


async def test_la_memoire_d_avant_est_reprise(ctx):
    s = brancher(ctx)
    a = await adherent(ctx)
    await _echanges(ctx, a.id, 20)
    await memoire.resumer(ctx, {"member_id": str(a.id)})
    await _echanges(ctx, a.id, 10, il_y_a=timedelta(hours=1))   # dix de plus, plus récents
    await memoire.resumer(ctx, {"member_id": str(a.id)})
    deuxieme = s.appels("memoire")[-1].messages[0].content
    assert "- Prépare une levée seed pour Verdure." in deuxieme


async def test_peu_de_messages_pas_d_appel(ctx):
    s = brancher(ctx)
    a = await adherent(ctx)
    await _echanges(ctx, a.id, memoire.HISTORIQUE + memoire.A_PLIER - 1)
    await memoire.resumer(ctx, {"member_id": str(a.id)})
    assert s.appels("memoire") == []


async def test_la_memoire_entre_dans_la_situation_et_se_replanifie(ctx, client):
    s = brancher(ctx)
    a = await adherent(ctx)
    async with ctx.sessions() as session:
        p = MemberProfile(member_id=a.id, memory="- A quitté son associé en novembre.")
        session.add(p)
        await session.commit()
    await ecrire(client, "Bonjour")
    await ctx.travailleur.vider()
    [analyse] = s.appels("analyse_tour")
    assert "A quitté son associé en novembre." in analyse.system
    [redaction] = s.appels("reponse_membre")
    assert "A quitté son associé en novembre." in redaction.system
    assert ("resumer", {"member_id": str(a.id)}) in await taches_en_attente(ctx)


async def test_modele_en_panne_la_tache_est_rejouee(ctx):
    s = brancher(ctx)
    s.pannes.add("memoire")
    a = await adherent(ctx)
    await _echanges(ctx, a.id, 20)
    async with ctx.sessions() as session:
        await memoire.planifier(session, a.id)
        await session.commit()
    await echu(ctx, "resumer")
    async with ctx.sessions() as session:
        job = (await session.execute(select(Job).where(Job.kind == "resumer"))).scalar_one()
    assert (job.status, job.attempts) == (JobStatus.QUEUED, 1)
    assert (await _profil(ctx, a.id)).memory is None
