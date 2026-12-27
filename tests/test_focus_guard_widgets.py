"""Tests de `modules/focus_guard/widgets.py` (construction PySide6, sans rendu visuel)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from modules.focus_guard import constants, widgets
from modules.focus_guard.capsule import Capsule
from modules.focus_guard.detector import (
    DistractionAlert,
    build_break_reminder_message,
    build_end_of_day_summary_message,
)
from modules.focus_guard.entities.activity_summary import DailySummary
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
from shared.i18n import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, translator
from shared.ui_theme.theme import THEMES, Theme


@pytest.fixture
def in_language() -> Iterator[Callable[[str], None]]:
    """Change la langue d'Iris pour ce test seulement."""
    yield translator.set_language
    translator.set_language(DEFAULT_LANGUAGE)


def _alert(
    app_label: str = "Instagram", site_scope: str | None = None, total_s: int = 600, level: int = 0
) -> DistractionAlert:
    return DistractionAlert(
        app_label=app_label,
        site_scope=site_scope,
        work_key=app_label,
        total_s=total_s,
        level=level,
    )


def _button(popup: Capsule, text: str) -> QPushButton:
    return next(button for button in popup.findChildren(QPushButton) if button.text() == text)


def test_notification_emits_minimize_requested_and_acknowledged_on_button_click(
    qt_app: QApplication,
) -> None:
    del qt_app
    popup = DistractionNotification(_alert())
    minimize_requested: list[bool] = []
    acknowledged: list[bool] = []
    popup.minimize_requested.connect(lambda: minimize_requested.append(True))
    popup.acknowledged.connect(lambda: acknowledged.append(True))

    _button(popup, "Reprendre le travail").click()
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

    _button(popup, "Reprendre le travail").click()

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

    _button(popup, "Fermer la distraction").click()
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


@pytest.mark.parametrize("popup_class", [DistractionNotification, PutAwayNotification])
def test_work_button_asks_once_then_closes(
    qt_app: QApplication, popup_class: type[DistractionNotification | PutAwayNotification]
) -> None:
    del qt_app
    popup = popup_class(_alert())
    asked: list[bool] = []
    popup.work_requested.connect(lambda: asked.append(True))
    button = _button(popup, "C'est du travail")

    button.click()
    button.click()

    assert asked == [True]
    assert popup.is_closing


def test_put_away_popup_ok_button_changes_nothing(qt_app: QApplication) -> None:
    del qt_app
    popup = PutAwayNotification(_alert())
    asked: list[bool] = []
    popup.work_requested.connect(lambda: asked.append(True))

    _button(popup, "OK").click()

    assert asked == []
    assert popup.is_closing


def test_put_away_popup_names_the_site_rather_than_the_video(qt_app: QApplication) -> None:
    del qt_app
    popup = PutAwayNotification(_alert(app_label="Funny cats - YouTube", site_scope="YouTube"))
    assert popup._title_label.text() == "Encore YouTube ?"


@pytest.mark.parametrize("language", SUPPORTED_LANGUAGES)
@pytest.mark.parametrize("site_scope", [None, *constants.SITE_SCOPE_KEYWORDS.values()])
def test_no_button_overflows_the_capsule(
    qt_app: QApplication, in_language: Callable[[str], None], site_scope: str | None, language: str
) -> None:
    """Trois petits boutons côte à côte : aucun ne doit sortir du cadre ni être écrasé."""
    if "Segoe UI" not in QFontDatabase.families():
        pytest.skip("largeurs vérifiables seulement avec la vraie police de l'app")
    in_language(language)
    popup = DistractionNotification(_alert(app_label="Titre de page", site_scope=site_scope))
    popup.setGeometry(popup._full_rect)
    popup._show_opened_content()
    popup.show()
    qt_app.processEvents()

    for button in popup.findChildren(QPushButton):
        right_edge = button.mapTo(popup._content, button.rect().topRight()).x()
        assert button.width() >= button.sizeHint().width(), f"{button.text()!r} écrasé"
        assert right_edge < popup._content.width(), f"{button.text()!r} sort du cadre"


