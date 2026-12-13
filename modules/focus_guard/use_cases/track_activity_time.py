"""Cas d'usage : enregistrer le temps d'activité observé à chaque poll."""

from __future__ import annotations

from datetime import datetime

from modules.focus_guard.detector import ActivityCategory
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
