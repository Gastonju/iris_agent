"""Tests du Tutor dans la fenêtre d'Iris : tuile, catalogue, réglages, consentement."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.launcher.home_window import (
    SCREEN_CONSENTS,
    SCREEN_HOME,
    SCREEN_MODULES,
    SCREEN_TUTOR_DETAIL,
    HomeWindow,
)
from shared.launcher.qml_accueil_widget import AccueilQmlWidget
from shared.launcher.tutor_screen import (
    TUTOR_AI_TITLE,
    TutorControls,
    build_tutor_screen,
    tutor_tile,
)
from shared.launcher.widgets import ToggleSwitch
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import DEFAULT_THEME_NAME, THEMES, theme_manager

_FRENCH_WORDS = {"les", "une", "tes", "ton", "fiches", "revoir", "pendant", "le", "sur", "aide"}


class FakeTutor:
    """Module factice : note ce que la fenêtre lui demande."""

    def __init__(self) -> None:
        self.current = ModuleStatus.RUNNING
        self.granted = False
        self.due = 3
        self.opened = 0

    @property
    def status(self) -> ModuleStatus:
        return self.current

    def set_enabled(self, enabled: bool) -> None:
        self.current = ModuleStatus.STARTING if enabled else ModuleStatus.PAUSED

    @property
    def ai_consent_granted(self) -> bool:
        return self.granted

    def set_ai_consent(self, granted: bool) -> None:
        self.granted = granted

    @property
    def due_cards(self) -> int:
        return self.due

    def open_window(self) -> None:
        self.opened += 1


@pytest.fixture
def tutor() -> Iterator[FakeTutor]:
    yield FakeTutor()
    translator.set_language(DEFAULT_LANGUAGE)
    theme_manager.set_theme(DEFAULT_THEME_NAME)


def _home(window: HomeWindow) -> QObject:
    widget = window.findChild(AccueilQmlWidget)
    assert widget is not None
    root = widget.rootObject()
    assert root is not None
    return root


def _texts(widget: QWidget) -> list[str]:
    return [label.text() for label in widget.findChildren(QLabel)]


def _toggle_of(window: QWidget, title: str) -> ToggleSwitch:
    """Interrupteur du plus petit bloc qui contient le texte `title`."""
    label = next(label for label in window.findChildren(QLabel) if label.text() == title)
    block = label.parentWidget()
    while block is not None and not block.findChildren(ToggleSwitch):
        block = block.parentWidget()
    assert block is not None
    return block.findChildren(ToggleSwitch)[0]


def test_the_tile_opens_the_tutor_window_and_not_the_settings(
    qt_app: QApplication, tutor: FakeTutor
) -> None:
    window = HomeWindow(tutor=tutor)
    getattr(_home(window), "moduleOpenRequested").emit("tutor")
    qt_app.processEvents()
    assert tutor.opened == 1
    assert window._active_screen == SCREEN_HOME


def test_the_tile_switches_only_this_module(qt_app: QApplication, tutor: FakeTutor) -> None:
    window = HomeWindow(tutor=tutor)
    getattr(_home(window), "moduleToggled").emit("tutor", False)
    qt_app.processEvents()
    assert tutor.status is ModuleStatus.PAUSED
    assert window._focus_guard_running is True


@pytest.mark.parametrize(
    ("due", "metric", "label"),
    [(3, "3 fiches", "à revoir aujourd'hui"), (1, "1 fiche", "à revoir aujourd'hui"), (0, "", "")],
)
def test_the_tile_counts_the_cards_of_the_day(
    tutor: FakeTutor, due: int, metric: str, label: str
) -> None:
    tutor.due = due
    tile = tutor_tile(tutor)
    assert (tile.metric, tile.metric_label) == (metric, label)
    assert tile.on and tile.live


def test_the_module_list_opens_the_window_or_the_settings(
    qt_app: QApplication, tutor: FakeTutor
) -> None:
    del qt_app
    window = HomeWindow(tutor=tutor)
    window._navigate(SCREEN_MODULES)
    buttons = {button.text(): button for button in window.findChildren(QPushButton)}
    buttons["Ouvrir"].click()
    assert tutor.opened == 1
    configure = [b for b in window.findChildren(QPushButton) if b.text() == "Configurer"]
    assert len(configure) == 2
    configure[1].click()
    assert window._active_screen == SCREEN_TUTOR_DETAIL


def test_the_settings_change_the_module(qt_app: QApplication, tutor: FakeTutor) -> None:
    del qt_app
    window = HomeWindow(tutor=tutor)
    window._navigate(SCREEN_TUTOR_DETAIL)
    _toggle_of(window, TUTOR_AI_TITLE).toggled.emit(True)
    assert tutor.granted
    assert _toggle_of(window, TUTOR_AI_TITLE).isChecked()
    next(b for b in window.findChildren(QPushButton) if b.text() == "Ouvrir").click()
    assert tutor.opened == 1
    _toggle_of(window, "Module activé").toggled.emit(False)
    assert tutor.status is ModuleStatus.PAUSED


def test_the_consent_can_be_withdrawn_with_the_others(
    qt_app: QApplication, tutor: FakeTutor
) -> None:
    del qt_app
    tutor.granted = True
    window = HomeWindow(tutor=tutor)
    window._navigate(SCREEN_CONSENTS)
    _toggle_of(window, TUTOR_AI_TITLE).toggled.emit(False)
    assert not tutor.granted
    assert not _toggle_of(window, TUTOR_AI_TITLE).isChecked()


def test_the_upgrade_teaser_forgets_what_is_already_open(
    qt_app: QApplication, tutor: FakeTutor
) -> None:
    del qt_app
    assert "Tutor" in HomeWindow()._upgrade_teaser()
    teaser = HomeWindow(tutor=tutor)._upgrade_teaser()
    assert "Tutor" not in teaser
    assert "4 autres modules" in teaser


def test_the_module_stays_locked_where_it_does_not_exist(qt_app: QApplication) -> None:
    del qt_app
    window = HomeWindow()
    window._navigate(SCREEN_CONSENTS)
    assert TUTOR_AI_TITLE not in _texts(window)
    window._navigate(SCREEN_MODULES)
    assert "Ouvrir" not in [button.text() for button in window.findChildren(QPushButton)]


def test_the_settings_say_when_the_pages_are_no_longer_followed(
    qt_app: QApplication, tutor: FakeTutor
) -> None:
    del qt_app
    window = HomeWindow(tutor=tutor)
    window._navigate(SCREEN_TUTOR_DETAIL)
    note = "Iris n'arrive plus à suivre tes pages de cours."
    assert note not in " ".join(_texts(window))
    tutor.current = ModuleStatus.UNAVAILABLE
    window._rebuild()
    assert note in " ".join(_texts(window))


@pytest.mark.parametrize("status", [ModuleStatus.RUNNING, ModuleStatus.UNAVAILABLE])
@pytest.mark.parametrize("due", [0, 1, 3])
def test_the_settings_exist_in_english(
    qt_app: QApplication, tutor: FakeTutor, due: int, status: ModuleStatus
) -> None:
    del qt_app
    translator.set_language("en")
    tutor.due = due
    tutor.current = status
    controls: TutorControls = tutor
    screen = build_tutor_screen(
        THEMES["dark"], controls, on_back=lambda: None, on_changed=lambda: None
    )
    shown = _texts(screen) + [button.text() for button in screen.findChildren(QPushButton)]
    assert "AI hints, flashcards and explanations" in shown
    assert not _FRENCH_WORDS.intersection(" ".join(shown).lower().split())
