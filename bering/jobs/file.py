"""
La file de tâches, dans PostgreSQL (`jobs`), et son travailleur.

Pourquoi en base plutôt qu'une file en mémoire ou un Redis :
- une tâche créée dans la MÊME transaction que ce qui la motive (le message
  rangé) existe si et seulement si le message existe — ni tour fantôme, ni
  message oublié ;
- un redémarrage ne perd rien : une tâche « en cours » dont le bail a expiré
  est reprise ;
- le planificateur de la phase 4 (relances, délais d'opt-in, retours après
  rencontre) n'est rien d'autre qu'une tâche avec une date (`delai`).

Trois garanties, tenues par le SQL et pas par le processus :
- `FOR UPDATE SKIP LOCKED` : deux travailleurs ne prennent jamais la même tâche ;
- `dedup_key` : une seule tâche EN ATTENTE par clé (index unique partiel) —
  trois messages en rafale font un seul tour ;
- `concurrency_key` : deux tâches de même clé ne tournent jamais ensemble
  (un membre = un tour à la fois).
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import func, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bering.core.temps import maintenant
from bering.db.models import Job, JobStatus

logger = logging.getLogger(__name__)

BAIL = timedelta(minutes=10)       # au-delà, une tâche « en cours » est reprise
SONDAGE = 1.0                      # secondes entre deux regards sur la file
PARALLELE = 8                      # tâches menées de front par processus


async def ajouter(session: AsyncSession, kind: str, payload: dict[str, Any], *,
                  dedup_key: str | None = None, concurrency_key: str | None = None,
                  delai: timedelta = timedelta(0), max_attempts: int = 5,
                  avancer: bool = False) -> bool:
    """
    Ajoute une tâche DANS la transaction de l'appelant (qui valide).
    Rend `False` si une tâche en attente porte déjà cette `dedup_key` — sauf
    `avancer` : la tâche en attente est alors avancée à cette date si elle
    est plus proche (une raison de refus arrivée tôt fait partir tout de suite
    le relais prévu dans douze heures).
    """
    insertion = insert(Job).values(
        kind=kind, payload=payload, status=JobStatus.QUEUED, dedup_key=dedup_key,
        concurrency_key=concurrency_key, run_at=maintenant() + delai,
        attempts=0, max_attempts=max_attempts)
    cible = {"index_elements": [Job.dedup_key],
             "index_where": text("status = 'en_attente' AND dedup_key IS NOT NULL")}
    if avancer:
        requete = insertion.on_conflict_do_update(
            **cible, set_={"run_at": func.least(Job.run_at, insertion.excluded.run_at)})
    else:
        requete = insertion.on_conflict_do_nothing(**cible)
    return (await session.execute(requete.returning(Job.id))).scalar_one_or_none() is not None


@dataclass(frozen=True)
class TacheReclamee:
    id: int
    kind: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int
    concurrency_key: str | None


# Une tâche dont le bail a expiré alors qu'elle avait épuisé ses essais a fait
# tomber le processus autant de fois : on l'abandonne au lieu de la relancer.
_ABANDONNER_EXPIREES = text("""
UPDATE jobs SET status = 'abandonnee', finished_at = now(), locked_until = NULL,
       updated_at = now(),
       last_error = coalesce(last_error || ' — ', '') || 'bail expiré au dernier essai'
WHERE status = 'en_cours' AND locked_until < now() AND attempts >= max_attempts
RETURNING id, kind
""")

_RECLAMER = text("""
UPDATE jobs SET status = 'en_cours', attempts = attempts + 1,
       locked_until = now() + make_interval(secs => :bail), updated_at = now()
WHERE id IN (
    SELECT j.id FROM jobs j
    WHERE ((j.status = 'en_attente' AND j.run_at <= now())
           OR (j.status = 'en_cours' AND j.locked_until < now()
               AND j.attempts < j.max_attempts))
      AND (j.concurrency_key IS NULL OR NOT EXISTS (
            SELECT 1 FROM jobs r
            WHERE r.concurrency_key = j.concurrency_key AND r.id <> j.id
              AND r.status = 'en_cours' AND r.locked_until >= now()))
    ORDER BY j.run_at, j.id
    FOR UPDATE SKIP LOCKED
    LIMIT :n)
