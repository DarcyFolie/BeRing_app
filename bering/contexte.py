"""
Les services du processus, créés UNE fois au démarrage (lifespan) et passés
explicitement à qui en a besoin. Jamais instanciés ailleurs : dans Bhoa, un
client de modèle créé en dehors du lifespan contournait la configuration.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bering.config import Settings
from bering.jobs.file import Travailleur
from bering.llm.service import LLMService
from bering.whatsapp.client import ClientWhatsApp


@dataclass
class Contexte:
    settings: Settings
    sessions: async_sessionmaker[AsyncSession]
    llm: LLMService
    whatsapp: ClientWhatsApp | None
    # Les numéros des admins (ADMIN_PHONES), normalisés.
    admins: frozenset[str] = frozenset()
    # Posé juste après la construction (il a besoin des gestionnaires, qui
    # ont besoin du contexte).
    travailleur: Travailleur | None = None

    def reveiller_file(self) -> None:
        if self.travailleur is not None:
            self.travailleur.reveiller()
