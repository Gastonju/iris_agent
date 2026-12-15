"""Entités du bilan d'activité Focus Guard (temps par app/heure, jour/semaine)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from modules.focus_guard.entities.event_log import EventLogEntry


def _concentration_pct(productive_seconds: int, tracked_seconds: int) -> int:
    """Pourcentage de temps suivi passé en activité productive.

    0 si rien n'a été suivi — jamais 100% par défaut.
    """
    if tracked_seconds == 0:
        return 0
    return round(100 * productive_seconds / tracked_seconds)


@dataclass(frozen=True)
class AppTime:
    """Temps cumulé passé sur une application, sur la période du bilan."""

    label: str
    seconds: int


@dataclass(frozen=True)
class HourBucket:
    """Répartition productif/distrayant pour une heure donnée (0-23) d'un jour."""

    hour: int
    productive_seconds: int
    distracting_seconds: int


@dataclass(frozen=True)
class DailySummary:
    """Bilan d'activité d'un jour.

    Chaque jour a ses propres lignes en base (`ActivityRepository`) : le
    reset quotidien est naturel, aucun code de reset explicite n'est requis.
    Ne couvre que les fenêtres déjà tranchées par mots-clés (niveau 1) —
    jamais `ActivityCategory.UNKNOWN`, qui nécessiterait un appel IA à
    chaque poll pour être comptée (coût disproportionné pour un bilan).
    """

    day: date
    productive_seconds: int
    distracting_seconds: int
    alert_count: int
    hourly_buckets: tuple[HourBucket, ...]
    top_productive_apps: tuple[AppTime, ...]
    top_distracting_apps: tuple[AppTime, ...]
    events: tuple[EventLogEntry, ...] = field(default_factory=tuple)

    @property
    def tracked_seconds(self) -> int:
        """Temps total suivi (productif + distrayant)."""
        return self.productive_seconds + self.distracting_seconds

    @property
    def concentration_pct(self) -> int:
        """Pourcentage de temps suivi passé en activité productive."""
        return _concentration_pct(self.productive_seconds, self.tracked_seconds)


@dataclass(frozen=True)
class DailyTotal:
    """Agrégat compact d'un jour, pour les graphiques du bilan hebdomadaire."""

    day: date
    productive_seconds: int
    distracting_seconds: int


@dataclass(frozen=True)
class WeeklySummary:
    """Bilan sur une fenêtre glissante de 7 jours se terminant à `end_day`.

    Pas une semaine calendaire lundi-dimanche (choix KISS) : reste cohérent
    quel que soit le jour de consultation.
    """

    end_day: date
    daily_totals: tuple[DailyTotal, ...]
    alert_count: int
    top_productive_apps: tuple[AppTime, ...]
    top_distracting_apps: tuple[AppTime, ...]

    @property
    def productive_seconds(self) -> int:
        """Temps productif cumulé sur la fenêtre de 7 jours."""
        return sum(day.productive_seconds for day in self.daily_totals)

    @property
    def distracting_seconds(self) -> int:
        """Temps distrayant cumulé sur la fenêtre de 7 jours."""
        return sum(day.distracting_seconds for day in self.daily_totals)

    @property
    def tracked_seconds(self) -> int:
        """Temps total suivi (productif + distrayant) sur la fenêtre."""
        return self.productive_seconds + self.distracting_seconds

    @property
    def concentration_pct(self) -> int:
        """Pourcentage de temps suivi passé en activité productive."""
        return _concentration_pct(self.productive_seconds, self.tracked_seconds)


@dataclass(frozen=True)
class MonthlySummary:
    """Bilan sur une fenêtre glissante de 30 jours se terminant à `end_day`.

    Même choix que `WeeklySummary` (fenêtre glissante, pas calendaire) pour
    rester cohérent quel que soit le jour de consultation — type distinct
    plutôt qu'un paramètre de fenêtre sur `WeeklySummary` : un "bilan
    hebdomadaire" de 30 jours serait un nom trompeur pour quiconque relit ce
    code (KISS : un peu de répétition plutôt qu'une abstraction confuse).
    """

    end_day: date
    daily_totals: tuple[DailyTotal, ...]
    alert_count: int
    top_productive_apps: tuple[AppTime, ...]
    top_distracting_apps: tuple[AppTime, ...]

    @property
    def productive_seconds(self) -> int:
        """Temps productif cumulé sur la fenêtre de 30 jours."""
        return sum(day.productive_seconds for day in self.daily_totals)

    @property
    def distracting_seconds(self) -> int:
        """Temps distrayant cumulé sur la fenêtre de 30 jours."""
        return sum(day.distracting_seconds for day in self.daily_totals)

    @property
    def tracked_seconds(self) -> int:
        """Temps total suivi (productif + distrayant) sur la fenêtre."""
        return self.productive_seconds + self.distracting_seconds

    @property
    def concentration_pct(self) -> int:
        """Pourcentage de temps suivi passé en activité productive."""
        return _concentration_pct(self.productive_seconds, self.tracked_seconds)
