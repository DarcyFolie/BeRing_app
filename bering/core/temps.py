"""
L'heure et le jour.

Tout ce qui est STOCKÉ est en UTC, avec son fuseau (`timestamptz`) : Bhoa
rangeait des `time.time()` en flottants, illisibles dans une requête SQL et sans
fuseau. Tout ce qui est DIT à un membre ou à un modèle (« aujourd'hui »,
« jeudi ») est le jour de BRUXELLES : à 0 h 30 à Bruxelles, il est encore la
veille en UTC — treize tests de Bhoa rougissaient chaque nuit pour cette raison.
"""
from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

BRUXELLES = ZoneInfo("Europe/Brussels")


def maintenant() -> datetime:
    """L'instant présent, en UTC, avec son fuseau."""
    return datetime.now(UTC)


def aujourdhui() -> date:
    """Le jour qu'il est à Bruxelles — jamais `date.today()` (fuseau du conteneur)."""
    return datetime.now(BRUXELLES).date()


def depuis_horodatage(secondes: str | int | float) -> datetime:
    """Un horodatage Unix (celui des notifications de Meta) en UTC."""
    return datetime.fromtimestamp(int(secondes), UTC)
