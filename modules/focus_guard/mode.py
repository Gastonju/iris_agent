"""Mode de fonctionnement de Focus Guard.

Fichier séparé de `focus_guard.py` (l'orchestrateur) pour que la future UI
(widgets de sélection de mode) puisse importer juste cette énumération sans
tirer tout l'orchestrateur — évite un cycle d'import, même raison que
`PomodoroPhase` dans `pomodoro.py`.
"""

from __future__ import annotations

from enum import StrEnum


class FocusMode(StrEnum):
    """Mode actif de Focus Guard — mutuellement exclusifs, un seul à la fois."""

    MONITORING = "monitoring"
    POMODORO = "pomodoro"
    DEEP_WORK = "deep_work"
