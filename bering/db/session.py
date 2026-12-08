"""
La connexion à PostgreSQL (SQLAlchemy 2, asynchrone, asyncpg).

Bhoa était synchrone : chaque appel au modèle ou à Meta occupait un fil
d'exécution, et le parallélisme se payait en verrous et en `threading.local`.
BeRing passe son temps à ATTENDRE (Meta, les modèles, la base) : l'asynchrone
est la forme naturelle de ce travail.

Règle d'usage : ne jamais garder une transaction ouverte pendant un appel
réseau (Meta, modèle). On écrit, on valide, on appelle, puis on rouvre pour
écrire le résultat. Une transaction qui attend un modèle quinze secondes tient
des verrous quinze secondes.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from bering.config import get_settings

_engine: AsyncEngine | None = None
_factory: async_sessionmaker[AsyncSession] | None = None


def creer_moteur(url: str) -> AsyncEngine:
    return create_async_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)


def initialiser(url: str | None = None) -> async_sessionmaker[AsyncSession]:
    """Crée le moteur du processus (au lifespan, ou par les tests)."""
    global _engine, _factory
    _engine = creer_moteur(url or get_settings().database_url)
    _factory = async_sessionmaker(_engine, expire_on_commit=False)
    return _factory


def sessions() -> async_sessionmaker[AsyncSession]:
    if _factory is None:
        raise RuntimeError("La base n'est pas initialisée (db.session.initialiser).")
    return _factory


async def fermer() -> None:
    global _engine, _factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _factory = None
