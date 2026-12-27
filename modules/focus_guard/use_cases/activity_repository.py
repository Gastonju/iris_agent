"""Port (interface) d'accès au stockage brut de l'activité Focus Guard.

`TrackActivityTime`/`ComputeDailySummary`/`ComputeWeeklySummary` dépendent de
ce `Protocol`, jamais d'un moteur de stockage concret (Dependency Inversion).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from modules.focus_guard.detector import ActivityCategory
from modules.focus_guard.entities.event_log import EventKind, EventLogEntry


@dataclass(frozen=True)
class ActivityRow:
    """Ligne brute : temps cumulé pour une app, une heure et une catégorie d'un jour."""

    hour: int
    category: ActivityCategory
    label: str
    seconds: int


class ActivityRepository(Protocol):
    """Port de stockage brut de l'activité (temps par app/heure/jour)."""

    def add_activity_seconds(
        self, day: date, hour: int, category: ActivityCategory, label: str, seconds: int
    ) -> None:
        """Ajoute du temps observé pour une app, une heure et un jour donnés."""
        ...

    def add_alert(self, day: date) -> None:
        """Incrémente le compteur d'alertes du jour."""
        ...

    def get_day_rows(self, day: date) -> list[ActivityRow]:
        """Lit toutes les lignes brutes d'un jour."""
        ...

    def get_alert_count(self, day: date) -> int:
        """Lit le nombre d'alertes d'un jour."""
        ...

    def get_range_rows(self, start_day: date, end_day: date) -> dict[date, list[ActivityRow]]:
        """Lit les lignes brutes de chaque jour d'une plage (bornes incluses)."""
        ...

    def get_alert_counts_range(self, start_day: date, end_day: date) -> dict[date, int]:
        """Lit le nombre d'alertes de chaque jour d'une plage (bornes incluses)."""
        ...

    def add_event(self, moment: datetime, kind: EventKind, label: str) -> None:
        """Journalise un événement ponctuel (alerte envoyée, verdict IA rendu)."""
        ...

    def get_day_events(self, day: date) -> list[EventLogEntry]:
        """Lit le journal d'un jour, du plus récent au plus ancien."""
        ...

    def count_ai_verdicts(self, day: date) -> int:
        """Compte les verdicts rendus par l'IA un jour donné."""
        ...

    def clear_history(self) -> None:
        """Efface l'activité, les alertes, le journal et les verdicts IA de tous les jours.

        Raises:
            sqlite3.Error: Effacement impossible, par exemple base occupée.
        """
        ...