def _all_popups() -> list[Capsule]:
    return [
        DistractionNotification(_alert()),
        PutAwayNotification(_alert()),
        InfoNotification("Pause courte", "5 min pour souffler avant de reprendre."),
        CyclesFinishedNotification("Cycle terminé", "On repart ?", 4),
    ]


def test_every_popup_shares_the_same_style_and_place(qt_app: QApplication) -> None:
    """Aucune popup de l'ancien style (carte blanche en bas à droite) ne doit subsister."""
    del qt_app
    in_widgets = [
        value
        for value in vars(widgets).values()
        if isinstance(value, type) and issubclass(value, QWidget) and value is not QWidget
    ]
    assert all(issubclass(popup_class, Capsule) for popup_class in in_widgets)
    assert {type(popup) for popup in _all_popups()} == set(in_widgets) - {Capsule}

    first, *others = _all_popups()
    for popup in others:
        assert popup._full_rect == first._full_rect
        assert popup.windowFlags() == first.windowFlags()


def test_no_popup_ever_takes_the_focus(qt_app: QApplication) -> None:
    del qt_app
    for popup in _all_popups():
        assert bool(popup.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus) is True


@pytest.mark.parametrize("theme", THEMES.values(), ids=THEMES.keys())
def test_info_popup_is_not_amber(qt_app: QApplication, theme: Theme) -> None:
    """L'ambre veut dire "distraction" : une pause ne doit pas ressembler à une alerte."""
    del qt_app
    look = InfoNotification("Pause courte", "5 min", theme=theme)._look
    assert look.lash_on.name().lower() == theme.teal.lower()
    assert look.bg == theme.bg_card


def test_info_popup_ok_button_closes_it_once(qt_app: QApplication) -> None:
    del qt_app
    popup = InfoNotification("Pause courte", "5 min pour souffler avant de reprendre.")
    acknowledged: list[bool] = []
    popup.acknowledged.connect(lambda: acknowledged.append(True))

    _button(popup, "OK").click()
    _button(popup, "OK").click()
    popup._finish_close()

    assert acknowledged == [True]


def test_info_popup_closes_by_itself(qt_app: QApplication) -> None:
    del qt_app
    popup = InfoNotification("Pause courte", "5 min", auto_dismiss_ms=100)
    popup._enter_opened_state()
    assert popup._countdown_timer.isActive() is True

    popup._on_tick()

    assert popup.is_closing is True


def test_cycle_question_has_no_countdown_and_stays_until_answered(qt_app: QApplication) -> None:
    del qt_app
    popup = CyclesFinishedNotification("Cycle terminé", "On repart ?", 4)
    popup._start_open()
    popup._enter_opened_state()

    assert popup._countdown_timer.isActive() is False
    assert popup.is_closing is False
    assert (popup._iris._value_text, popup._iris._unit_text) == ("4", "sessions")
    assert popup._iris._lit_count == 48


@pytest.mark.parametrize(
    ("clicked", "expected"), [("Nouveau cycle", ["new"]), ("Arrêter", ["stop"])]
)
def test_cycle_question_relays_only_the_first_answer(
    qt_app: QApplication, clicked: str, expected: list[str]
) -> None:
    del qt_app
    popup = CyclesFinishedNotification("Cycle terminé", "On repart ?", 4)
    answers: list[str] = []
    popup.new_cycle_requested.connect(lambda: answers.append("new"))
    popup.stop_requested.connect(lambda: answers.append("stop"))

    _button(popup, clicked).click()
    _button(popup, "Nouveau cycle").click()
    _button(popup, "Arrêter").click()

    assert answers == expected


def test_a_window_title_is_never_rendered_as_html(qt_app: QApplication) -> None:
    del qt_app
    popup = DistractionNotification(_alert(app_label="<img src=x> <b>Titre</b>"))
    for label in popup.findChildren(QLabel):
        assert label.textFormat() is Qt.TextFormat.PlainText


def test_a_closed_popup_is_freed(qt_app: QApplication) -> None:
    """Sans `deleteLater`, chaque popup fermée restait en mémoire jusqu'à la fin de l'app."""
    popup = InfoNotification("Pause courte", "5 min")
    destroyed: list[bool] = []
    popup.destroyed.connect(lambda: destroyed.append(True))

    popup._finish_close()
    qt_app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    assert destroyed == [True]


