"""Minuteur Pomodoro : logique pure pilotée par horodatage.

Pas de `QTimer` ni de thread dédié ici (décision du projet : un seul
`QTimer` sur le thread Qt principal pilote le poll de `FocusGuard`, qui
appelle `advance_if_elapsed()` à chaque tick — voir `focus_guard.py`). Un
minuteur piloté par horodatage plutôt que par décompte reste exact même si
des polls sont retardés (ex. machine en veille), contrairement à un simple
compteur décrémenté à chaque tick.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from modules.focus_guard import constants
from modules.focus_guard.detector import format_duration


class PomodoroPhase(str, Enum):
    """Phase courante d'un cycle Pomodoro."""

    IDLE = "idle"
    WORK = "work"
    SHORT_BREAK = "short_break"
    LONG_BREAK = "long_break"


_PHASE_DURATIONS_S: dict[PomodoroPhase, int] = {
    PomodoroPhase.WORK: constants.POMODORO_WORK_MIN * 60,
    PomodoroPhase.SHORT_BREAK: constants.POMODORO_SHORT_BREAK_MIN * 60,
    PomodoroPhase.LONG_BREAK: constants.POMODORO_LONG_BREAK_MIN * 60,
}


@dataclass
class PomodoroTimer:
    """Minuteur Pomodoro à état (travail / pause courte / pause longue)."""

    phase: PomodoroPhase = PomodoroPhase.IDLE
    cycle: int = 0
    phase_started_at: datetime | None = None
    phase_duration_s: int = 0

    def start(self, now: datetime) -> None:
        """Démarre (ou redémarre) un cycle Pomodoro en phase de travail."""
        self.cycle = 0
        self._enter_phase(PomodoroPhase.WORK, now)

    def stop(self) -> None:
        """Arrête le Pomodoro — retour à `IDLE`, cumul de cycles perdu."""
        self.phase = PomodoroPhase.IDLE
        self.cycle = 0
        self.phase_started_at = None
        self.phase_duration_s = 0

    def remaining_s(self, now: datetime) -> int:
        """Secondes restantes dans la phase courante (0 si `IDLE`)."""
        if self.phase_started_at is None:
            return 0
        elapsed = (now - self.phase_started_at).total_seconds()
        return max(0, int(self.phase_duration_s - elapsed))

    def advance_if_elapsed(self, now: datetime) -> bool:
        """Passe à la phase suivante si la phase courante est épuisée.

        Work -> pause courte, sauf toutes les
        `POMODORO_CYCLES_BEFORE_LONG_BREAK` phases de travail -> pause
        longue. Toute pause -> retour au travail.

        Args:
            now: Horodatage courant.

        Returns:
            `True` si une transition de phase a eu lieu.
        """
        if self.phase is PomodoroPhase.IDLE:
            return False
        if self.remaining_s(now) > 0:
            return False
        if self.phase is PomodoroPhase.WORK:
            self.cycle += 1
            next_phase = (
                PomodoroPhase.LONG_BREAK
                if self.cycle % constants.POMODORO_CYCLES_BEFORE_LONG_BREAK == 0
                else PomodoroPhase.SHORT_BREAK
            )
            self._enter_phase(next_phase, now)
        else:
            self._enter_phase(PomodoroPhase.WORK, now)
        return True

    def _enter_phase(self, phase: PomodoroPhase, now: datetime) -> None:
        self.phase = phase
        self.phase_started_at = now
        self.phase_duration_s = _PHASE_DURATIONS_S[phase]


_PHASE_CHANGE_MESSAGE_TEMPLATES: dict[PomodoroPhase, str] = {
    PomodoroPhase.SHORT_BREAK: "Pause courte ! {duration} pour souffler avant de reprendre.",
    PomodoroPhase.LONG_BREAK: "Pause longue ! {duration} de vraie coupure — bien mérité.",
    PomodoroPhase.WORK: "Pause terminée — {duration} de travail, c'est reparti !",
}


def build_phase_change_message(phase: PomodoroPhase, duration_s: int) -> str:
    """Construit le texte annoncé à chaque changement de phase Pomodoro.

    Distingue pause courte, pause longue et fin de pause (retour au
    travail) — 3 messages différents, pas un seul "pause"/"fin de pause"
    générique (demande explicite : Gaston veut voir la différence entre les
    deux types de pause).

    Args:
        phase: Nouvelle phase (celle qui vient de démarrer).
        duration_s: Durée de cette nouvelle phase, en secondes
            (`PomodoroTimer.phase_duration_s` — respecte déjà `--fast`).

    Returns:
        Le message à afficher. Générique si `phase` est `IDLE` (ne devrait
        jamais arriver en pratique : `advance_if_elapsed()` ne transitionne
        jamais vers `IDLE`), pour ne jamais lever d'exception sur ce
        chemin d'affichage.
    """
    template = _PHASE_CHANGE_MESSAGE_TEMPLATES.get(phase, "Changement de phase Pomodoro.")
    return template.format(duration=format_duration(duration_s))
