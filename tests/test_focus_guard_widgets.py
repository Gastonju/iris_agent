"""Tests de `modules/focus_guard/widgets.py` (construction PySide6, sans rendu visuel)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QPushButton

from modules.focus_guard.widgets import (
    BreakReminderNotification,
    DistractionNotification,
    EndOfDaySummaryNotification,
    PomodoroPhaseNotification,
)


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


def _snooze_buttons(popup: DistractionNotification) -> list[QPushButton]:
    return [b for b in popup.findChildren(QPushButton) if b.text().startswith("Ignorer")]


def test_notification_default_construction_shows_a_single_snooze_button(
    qt_app: QApplication,
) -> None:
    """Compat ascendante : sans `activity_label`/`site_scope`, un seul bouton générique."""
    del qt_app
    popup = DistractionNotification("Ça fait 10 min sur Instagram. On y retourne ?")
    assert len(_snooze_buttons(popup)) == 1


def test_notification_shows_a_single_snooze_button_without_a_distinct_site_scope(
    qt_app: QApplication,
) -> None:
    """Instagram : le libellé niveau 1 est déjà stable, pas besoin d'un 2e bouton "site"."""
    del qt_app
    popup = DistractionNotification(
        "Ça fait 10 min sur Instagram. On y retourne ?", activity_label="Instagram"
    )
    assert len(_snooze_buttons(popup)) == 1


def test_notification_shows_two_snooze_buttons_for_a_distinct_site_scope(
    qt_app: QApplication,
) -> None:
    """YouTube : le libellé (titre vidéo) diffère du scope "site" -> ignorer vidéo OU site."""
    del qt_app
    popup = DistractionNotification(
        "Ça fait 10 min sur Funny cats - YouTube. On y retourne ?",
        activity_label="Funny cats - YouTube",
        site_scope="YouTube",
    )
    buttons = _snooze_buttons(popup)
    assert len(buttons) == 2
    assert any("YouTube" in button.text() for button in buttons)


def test_notification_emits_snooze_requested_with_the_exact_label_scope(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = DistractionNotification(
        "Ça fait 10 min sur Funny cats - YouTube. On y retourne ?",
        activity_label="Funny cats - YouTube",
        site_scope="YouTube",
    )
    snoozed: list[str] = []
    acknowledged: list[bool] = []
    popup.snooze_requested.connect(snoozed.append)
    popup.acknowledged.connect(lambda: acknowledged.append(True))
    generic_button = next(b for b in _snooze_buttons(popup) if "YouTube" not in b.text())

    generic_button.click()

    assert snoozed == ["Funny cats - YouTube"]
    assert acknowledged == [True]
    assert popup.isVisible() is False


def test_notification_emits_snooze_requested_with_the_site_scope(qt_app: QApplication) -> None:
    del qt_app
    popup = DistractionNotification(
        "Ça fait 10 min sur Funny cats - YouTube. On y retourne ?",
        activity_label="Funny cats - YouTube",
        site_scope="YouTube",
    )
    snoozed: list[str] = []
    popup.snooze_requested.connect(snoozed.append)
    site_button = next(b for b in _snooze_buttons(popup) if "YouTube" in b.text())

    site_button.click()

    assert snoozed == ["YouTube"]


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


def test_end_of_day_summary_notification_emits_acknowledged_on_button_click(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = EndOfDaySummaryNotification("Journée terminée : 1 h 30 de concentration.")
    acknowledged: list[bool] = []
    popup.acknowledged.connect(lambda: acknowledged.append(True))

    popup._on_acknowledge()

    assert acknowledged == [True]
    assert popup.isVisible() is False


def test_end_of_day_summary_notification_auto_dismiss_timer_is_armed(qt_app: QApplication) -> None:
    del qt_app
    popup = EndOfDaySummaryNotification("Journée terminée : 1 h 30 de concentration.")
    assert popup._dismiss_timer.isActive() is True


def test_end_of_day_summary_notification_never_accepts_focus(qt_app: QApplication) -> None:
    del qt_app
    popup = EndOfDaySummaryNotification("Journée terminée : 1 h 30 de concentration.")
    assert bool(popup.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus) is True


def test_break_reminder_notification_emits_acknowledged_on_button_click(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = BreakReminderNotification("Ça fait 1 h sans pause.")
    acknowledged: list[bool] = []
    popup.acknowledged.connect(lambda: acknowledged.append(True))

    popup._on_acknowledge()

    assert acknowledged == [True]
    assert popup.isVisible() is False


def test_break_reminder_notification_auto_dismiss_timer_is_armed(qt_app: QApplication) -> None:
    del qt_app
    popup = BreakReminderNotification("Ça fait 1 h sans pause.")
    assert popup._dismiss_timer.isActive() is True


def test_break_reminder_notification_never_accepts_focus(qt_app: QApplication) -> None:
    del qt_app
    popup = BreakReminderNotification("Ça fait 1 h sans pause.")
    assert bool(popup.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus) is True
