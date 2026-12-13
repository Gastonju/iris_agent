"""Agrégation partagée entre `ComputeDailySummary` et `ComputeWeeklySummary`.

Module privé (préfixe `_`) : pas un port, juste une fonction pure factorisée
pour éviter la duplication entre les deux cas d'usage.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

from modules.focus_guard.detector import ActivityCategory
from modules.focus_guard.entities.activity_summary import AppTime
from modules.focus_guard.use_cases.activity_repository import ActivityRow

TOP_APPS_LIMIT = 5


def top_apps(
    rows: Sequence[ActivityRow], category: ActivityCategory, *, limit: int = TOP_APPS_LIMIT
) -> tuple[AppTime, ...]:
    """Classe les applications d'une catégorie par temps cumulé décroissant.

    Args:
        rows: Lignes brutes à agréger.
        category: Catégorie à filtrer (productif ou distrayant).
        limit: Nombre maximal d'applications retournées.

    Returns:
        Les `limit` applications les plus chronophages de cette catégorie.
    """
    totals: dict[str, int] = defaultdict(int)
    for row in rows:
        if row.category is category:
            totals[row.label] += row.seconds
    ranked = sorted(totals.items(), key=lambda item: item[1], reverse=True)
    return tuple(AppTime(label=label, seconds=seconds) for label, seconds in ranked[:limit])
