"""Affichage des popups de Focus Guard : une seule capsule à la fois.

Toutes partagent le même emplacement : deux capsules en même temps se
recouvriraient et se contrediraient ("fais une pause" sur "remets-toi au
travail"). Partagé par `main.py` et `scripts/dev_focus_guard.py`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QObject

from modules.focus_guard.capsule import Capsule
from modules.focus_guard.detector import (
    ActivityCategory,
    DistractionAlert,
    activity_label,
    build_break_reminder_message,
    build_end_of_day_summary_message,
    categorize,
    site_scope_label,
)
from modules.focus_guard.entities.activity_summary import DailySummary
from modules.focus_guard.focus_guard import FocusGuard
from modules.focus_guard.mode import FocusMode
from modules.focus_guard.pomodoro import (
    PomodoroPhase,
    build_cycles_finished_message,
    build_phase_change_message,
)
from modules.focus_guard.widgets import (
    CyclesFinishedNotification,
    DistractionNotification,
    InfoNotification,
    PutAwayNotification,
)
from modules.focus_guard.window_actions import close_active_distraction, minimize_active_window
from modules.focus_guard.window_watcher import get_active_window

logger = logging.getLogger(__name__)

_BREAK_PHASES = (PomodoroPhase.SHORT_BREAK, PomodoroPhase.LONG_BREAK)


class PopupPresenter(QObject):
    """Relie les signaux de `FocusGuard` aux capsules, dans l'ordre de priorité.

    - Alerte et changement de phase Pomodoro : tout de suite, à la place de la
      capsule affichée.
    - Rappel de pause et page rangée deux fois : abandonnés si une capsule est
      affichée (ils reviendront).
    - Bilan de fin de journée : attend que la place se libère.
    """

    def __init__(self, guard: FocusGuard) -> None:
        """Branche les popups sur `guard`, qui devient leur parent Qt (durée de vie commune).

        Args:
            guard: Orchestrateur dont les signaux déclenchent les popups.
        """
        super().__init__(guard)
        self._guard = guard
        self._current: Capsule | None = None
        self._pomodoro_capsule: Capsule | None = None
        # Références gardées jusqu'à la fin de l'animation de fermeture : sans
        # elles, PySide6 détruirait les capsules avant qu'on ne les voie.
        self._alive: list[Capsule] = []
        self._pending_summary: DailySummary | None = None
        self._last_phase = guard.pomodoro_phase
        guard.alert_triggered.connect(self._on_alert)
        guard.put_away_again.connect(self._on_put_away_again)
        guard.pomodoro_phase_changed.connect(self._on_phase_changed)
        guard.end_of_day_summary_triggered.connect(self._on_summary)
        guard.break_reminder_triggered.connect(self._on_break_reminder)

    @property
    def current(self) -> Capsule | None:
        """Capsule affichée, ou `None`."""
        return self._current

    def _show(self, capsule: Capsule) -> None:
        """Affiche `capsule` à la place de la capsule en cours."""
        previous, self._current = self._current, capsule
        if previous is not None:
            previous.dismiss()
        self._alive.append(capsule)
        capsule.acknowledged.connect(partial(self._release, capsule))
        capsule.show()

    def _release(self, capsule: Capsule) -> None:
        """Oublie une capsule fermée, et affiche le bilan s'il attendait la place."""
        self._alive.remove(capsule)
        if capsule is self._pomodoro_capsule:
            self._pomodoro_capsule = None
        if capsule is self._current:
            self._current = None
            self._show_pending_summary()

    def _show_info(self, title: str, phrase: str) -> Capsule:
        capsule = InfoNotification(title, phrase, auto_dismiss_ms=self._guard.popup_auto_close_ms)
        self._show(capsule)
        return capsule

    def _on_alert(self, alert: DistractionAlert) -> None:
        capsule = DistractionNotification(alert, auto_dismiss_ms=self._guard.popup_auto_close_ms)
        capsule.close_requested.connect(
            partial(_if_still_on_distraction, alert, close_active_distraction)
        )
        capsule.minimize_requested.connect(
            partial(_if_still_on_distraction, alert, minimize_active_window)
        )
        capsule.snooze_requested.connect(self._guard.snooze_alerts_for)
        capsule.work_requested.connect(partial(self._guard.mark_as_work, alert.work_key))
        self._show(capsule)

    def _on_put_away_again(self, alert: DistractionAlert) -> None:
        if self._current is not None:
            return
        capsule = PutAwayNotification(alert, auto_dismiss_ms=self._guard.popup_auto_close_ms)
        capsule.work_requested.connect(partial(self._guard.mark_as_work, alert.work_key))
        self._show(capsule)

    def _on_phase_changed(self, phase: PomodoroPhase) -> None:
        previous, self._last_phase = self._last_phase, phase
        if phase is PomodoroPhase.FINISHED:
            self._ask_for_new_cycle()
            return
        back_to_work = phase is PomodoroPhase.WORK and previous in _BREAK_PHASES
        if phase not in _BREAK_PHASES and not back_to_work:
            # Démarré ou arrêté par l'utilisateur : il le sait déjà, seule une
            # capsule Pomodoro devenue fausse doit disparaître.
            if self._pomodoro_capsule is not None:
                self._pomodoro_capsule.dismiss()
            return
        sessions_per_cycle, _ = self._guard.pomodoro_cycles_setting
        self._pomodoro_capsule = self._show_info(
            *build_phase_change_message(
                phase,
                self._guard.pomodoro_phase_duration_s,
                self._guard.pomodoro_session,
                sessions_per_cycle,
            )
        )

    def _ask_for_new_cycle(self) -> None:
        cycles = self._guard.pomodoro_cycle
        capsule = CyclesFinishedNotification(
            *build_cycles_finished_message(cycles), cycles * self._guard.pomodoro_session
        )
        capsule.new_cycle_requested.connect(self._guard.start_new_pomodoro_cycle)
        capsule.stop_requested.connect(partial(self._guard.set_mode, FocusMode.MONITORING))
        self._pomodoro_capsule = capsule
        self._show(capsule)

    def _on_break_reminder(self, streak_seconds: int) -> None:
        if self._current is None:
            self._show_info(*build_break_reminder_message(streak_seconds))

    def _on_summary(self, summary: DailySummary) -> None:
        self._pending_summary = summary
        self._show_pending_summary()

    def _show_pending_summary(self) -> None:
        if self._current is not None or self._pending_summary is None:
            return
        summary, self._pending_summary = self._pending_summary, None
        self._show_info(*build_end_of_day_summary_message(summary))


def _if_still_on_distraction(alert: DistractionAlert, action: Callable[[], bool]) -> None:
    """Exécute `action` (fermer/minimiser) seulement si la distraction est encore au premier plan.

    Les actions visent la fenêtre active au moment du clic : revenu à son
    éditeur avant de cliquer, l'utilisateur se le faisait minimiser ou fermer.
    """
    window = get_active_window()
    if window is not None and (
        activity_label(window) == alert.app_label
        or (alert.site_scope is not None and site_scope_label(window) == alert.site_scope)
        or categorize(window) is ActivityCategory.DISTRACTING
    ):
        action()
        return
    logger.info("Distraction déjà quittée : aucune action sur la fenêtre active.")
