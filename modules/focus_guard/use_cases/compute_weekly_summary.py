"""Cas d'usage : agréger une fenêtre glissante de 7 jours en `WeeklySummary`."""

from __future__ import annotations

from datetime import date

from modules.focus_guard.entities.activity_summary import WeeklySummary
from modules.focus_guard.use_cases._activity_aggregation import range_summary_parts
from modules.focus_guard.use_cases.activity_repository import ActivityRepository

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
        daily_totals, alert_count, top_productive, top_distracting = range_summary_parts(
            self._repository, end_day, _WINDOW_DAYS
        )
        return WeeklySummary(
            end_day=end_day or daily_totals[-1].day,
            daily_totals=daily_totals,
            alert_count=alert_count,
            top_productive_apps=top_productive,
            top_distracting_apps=top_distracting,
        )
