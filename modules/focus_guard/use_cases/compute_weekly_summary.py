"""Cas d'usage : agréger une fenêtre glissante de 7 jours en `WeeklySummary`."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from modules.focus_guard.detector import ActivityCategory
from modules.focus_guard.entities.activity_summary import DailyTotal, WeeklySummary
from modules.focus_guard.use_cases._activity_aggregation import top_apps
from modules.focus_guard.use_cases.activity_repository import ActivityRepository, ActivityRow

_WINDOW_DAYS = 7


class ComputeWeeklySummary:
    """Construit le bilan hebdomadaire — fenêtre glissante de 7 jours (pas calendaire).

    Reste cohérent quel que soit le jour de consultation (choix KISS).
    """

    def __init__(self, repository: ActivityRepository) -> None:
        """Initialise le cas d'usage.

        Args:
            repository: Port de stockage de l'activité brute.
        """
        self._repository = repository

    def execute(self, end_day: date | None = None) -> WeeklySummary:
        """Calcule le bilan des 7 jours se terminant à `end_day`.

        Args:
            end_day: Dernier jour de la fenêtre. `None` = aujourd'hui.

        Returns:
            Le bilan hebdomadaire agrégé.
        """
        target_end_day = end_day or datetime.now().date()
        start_day = target_end_day - timedelta(days=_WINDOW_DAYS - 1)
        rows_by_day = self._repository.get_range_rows(start_day, target_end_day)
        alert_counts = self._repository.get_alert_counts_range(start_day, target_end_day)

        daily_totals = tuple(
            _daily_total(day, rows_by_day.get(day, []))
            for day in (start_day + timedelta(days=offset) for offset in range(_WINDOW_DAYS))
        )
        all_rows = [row for rows in rows_by_day.values() for row in rows]
        return WeeklySummary(
            end_day=target_end_day,
            daily_totals=daily_totals,
            alert_count=sum(alert_counts.values()),
            top_productive_apps=top_apps(all_rows, ActivityCategory.PRODUCTIVE),
            top_distracting_apps=top_apps(all_rows, ActivityCategory.DISTRACTING),
        )


def _daily_total(day: date, rows: list[ActivityRow]) -> DailyTotal:
    productive_seconds = sum(
        row.seconds for row in rows if row.category is ActivityCategory.PRODUCTIVE
    )
    distracting_seconds = sum(
        row.seconds for row in rows if row.category is ActivityCategory.DISTRACTING
    )
    return DailyTotal(
        day=day, productive_seconds=productive_seconds, distracting_seconds=distracting_seconds
    )
