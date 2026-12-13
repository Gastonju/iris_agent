"""Tests de `modules/focus_guard/widgets.py` (construction PyQt6, sans rendu visuel)."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from modules.focus_guard.widgets import DistractionNotification, PomodoroPhaseNotification


def test_notification_emits_minimize_requested_and_acknowledged_on_button_click(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = DistractionNotification("Ça fait 10 min sur Instagram. On y retourne ?")
    minimize_requested: list[bool] = []
    acknowledged: list[bool] = []
    popup.minimize_requested.connect(lambda: minimize_requested.append(True))
    popup.acknowledged.connect(lambda: acknowledged.append(True))

    popup._on_acknowledge()

    assert minimize_requested == [True]
    assert acknowledged == [True]
    assert popup.isVisible() is False


def test_notification_auto_dismiss_timer_is_armed(qt_app: QApplication) -> None:
    del qt_app
    popup = DistractionNotification("Dernier rappel : 20 min sur Instagram.")
    assert popup._dismiss_timer.isActive() is True


def test_notification_emits_close_requested_and_acknowledged_on_close_click(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = DistractionNotification("Ça fait 10 min sur Instagram. On y retourne ?")
    close_requested: list[bool] = []
    acknowledged: list[bool] = []
    popup.close_requested.connect(lambda: close_requested.append(True))
    popup.acknowledged.connect(lambda: acknowledged.append(True))

    popup._on_close()

    assert close_requested == [True]
    assert acknowledged == [True]
    assert popup.isVisible() is False


def test_notification_never_accepts_focus(qt_app: QApplication) -> None:
    """Sinon `window_actions.close_active_distraction()` fermerait la popup, pas la distraction."""
    del qt_app
    popup = DistractionNotification("Ça fait 10 min sur Instagram. On y retourne ?")
    assert bool(popup.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus) is True


def test_pomodoro_phase_notification_emits_acknowledged_on_button_click(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = PomodoroPhaseNotification("Pause courte ! 5 min pour souffler avant de reprendre.")
    acknowledged: list[bool] = []
    popup.acknowledged.connect(lambda: acknowledged.append(True))

    popup._on_acknowledge()

    assert acknowledged == [True]
    assert popup.isVisible() is False


def test_pomodoro_phase_notification_auto_dismiss_timer_is_armed(qt_app: QApplication) -> None:
    del qt_app
    popup = PomodoroPhaseNotification("Pause terminée — 25 min de travail, c'est reparti !")
    assert popup._dismiss_timer.isActive() is True


def test_pomodoro_phase_notification_never_accepts_focus(qt_app: QApplication) -> None:
    del qt_app
    popup = PomodoroPhaseNotification("Pause longue ! 15 min de vraie coupure — bien mérité.")
    assert bool(popup.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus) is True