def test_double_clicking_a_capsule_button_only_acts_once(qt_app: QApplication) -> None:
    """Le 2e clic pendant le clignement de sortie minimisait une 2e fenêtre."""
    del qt_app
    popup = DistractionNotification(_alert())
    minimize_requested: list[bool] = []
    popup.minimize_requested.connect(lambda: minimize_requested.append(True))

    _button(popup, "Reprendre le travail").click()
    _button(popup, "Reprendre le travail").click()

    assert minimize_requested == [True]


def _texts(popup: Capsule) -> tuple[str, ...]:
    """Ce qu'on lit sur une capsule : aperçu, titre, phrase, puis boutons."""
    buttons = [button.text() for button in popup.findChildren(QPushButton)]
    return (
        popup._preview_label.text(),
        popup._title_label.text(),
        popup._phrase_label.text(),
        *buttons,
    )


def test_every_popup_speaks_english_when_iris_does(
    qt_app: QApplication, in_language: Callable[[str], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Modules déjà importés en français : un texte lu à l'import resterait en français."""
    del qt_app
    cut_line = Capsule._build_line

    def _whole_line(
        popup: Capsule, text: str, font: QFont, width: int, parent: QWidget | None = None
    ) -> QLabel:
        # Selon la police du système, « 10 min on Instagram » peut finir par « … ».
        return cut_line(popup, text, font, width * 10, parent)

    monkeypatch.setattr(Capsule, "_build_line", _whole_line)
    in_language("en")
    minutes = constants.ALERT_SNOOZE_MINUTES
    video = _alert("Funny cats - YouTube", "YouTube")
    alert_buttons = (
        "Back to work",
        "Close the distraction",
        "It's work",
        f"Ignore {minutes} min",
    )

    assert _texts(DistractionNotification(_alert())) == (
        "10 min on Instagram",
        "On Instagram",
        "Back to work?",
        *alert_buttons,
    )
    assert _texts(DistractionNotification(_alert(level=1)))[1:3] == (
        "Still on Instagram",
        "It's still going. Close this tab and get back to it.",
    )
    assert _texts(DistractionNotification(_alert(level=2)))[1:3] == (
        "Last reminder",
        "Stop. Get back to work now.",
    )
    assert _texts(DistractionNotification(video))[-1] == f"Ignore YouTube {minutes} min"
    assert _texts(PutAwayNotification(video)) == (
        "YouTube again?",
        "YouTube again?",
        "Do you need it for work? Iris will remember.",
        "It's work",
        "OK",
    )
    assert _texts(CyclesFinishedNotification(*build_cycles_finished_message(1), 4)) == (
        "Cycle finished",
        "Cycle finished",
        "Well done! Start another cycle?",
        "New cycle",
        "Stop",
    )


def test_every_message_speaks_english_when_iris_does(in_language: Callable[[str], None]) -> None:
    in_language("en")
    day = date(2026, 12, 21)
    empty = DailySummary(day, 0, 0, 0, (), (), ())
    busy = DailySummary(day, 90 * 60, 30 * 60, 2, (), (), ())

    assert build_cycles_finished_message(3) == (
        "3 cycles finished",
        "Well done! Start another set?",
    )
    assert build_phase_change_message(PomodoroPhase.WORK, 25 * 60, 2, 4) == (
        "Back to work",
        "Session 2 of 4: 25 min of focus.",
    )
    assert build_phase_change_message(PomodoroPhase.SHORT_BREAK, 5 * 60, 1, 4) == (
        "Short break",
        "5 min to catch your breath before the next session.",
    )
    assert build_phase_change_message(PomodoroPhase.LONG_BREAK, 15 * 60, 4, 4) == (
        "Long break",
        "15 min of real rest, well deserved.",
    )
    assert build_break_reminder_message(90 * 60) == (
        "Take a break",
        "1 h 30 without a pause. Stretch or step away for a moment.",
    )
    assert build_end_of_day_summary_message(empty) == ("Day finished", "Nothing tracked today.")
    assert build_end_of_day_summary_message(busy) == (
        "Day finished",
        "1 h 30 of focus, 30 min of distraction (75% focused, 2 alert(s)).",
    )
