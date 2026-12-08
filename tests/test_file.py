"""La file de tâches : dédoublonnage, un tour à la fois par membre, reprises et abandons."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, update

from bering.core.temps import maintenant
from bering.db.models import Job, JobStatus
from bering.jobs import file
from bering.jobs.file import Travailleur


async def _ajouter(ctx, **options) -> bool:
    async with ctx.sessions() as session:
        ajoute = await file.ajouter(session, "essai", {"n": 1}, **options)
        await session.commit()
    return ajoute


async def _taches(ctx) -> list[Job]:
    async with ctx.sessions() as session:
        return list((await session.execute(select(Job).order_by(Job.id))).scalars())


async def test_une_seule_tache_en_attente_par_cle(ctx):
    assert await _ajouter(ctx, dedup_key="tour:1")
    assert not await _ajouter(ctx, dedup_key="tour:1")
    assert await _ajouter(ctx, dedup_key="tour:2")
    assert len(await _taches(ctx)) == 2


async def test_une_tache_en_cours_n_empeche_pas_la_suivante(ctx):
    """Un message arrivé pendant un tour doit avoir SON tour après."""
    await _ajouter(ctx, dedup_key="tour:1")
    [reclamee] = await file.reclamer(ctx.sessions, 10)
    assert await _ajouter(ctx, dedup_key="tour:1")
    await file.terminer(ctx.sessions, reclamee.id)


async def test_jamais_deux_taches_de_meme_cle_ensemble(ctx):
    await _ajouter(ctx, concurrency_key="membre:1")
    await _ajouter(ctx, concurrency_key="membre:1")
    await _ajouter(ctx, concurrency_key="membre:2")
    premieres = await file.reclamer(ctx.sessions, 10)
    assert sorted(t.concurrency_key for t in premieres) == ["membre:1", "membre:2"]
    assert await file.reclamer(ctx.sessions, 10) == []        # la 2e de membre:1 attend
    for t in premieres:
        await file.terminer(ctx.sessions, t.id)
    [suivante] = await file.reclamer(ctx.sessions, 10)
    assert suivante.concurrency_key == "membre:1"
    # Rendue à la file plus haut, elle n'a pas perdu d'essai.
    assert suivante.attempts == 1


async def test_une_tache_differee_attend_son_heure(ctx):
    await _ajouter(ctx, delai=timedelta(minutes=5))
    assert await file.reclamer(ctx.sessions, 10) == []


async def test_echec_puis_reprise_avec_recul(ctx):
    essais = []

    async def capricieux(payload):
        essais.append(payload)
        if len(essais) == 1:
            raise RuntimeError("panne passagère")

    travailleur = Travailleur(ctx.sessions, {"essai": capricieux})
    await _ajouter(ctx)
    assert await travailleur.vider() == 1
    [tache] = await _taches(ctx)
    assert (tache.status, tache.attempts) == (JobStatus.QUEUED, 1)
    assert "panne passagère" in tache.last_error
    assert tache.run_at > maintenant() + timedelta(seconds=3)    # recul de 5 s

    async with ctx.sessions() as session:
        await session.execute(update(Job).values(run_at=maintenant()))
        await session.commit()
    assert await travailleur.vider() == 1
    [tache] = await _taches(ctx)
    assert (tache.status, tache.last_error) == (JobStatus.DONE, None)
    assert essais == [{"n": 1}, {"n": 1}]


async def test_abandon_apres_le_dernier_essai(ctx):
    async def toujours_en_panne(_):
        raise RuntimeError("cassé")

    await _ajouter(ctx, max_attempts=1)
    await Travailleur(ctx.sessions, {"essai": toujours_en_panne}).vider()
    [tache] = await _taches(ctx)
    assert tache.status == JobStatus.DEAD and tache.finished_at is not None


async def test_tache_sans_gestionnaire_echoue_proprement(ctx):
    await _ajouter(ctx, max_attempts=1)
    await Travailleur(ctx.sessions, {}).vider()
    [tache] = await _taches(ctx)
    assert tache.status == JobStatus.DEAD and "aucun gestionnaire" in tache.last_error


async def _bail_expire(ctx, essais: int) -> None:
    await _ajouter(ctx, max_attempts=3)
    async with ctx.sessions() as session:
        await session.execute(update(Job).values(
            status=JobStatus.RUNNING, attempts=essais,
            locked_until=maintenant() - timedelta(minutes=1)))
        await session.commit()


async def test_bail_expire_la_tache_est_reprise(ctx):
    """Le processus est tombé pendant la tâche : elle repart."""
    await _bail_expire(ctx, essais=1)
    [tache] = await file.reclamer(ctx.sessions, 10)
    assert tache.attempts == 2


async def test_bail_expire_au_dernier_essai_la_tache_est_abandonnee(ctx):
    """Une tâche qui fait tomber le processus à chaque essai ne tourne pas sans fin."""
    await _bail_expire(ctx, essais=3)
    assert await file.reclamer(ctx.sessions, 10) == []
    [tache] = await _taches(ctx)
    assert tache.status == JobStatus.DEAD and "bail expiré" in tache.last_error


def test_recul_plafonne():
    assert [file.recul(n).total_seconds() for n in (1, 2, 3)] == [5, 10, 20]
    assert file.recul(40) == timedelta(hours=1)
