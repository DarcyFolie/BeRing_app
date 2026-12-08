"""
Alembic, en asynchrone. L'adresse vient de `Settings.database_url` (ou de
`-x url=…`, ce que font les tests pour viser leur propre base).

Règle reprise de Bhoa : une révision `--autogenerate` sur une base à jour doit
sortir VIDE. Si elle ne l'est pas, on corrige le MODÈLE — on n'applique pas le
diff (un test le vérifie : tests/test_migrations.py).
"""
from __future__ import annotations

import asyncio

from alembic import context
from pgvector.sqlalchemy import Vector
from sqlalchemy.engine import Connection

from bering.config import get_settings
from bering.core.chiffrement import EncryptedJSON, EncryptedString
from bering.db.models import Base, contraintes_de_statut
from bering.db.session import creer_moteur

target_metadata = Base.metadata
_CONTRAINTES_DE_STATUT = set(contraintes_de_statut(target_metadata))


def _inclure(objet, nom, type_, reflechi, compare_a) -> bool:
    """
    Les CHECK des statuts sont liés à leur type : Alembic ne les compare pas et
    les croirait supprimés. Ils sont vérifiés à part (tests/test_migrations.py).
    """
    return not (type_ == "check_constraint" and reflechi and nom in _CONTRAINTES_DE_STATUT)


def _rendre(type_, objet, autogen_context):
    """
    Une colonne chiffrée s'écrit `sa.Text()` dans la migration : la base ne voit
    que du texte, et une migration ne doit pas importer le code de l'application
    (qui changera, elle non).
    """
    if type_ == "type" and isinstance(objet, (EncryptedString, EncryptedJSON)):
        return "sa.Text()"
    if type_ == "type" and isinstance(objet, Vector):
        autogen_context.imports.add("from pgvector.sqlalchemy import Vector")
        return f"Vector({objet.dim})"
    return False


def _url() -> str:
    return context.get_x_argument(as_dictionary=True).get("url") or get_settings().database_url


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True,
                      compare_type=True, render_item=_rendre,
                      include_object=_inclure)
    with context.begin_transaction():
        context.run_migrations()


def _executer(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True,
                      render_item=_rendre, include_object=_inclure)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    moteur = creer_moteur(_url())
    async with moteur.connect() as connexion:
        await connexion.run_sync(_executer)
    await moteur.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
