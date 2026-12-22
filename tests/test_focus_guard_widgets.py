"""Tests de `modules/focus_guard/widgets.py` (construction PySide6, sans rendu visuel)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from modules.focus_guard.detector import DistractionAlert
from modules.focus_guard.widgets import (
    BreakReminderNotification,
    DistractionNotification,
    EndOfDaySummaryNotification,
    PomodoroPhaseNotification,
)


def _alert(
    app_label: str = "Instagram", site_scope: str | None = None, total_s: int = 600, level: int = 0
) -> DistractionAlert:
    return DistractionAlert(
        app_label=app_label, site_scope=site_scope, total_s=total_s, level=level
    )


def test_notification_emits_minimize_requested_and_acknowledged_on_button_click(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = DistractionNotification(_alert())
    minimize_requested: list[bool] = []
    acknowledged: list[bool] = []
    popup.minimize_requested.connect(lambda: minimize_requested.append(True))
    popup.acknowledged.connect(lambda: acknowledged.append(True))

    popup._on_acknowledge()
    popup._finish_close()  # simule la fin de l'animation de sortie ("clignement")

    assert minimize_requested == [True]
    assert acknowledged == [True]
    assert popup.isVisible() is False


def test_notification_on_acknowledge_defers_acknowledged_until_the_exit_animation_finishes(
    qt_app: QApplication,
) -> None:
    """La capsule reste visible et référencée tant que l'animation de sortie n'est pas finie.

    Sinon `main.py` retirerait la référence de `popups` avant la fin du
    clignement, laissant la capsule ramassée par le GC en plein milieu.
    """
    del qt_app
    popup = DistractionNotification(_alert())
    popup._enter_opened_state()
    acknowledged: list[bool] = []
    popup.acknowledged.connect(lambda: acknowledged.append(True))

    popup._on_acknowledge()

    assert acknowledged == []  # pas encore : l'animation de sortie tourne toujours

    popup._finish_close()

    assert acknowledged == [True]


def test_notification_starts_hidden_as_a_small_preview(qt_app: QApplication) -> None:
    """Avant l'ouverture, seule la pastille d'aperçu (icône + texte) est visible.

    `isHidden()`, pas `isVisible()` : la fenêtre n'est jamais `.show()`-ée
    dans ces tests (pas de fenêtre réelle), donc `isVisible()` serait
    toujours `False` quel que soit l'état réel du widget (même lesson que
    pour le message d'erreur Pomodoro, voir `tests/test_home_window.py`).
    """
    del qt_app
    popup = DistractionNotification(_alert())

    assert popup._content.isHidden() is True
    assert popup._iris.isHidden() is True
    assert popup._preview_iris.isHidden() is False
    assert popup._preview_label.isHidden() is False
    assert popup.height() < popup._full_rect.height()


def test_notification_entrance_rects_share_the_same_top_and_horizontal_center(
    qt_app: QApplication,
) -> None:
    """La capsule s'ouvre vers le bas, sans recalcul de centrage à chaque image."""
    del qt_app
    popup = DistractionNotification(_alert())

    rects = popup._compute_entrance_rects()

    assert rects is not None
    start, rest, full = rects
    assert rest.top() == full.top()
    # Écart d'1 px toléré : `QRect.center()` arrondit différemment pour une
    # largeur paire/impaire, pas un vrai défaut de centrage.
    assert abs(start.center().x() - rest.center().x()) <= 1
    assert abs(rest.center().x() - full.center().x()) <= 1
    assert full.width() > rest.width()


