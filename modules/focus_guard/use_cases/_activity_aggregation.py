"""Agrégation partagée entre `ComputeDailySummary`, `ComputeWeeklySummary` et
`ComputeMonthlySummary`.

Module privé (préfixe `_`) : pas un port, juste des fonctions pures
factorisées pour éviter la duplication entre les trois cas d'usage.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime, timedelta

from modules.focus_guard.detector import ActivityCategory
from modules.focus_guard.entities.activity_summary import AppTime, DailyTotal
from modules.focus_guard.use_cases.activity_repository import ActivityRepository, ActivityRow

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


def daily_total(day: date, rows: Sequence[ActivityRow]) -> DailyTotal:
    """Agrège les lignes brutes d'un jour en totaux productif/distrayant."""
    productive = ActivityCategory.PRODUCTIVE
    distracting = ActivityCategory.DISTRACTING
    productive_seconds = sum(row.seconds for row in rows if row.category is productive)
    distracting_seconds = sum(row.seconds for row in rows if row.category is distracting)
    return DailyTotal(
        day=day, productive_seconds=productive_seconds, distracting_seconds=distracting_seconds
    )


def range_summary_parts(
    repository: ActivityRepository, end_day: date | None, window_days: int
) -> tuple[tuple[DailyTotal, ...], int, tuple[AppTime, ...], tuple[AppTime, ...]]:
    """Agrège une fenêtre glissante de `window_days` jours se terminant à `end_day`.

    Partagé par `ComputeWeeklySummary`/`ComputeMonthlySummary` (DRY) : seule
    la longueur de la fenêtre change entre les deux.

    Args:
        repository: Port de stockage de l'activité brute.
        end_day: Dernier jour de la fenêtre. `None` = aujourd'hui.
        window_days: Nombre de jours de la fenêtre (bornes incluses).

    Returns:
        `(totaux_par_jour, nombre_d_alertes, top_apps_productives,
        top_apps_distrayantes)`.
    """
    target_end_day = end_day or datetime.now().date()
    start_day = target_end_day - timedelta(days=window_days - 1)
    rows_by_day = repository.get_range_rows(start_day, target_end_day)
    alert_counts = repository.get_alert_counts_range(start_day, target_end_day)

    daily_totals = tuple(
        daily_total(day, rows_by_day.get(day, []))
        for day in (start_day + timedelta(days=offset) for offset in range(window_days))
    )
    all_rows = [row for rows in rows_by_day.values() for row in rows]
    return (
        daily_totals,
        sum(alert_counts.values()),
        top_apps(all_rows, ActivityCategory.PRODUCTIVE),
        top_apps(all_rows, ActivityCategory.DISTRACTING),
    )
