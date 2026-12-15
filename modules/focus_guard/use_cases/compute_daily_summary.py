"""Cas d'usage : agréger les lignes brutes d'un jour en `DailySummary`."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime

from modules.focus_guard.detector import ActivityCategory
from modules.focus_guard.entities.activity_summary import DailySummary, HourBucket
from modules.focus_guard.use_cases._activity_aggregation import top_apps
from modules.focus_guard.use_cases.activity_repository import ActivityRepository, ActivityRow


class ComputeDailySummary:
    """Construit le bilan agrégé d'un jour à partir des lignes brutes."""

    def __init__(self, repository: ActivityRepository) -> None:
        """Initialise le cas d'usage.

        Args:
            repository: Port de stockage de l'activité brute.
        """
        self._repository = repository

    def execute(self, day: date | None = None) -> DailySummary:
        """Calcule le bilan du jour demandé.

        Args:
            day: Jour à agréger. `None` = aujourd'hui.

        Returns:
            Le bilan agrégé, à 0 si rien n'a encore été suivi ce jour.
        """
        target_day = day or datetime.now().date()
        rows = self._repository.get_day_rows(target_day)
        alert_count = self._repository.get_alert_count(target_day)
        return DailySummary(
            day=target_day,
            productive_seconds=_sum_seconds(rows, ActivityCategory.PRODUCTIVE),
            distracting_seconds=_sum_seconds(rows, ActivityCategory.DISTRACTING),
            alert_count=alert_count,
            hourly_buckets=_hourly_buckets(rows),
            top_productive_apps=top_apps(rows, ActivityCategory.PRODUCTIVE),
            top_distracting_apps=top_apps(rows, ActivityCategory.DISTRACTING),
            events=tuple(self._repository.get_day_events(target_day)),
        )


def _sum_seconds(rows: list[ActivityRow], category: ActivityCategory) -> int:
    return sum(row.seconds for row in rows if row.category is category)


def _hourly_buckets(rows: list[ActivityRow]) -> tuple[HourBucket, ...]:
    productive_by_hour: dict[int, int] = defaultdict(int)
    distracting_by_hour: dict[int, int] = defaultdict(int)
    for row in rows:
        if row.category is ActivityCategory.PRODUCTIVE:
            productive_by_hour[row.hour] += row.seconds
        elif row.category is ActivityCategory.DISTRACTING:
            distracting_by_hour[row.hour] += row.seconds
    return tuple(
        HourBucket(
            hour=hour,
            productive_seconds=productive_by_hour.get(hour, 0),
            distracting_seconds=distracting_by_hour.get(hour, 0),
        )
        for hour in range(24)
    )
