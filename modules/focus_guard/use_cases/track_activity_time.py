"""Cas d'usage : enregistrer le temps d'activité observé à chaque poll."""

from __future__ import annotations

from datetime import date, datetime

from modules.focus_guard.detector import ActivityCategory
from modules.focus_guard.entities.event_log import EventKind
from modules.focus_guard.use_cases.activity_repository import ActivityRepository

_TRACKED_CATEGORIES = (ActivityCategory.PRODUCTIVE, ActivityCategory.DISTRACTING)


class TrackActivityTime:
    """Alimente le bilan d'activité à chaque poll.

    Ne suit jamais `ActivityCategory.UNKNOWN` : la confirmer nécessiterait un
    appel IA à chaque poll, coût/latence disproportionnés pour un bilan.
    """

    def __init__(self, repository: ActivityRepository) -> None:
        """Initialise le cas d'usage.

        Args:
            repository: Port de stockage de l'activité brute.
        """
        self._repository = repository

    def record(self, category: ActivityCategory, label: str, seconds: int, now: datetime) -> None:
        """Enregistre `seconds` de temps observé dans cette catégorie.

        Args:
            category: Catégorie niveau 1 observée.
            label: Libellé de l'application (`detector.activity_label`).
            seconds: Secondes écoulées depuis le dernier poll.
            now: Horodatage de l'observation (détermine le jour et l'heure).
        """
        if category not in _TRACKED_CATEGORIES or seconds <= 0:
            return
        self._repository.add_activity_seconds(now.date(), now.hour, category, label, seconds)

    def record_alert(self, now: datetime) -> None:
        """Enregistre qu'une alerte de distraction vient d'être envoyée."""
        self._repository.add_alert(now.date())

    def record_event(self, kind: EventKind, label: str, now: datetime) -> None:
        """Journalise un événement ponctuel pour le journal du jour (écran "Bilan").

        Args:
            kind: Nature de l'événement (alerte envoyée, verdict IA rendu).
            label: Libellé de l'application concernée (`detector.activity_label`).
            now: Horodatage de l'événement.
        """
        self._repository.add_event(now, kind, label)

    def count_ai_verdicts(self, day: date) -> int:
        """Compte les verdicts rendus par l'IA un jour donné, Iris relancée ou non."""
        return self._repository.count_ai_verdicts(day)

    def clear_history(self) -> None:
        """Efface tout ce qui a été enregistré, tous jours confondus.

        Raises:
            sqlite3.Error: Effacement impossible, par exemple base occupée.
        """
        self._repository.clear_history()
