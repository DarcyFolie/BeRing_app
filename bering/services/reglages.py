"""
Les réglages que l'équipe change en conversation (« validation off »), rangés
dans `app_settings`. La configuration (`Settings`) donne la valeur de départ ;
une valeur posée par l'équipe l'emporte ensuite, sans redémarrage.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from bering.core.temps import maintenant
from bering.db.models import AppSetting

VALIDATION_ADMIN = "validation_admin"


async def lire(session: AsyncSession, cle: str, defaut: Any) -> Any:
    valeur = (await session.execute(
        select(AppSetting.value).where(AppSetting.key == cle))).scalar_one_or_none()
    return defaut if valeur is None else valeur


async def ecrire(session: AsyncSession, cle: str, valeur: Any) -> None:
    await session.execute(
        insert(AppSetting).values(key=cle, value=valeur)
        .on_conflict_do_update(index_elements=[AppSetting.key],
                               set_={"value": valeur, "updated_at": maintenant()}))


async def validation_admin(session: AsyncSession, defaut: bool) -> bool:
    """L'équipe valide-t-elle chaque proposition avant qu'elle parte chez B ?"""
    return bool(await lire(session, VALIDATION_ADMIN, defaut))