def test_notification_open_reveals_content_and_starts_the_countdown(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = DistractionNotification(_alert())

    popup._start_open()

    assert popup._content.isHidden() is False
    assert popup._iris.isHidden() is False
    assert popup._preview_iris.isHidden() is True
    assert popup._preview_label.isHidden() is True

    popup._enter_opened_state()

    assert popup._countdown_timer.isActive() is True


def test_notification_dismiss_during_entrance_prevents_the_open_from_running_late(
    qt_app: QApplication,
) -> None:
    """Un `QTimer.singleShot` d'entrée en retard ne doit pas rouvrir une capsule déjà fermée."""
    del qt_app
    popup = DistractionNotification(_alert())

    popup.dismiss()
    popup._start_open()  # simule le singleShot programmé avant le `dismiss()`

    assert popup._content.isHidden() is True


def test_notification_tick_updates_the_remaining_time_and_the_iris(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = DistractionNotification(_alert(), auto_dismiss_ms=1000)

    popup._on_tick()

    assert popup._remaining_dismiss_ms == 900
    assert popup._iris._lit_count < 48


def test_notification_tick_dismisses_once_the_countdown_reaches_zero(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = DistractionNotification(_alert(), auto_dismiss_ms=100)
    acknowledged: list[bool] = []
    popup.acknowledged.connect(lambda: acknowledged.append(True))

    popup._on_tick()
    popup._finish_close()  # simule la fin de l'animation de sortie ("clignement")

    assert acknowledged == [True]
    assert popup.isVisible() is False


def test_notification_pupil_text_only_updates_once_the_displayed_second_changes(
    qt_app: QApplication,
) -> None:
    """Le chiffre affiché change à la seconde, même si l'anneau derrière bouge plus souvent."""
    del qt_app
    popup = DistractionNotification(_alert(), auto_dismiss_ms=2000)
    assert popup._displayed_remaining_s == 2

    popup._on_tick()  # 1900 ms restantes : toujours "2 s" affiché

    assert popup._displayed_remaining_s == 2

    for _ in range(9):  # jusqu'à 1000 ms restantes : passe à "1 s"
        popup._on_tick()

    assert popup._displayed_remaining_s == 1


def test_notification_auto_dismiss_releases_the_reference(qt_app: QApplication) -> None:
    """Fuite corrigée : la fermeture auto doit aussi émettre `acknowledged` (voir `main.py`)."""
    del qt_app
    popup = DistractionNotification(_alert())
    acknowledged: list[bool] = []
    popup.acknowledged.connect(lambda: acknowledged.append(True))

    popup.dismiss()
    popup._finish_close()  # simule la fin de l'animation de sortie ("clignement")

    assert acknowledged == [True]
    assert popup.isVisible() is False


def test_notification_emits_close_requested_and_acknowledged_on_close_click(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = DistractionNotification(_alert())
    close_requested: list[bool] = []
    acknowledged: list[bool] = []
    popup.close_requested.connect(lambda: close_requested.append(True))
    popup.acknowledged.connect(lambda: acknowledged.append(True))

    popup._on_close()
    popup._finish_close()  # simule la fin de l'animation de sortie ("clignement")

    assert close_requested == [True]
    assert acknowledged == [True]
    assert popup.isVisible() is False


def test_notification_never_accepts_focus(qt_app: QApplication) -> None:
    """Sinon `window_actions.close_active_distraction()` fermerait la popup, pas la distraction."""
    del qt_app
    popup = DistractionNotification(_alert())
    assert bool(popup.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus) is True


def test_notification_shows_the_site_scope_in_the_title(qt_app: QApplication) -> None:
    """`{x}` doit être `site_scope` quand il existe, pas le libellé exact (titre vidéo)."""
    del qt_app
    popup = DistractionNotification(_alert(app_label="Funny cats - YouTube", site_scope="YouTube"))
    labels = [child for child in popup.findChildren(QLabel)]
    title_label = next(label for label in labels if "YouTube" in label.text())
    assert "Funny cats" not in title_label.text()


def _snooze_buttons(popup: DistractionNotification) -> list[QPushButton]:
    return [b for b in popup.findChildren(QPushButton) if b.text().startswith("Ignorer")]


def test_notification_default_construction_shows_a_single_snooze_button(
    qt_app: QApplication,
) -> None:
    """Sans `site_scope`, un seul bouton générique (pas de 2e scope à proposer)."""
    del qt_app
    popup = DistractionNotification(_alert())
    assert len(_snooze_buttons(popup)) == 1


def test_notification_shows_a_single_snooze_button_without_a_distinct_site_scope(
    qt_app: QApplication,
) -> None:
    """Instagram : le libellé niveau 1 est déjà stable, pas besoin d'un 2e bouton "site"."""
    del qt_app
    popup = DistractionNotification(_alert(app_label="Instagram", site_scope="Instagram"))
    assert len(_snooze_buttons(popup)) == 1


def test_notification_shows_two_snooze_buttons_for_a_distinct_site_scope(
    qt_app: QApplication,
) -> None:
    """YouTube : le libellé (titre vidéo) diffère du scope "site" -> ignorer vidéo OU site."""
    del qt_app
    popup = DistractionNotification(_alert(app_label="Funny cats - YouTube", site_scope="YouTube"))
    buttons = _snooze_buttons(popup)
    assert len(buttons) == 2
    assert any("YouTube" in button.text() for button in buttons)


def test_notification_emits_snooze_requested_with_the_exact_label_scope(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = DistractionNotification(_alert(app_label="Funny cats - YouTube", site_scope="YouTube"))
    snoozed: list[str] = []
    acknowledged: list[bool] = []
    popup.snooze_requested.connect(snoozed.append)
    popup.acknowledged.connect(lambda: acknowledged.append(True))
    generic_button = next(b for b in _snooze_buttons(popup) if "YouTube" not in b.text())

    generic_button.click()
    popup._finish_close()  # simule la fin de l'animation de sortie ("clignement")

    assert snoozed == ["Funny cats - YouTube"]
    assert acknowledged == [True]
    assert popup.isVisible() is False


def test_notification_emits_snooze_requested_with_the_site_scope(qt_app: QApplication) -> None:
    del qt_app
    popup = DistractionNotification(_alert(app_label="Funny cats - YouTube", site_scope="YouTube"))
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


def test_double_clicking_a_capsule_button_only_acts_once(qt_app: QApplication) -> None:
    """Le 2e clic pendant le clignement de sortie minimisait une 2e fenêtre."""
    del qt_app
    popup = DistractionNotification(_alert())
    minimize_requested: list[bool] = []
    popup.minimize_requested.connect(lambda: minimize_requested.append(True))

    popup._on_acknowledge()
    popup._on_acknowledge()

    assert minimize_requested == [True]