RETURNING id, kind, payload, attempts, max_attempts, concurrency_key
""")


async def reclamer(sessions: async_sessionmaker[AsyncSession], n: int) -> list[TacheReclamee]:
    async with sessions() as session:
        for id_, kind in (await session.execute(_ABANDONNER_EXPIREES)).all():
            logger.error("[file] Tâche %s (%s) ABANDONNÉE : bail expiré au dernier essai.",
                         id_, kind)
        lignes = (await session.execute(
            _RECLAMER, {"bail": BAIL.total_seconds(), "n": n})).all()
        taches = [TacheReclamee(*ligne) for ligne in lignes]
        # Deux tâches de même clé dans le même lot : on rend la seconde à la
        # file (le SQL ne voit pas les tâches qu'il réclame lui-même).
        vues: set[str] = set()
        gardees: list[TacheReclamee] = []
        for t in sorted(taches, key=lambda t: t.id):
            if t.concurrency_key and t.concurrency_key in vues:
                await session.execute(update(Job).where(Job.id == t.id).values(
                    status=JobStatus.QUEUED, attempts=Job.attempts - 1, locked_until=None))
                continue
            if t.concurrency_key:
                vues.add(t.concurrency_key)
            gardees.append(t)
        await session.commit()
    return gardees


async def terminer(sessions: async_sessionmaker[AsyncSession], tache_id: int) -> None:
    async with sessions() as session:
        await session.execute(update(Job).where(Job.id == tache_id).values(
            status=JobStatus.DONE, finished_at=maintenant(), locked_until=None, last_error=None))
        await session.commit()


def recul(tentatives: int) -> timedelta:
    """5 s, 10 s, 20 s… plafonné à une heure."""
    return timedelta(seconds=min(5 * 2 ** max(tentatives - 1, 0), 3600))


async def echouer(sessions: async_sessionmaker[AsyncSession], tache: TacheReclamee,
                  erreur: str) -> None:
    abandon = tache.attempts >= tache.max_attempts
    valeurs: dict[str, Any] = {"last_error": erreur[:2000], "locked_until": None}
    if abandon:
        valeurs |= {"status": JobStatus.DEAD, "finished_at": maintenant()}
    else:
        valeurs |= {"status": JobStatus.QUEUED, "run_at": maintenant() + recul(tache.attempts)}
    async with sessions() as session:
        await session.execute(update(Job).where(Job.id == tache.id).values(**valeurs))
        await session.commit()
    if abandon:
        logger.error("[file] Tâche %s (%s) ABANDONNÉE après %d essais : %s",
                     tache.id, tache.kind, tache.attempts, erreur[:300])


Gestionnaire = Callable[[dict[str, Any]], Awaitable[None]]


class Travailleur:
    """
    La boucle qui vide la file, dans le processus de l'API (un seul processus
    au MVP ; plusieurs travailleurs seraient sûrs, grâce au SQL ci-dessus).
    """

    def __init__(self, sessions: async_sessionmaker[AsyncSession],
                 gestionnaires: dict[str, Gestionnaire]):
        self._sessions = sessions
        self._gestionnaires = gestionnaires
        self._reveil = asyncio.Event()
        self._arret = asyncio.Event()
        self._boucle: asyncio.Task | None = None
        self._en_vol: set[asyncio.Task] = set()

    def reveiller(self) -> None:
        """Une tâche vient d'être ajoutée : regarder la file sans attendre."""
        self._reveil.set()

    def demarrer(self) -> None:
        self._boucle = asyncio.create_task(self._tourner(), name="travailleur-file")

    async def arreter(self) -> None:
        self._arret.set()
        self._reveil.set()
        if self._boucle:
            await self._boucle
        if self._en_vol:
            # Les tâches en vol finissent ; celles qu'on coupe seront reprises
            # à l'expiration de leur bail.
            await asyncio.wait(self._en_vol, timeout=20)

    async def vider(self) -> int:
        """Exécute tout ce qui est prêt, jusqu'à ce que la file le soit (tests, CLI)."""
        total = 0
        while taches := await reclamer(self._sessions, PARALLELE):
            await asyncio.gather(*(self._executer(t) for t in taches))
            total += len(taches)
        return total

    async def _tourner(self) -> None:
        while not self._arret.is_set():
            place = PARALLELE - len(self._en_vol)
            if place > 0:
                try:
                    taches = await reclamer(self._sessions, place)
                except Exception:
                    logger.exception("[file] Lecture de la file impossible.")
                    taches = []
                for t in taches:
                    tache = asyncio.create_task(self._executer(t))
                    self._en_vol.add(tache)
                    tache.add_done_callback(self._en_vol.discard)
            self._reveil.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._reveil.wait(), timeout=SONDAGE)

    async def _executer(self, tache: TacheReclamee) -> None:
        gestionnaire = self._gestionnaires.get(tache.kind)
        try:
            if gestionnaire is None:
                raise RuntimeError(f"aucun gestionnaire pour « {tache.kind} »")
            await gestionnaire(tache.payload)
        except Exception as exc:
            logger.exception("[file] Tâche %s (%s) en échec, essai %d/%d.",
                             tache.id, tache.kind, tache.attempts, tache.max_attempts)
            await echouer(self._sessions, tache, f"{type(exc).__name__}: {exc}")
        else:
            await terminer(self._sessions, tache.id)
