"""
Les tâches différées du matching et du double opt-in : leurs noms, et la façon
de les planifier. Un module à part pour que les services se planifient les uns
les autres sans s'importer en rond ; `main.construire_contexte` relie chaque
nom à son gestionnaire.

Toutes portent des identifiants, jamais un contenu, et une `dedup_key` : une
tâche planifiée deux fois n'existe qu'une fois.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from bering.jobs import file

CHERCHER = "chercher"                # chercher un profil pour une demande ouverte
PLONGER = "plonger"                  # recalculer les vecteurs d'un profil, revoir les demandes
RELAYER_REFUS = "relayer_refus"      # transmettre à A le refus de B (avec sa raison)
EXPIRER_A = "expirer_a"              # A n'a pas répondu à la proposition
RELANCER_B = "relancer_b"            # B n'a pas encore répondu : un rappel
EXPIRER_B = "expirer_b"              # B n'a pas répondu : refus doux
EXPIRER_DEMANDE = "expirer_demande"  # une demande restée sans bon profil
EXPLORER = "explorer"                # une demande vague : les pistes du cercle, à choisir
SUGGERER = "suggerer"                # après des nouvelles ou un appel : une suggestion

# Le temps de finir la conversation avant de suggérer quoi que ce soit.
DELAI_SUGGESTION = timedelta(minutes=20)

# Les recherches passent une à une : deux recherches simultanées pourraient
# réserver le même membre B pour deux demandes.
CLE_MATCHING = "matching"


async def chercher(session: AsyncSession, demande_id: uuid.UUID, *, premiere: bool = False,
                   delai: timedelta = timedelta(0), avancer: bool = False) -> None:
    """`premiere` : la recherche qui suit la demande — c'est elle qui dit « personne pour l'instant »."""
    await file.ajouter(session, CHERCHER, {"request_id": str(demande_id), "premiere": premiere},
                       dedup_key=f"{CHERCHER}:{demande_id}", concurrency_key=CLE_MATCHING,
                       delai=delai, avancer=avancer)


async def explorer(session: AsyncSession, demande_id: uuid.UUID) -> None:
    await file.ajouter(session, EXPLORER, {"request_id": str(demande_id)},
                       dedup_key=f"{EXPLORER}:{demande_id}", concurrency_key=CLE_MATCHING)


async def suggerer(session: AsyncSession, membre_id: uuid.UUID) -> None:
    await file.ajouter(session, SUGGERER, {"member_id": str(membre_id)},
                       dedup_key=f"{SUGGERER}:{membre_id}", concurrency_key=CLE_MATCHING,
                       delai=DELAI_SUGGESTION)


async def plonger(session: AsyncSession, membre_id: uuid.UUID) -> None:
    await file.ajouter(session, PLONGER, {"member_id": str(membre_id)},
                       dedup_key=f"{PLONGER}:{membre_id}", delai=timedelta(seconds=5))


async def plus_tard(session: AsyncSession, genre: str, match_id: uuid.UUID, delai: timedelta, *,
                    avancer: bool = False) -> None:
    await file.ajouter(session, genre, {"match_id": str(match_id)},
                       dedup_key=f"{genre}:{match_id}", concurrency_key=CLE_MATCHING,
                       delai=delai, avancer=avancer)


async def expirer_demande(session: AsyncSession, demande_id: uuid.UUID, delai: timedelta) -> None:
    await file.ajouter(session, EXPIRER_DEMANDE, {"request_id": str(demande_id)},
                       dedup_key=f"{EXPIRER_DEMANDE}:{demande_id}", concurrency_key=CLE_MATCHING,
                       delai=delai)
