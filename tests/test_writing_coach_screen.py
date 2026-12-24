"""Tests de Writing Coach et Email Coach dans la fenêtre d'Iris : tuile, catalogue, réglages."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from modules.writing_coach.watcher import ATTACHMENT_KEY
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.launcher.email_coach_screen import build_email_coach_screen
from shared.launcher.home_window import (
    SCREEN_CONSENTS,
    SCREEN_EMAIL_COACH_DETAIL,
    SCREEN_MODULES,
    SCREEN_WRITING_COACH_DETAIL,
    HomeWindow,
)
from shared.launcher.module_screen import module_tile
from shared.launcher.qml_accueil_widget import AccueilQmlWidget
from shared.launcher.widgets import ToggleSwitch
from shared.launcher.writing_coach_screen import (
    WRITING_AI_TITLE,
    WritingCoachControls,
    build_writing_coach_screen,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import DEFAULT_THEME_NAME, THEMES, theme_manager

_TONE_KEYS = ("TON:Mme Laurent", "TON:")
_FRENCH_WORDS = {"les", "une", "faute", "fautes", "tes", "ton", "texte", "iris,", "pendant", "le"}


class FakeCoach:
    """Module factice : note ce que la fenêtre lui demande."""

    def __init__(self) -> None:
        self.current = ModuleStatus.RUNNING
        self.granted = False
        self.ignored = ("ACCORD:je vous envoi", "IA:si ya", ATTACHMENT_KEY, *_TONE_KEYS)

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
    def ignored_faults(self) -> tuple[str, ...]:
        return self.ignored

    def stop_ignoring(self, key: str) -> None:
        self.ignored = tuple(other for other in self.ignored if other != key)


@pytest.fixture
def coach() -> Iterator[FakeCoach]:
    yield FakeCoach()
    translator.set_language(DEFAULT_LANGUAGE)
    theme_manager.set_theme(DEFAULT_THEME_NAME)


def _root(window: HomeWindow) -> QObject:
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


def test_the_tile_switches_the_module_and_opens_its_settings(
    qt_app: QApplication, coach: FakeCoach
) -> None:
    window = HomeWindow(writing_coach=coach)
    root = _root(window)
    getattr(root, "moduleToggled").emit("writing_coach", False)
    qt_app.processEvents()
    assert coach.status is ModuleStatus.PAUSED
    # L'autre module n'a pas bougé.
    assert window._focus_guard_running is True

    getattr(_root(window), "moduleOpenRequested").emit("writing_coach")
    qt_app.processEvents()
    assert window._active_screen == SCREEN_WRITING_COACH_DETAIL
    assert "En pause" in _texts(window)


def test_the_tile_receives_the_real_state(qt_app: QApplication, coach: FakeCoach) -> None:
    coach.current = ModuleStatus.STARTING
    window = HomeWindow(writing_coach=coach)
    tiles = {
        module["key"]: module
        for section in _root(window).property("home")["catalog"]["sections"]
        for module in section["modules"]
    }
    tile = tiles["writing_coach"]
    assert (tile["on"], tile["live"], tile["statusLabel"]) == (True, False, "Démarrage…")
    assert tiles["focus_guard"]["live"] is True


@pytest.mark.parametrize(
    ("status", "on", "live"),
    [
        (ModuleStatus.PAUSED, False, False),
        (ModuleStatus.STARTING, True, False),
        (ModuleStatus.RUNNING, True, True),
        (ModuleStatus.UNAVAILABLE, True, False),
    ],
)
def test_only_a_working_module_has_the_green_dot(
    status: ModuleStatus, on: bool, live: bool
) -> None:
    tile = module_tile(status)
    assert (tile.on, tile.live) == (on, live)


def test_the_module_list_leads_to_the_settings(qt_app: QApplication, coach: FakeCoach) -> None:
    del qt_app
    window = HomeWindow(writing_coach=coach)
    window._navigate(SCREEN_MODULES)
    configure = [
        button for button in window.findChildren(QPushButton) if button.text() == "Configurer"
    ]
    assert len(configure) == 2
    configure[1].click()
    assert window._active_screen == SCREEN_WRITING_COACH_DETAIL


def test_the_settings_change_the_module(qt_app: QApplication, coach: FakeCoach) -> None:
    del qt_app
    window = HomeWindow(writing_coach=coach)
    window._navigate(SCREEN_WRITING_COACH_DETAIL)
    _toggle_of(window, WRITING_AI_TITLE).toggled.emit(True)
    assert coach.granted
    assert _toggle_of(window, WRITING_AI_TITLE).isChecked()

    ignored = {"je vous envoi", "si ya", "pièce jointe oubliée"}
    ignored |= {"Ton familier avec Mme Laurent", "Ton trop familier"}
    assert ignored <= set(_texts(window))
    remove = next(b for b in window.findChildren(QPushButton) if b.text() == "Retirer")
    remove.click()
    assert coach.ignored == ("IA:si ya", ATTACHMENT_KEY, *_TONE_KEYS)
    assert "je vous envoi" not in _texts(window)

    _toggle_of(window, "Module activé").toggled.emit(False)
    assert coach.status is ModuleStatus.PAUSED


def test_the_consent_can_be_given_and_withdrawn_with_the_others(
    qt_app: QApplication, coach: FakeCoach
) -> None:
    del qt_app
    coach.granted = True
    window = HomeWindow(writing_coach=coach)
    window._navigate(SCREEN_CONSENTS)
    _toggle_of(window, WRITING_AI_TITLE).toggled.emit(False)
    assert not coach.granted
    assert not _toggle_of(window, WRITING_AI_TITLE).isChecked()


def test_the_module_is_only_announced_where_it_does_not_exist(qt_app: QApplication) -> None:
    del qt_app
    window = HomeWindow()
    window._navigate(SCREEN_CONSENTS)
    assert WRITING_AI_TITLE not in _texts(window)
    window._navigate(SCREEN_MODULES)
    configure = [b for b in window.findChildren(QPushButton) if b.text() == "Configurer"]
    assert len(configure) == 1


@pytest.mark.parametrize("status", list(ModuleStatus))
def test_the_settings_exist_in_english(
    qt_app: QApplication, coach: FakeCoach, status: ModuleStatus
) -> None:
    del qt_app
    translator.set_language("en")
    coach.current = status
    controls: WritingCoachControls = coach
    screen = build_writing_coach_screen(
        THEMES["dark"], controls, on_back=lambda: None, on_changed=lambda: None
    )
    shown = [text for text in _texts(screen) if text not in ("je vous envoi", "si ya")]
    shown += [button.text() for button in screen.findChildren(QPushButton)]
    assert "AI proofreading and rewriting" in shown
    assert {"forgotten attachment", "Casual tone with Mme Laurent"} <= set(shown)
    assert not _FRENCH_WORDS.intersection(" ".join(shown).lower().split())


# ─── Email Coach ──────────────────────────────────────────────────────────────


def test_email_coach_has_its_tile_and_its_page(qt_app: QApplication, coach: FakeCoach) -> None:
    window = HomeWindow(writing_coach=FakeCoach(), email_coach=coach)
    getattr(_root(window), "moduleToggled").emit("email_coach", False)
    qt_app.processEvents()
    assert coach.status is ModuleStatus.PAUSED

    getattr(_root(window), "moduleOpenRequested").emit("email_coach")
    qt_app.processEvents()
    assert window._active_screen == SCREEN_EMAIL_COACH_DETAIL
    assert {"Ton trop familier", "Pièce jointe oubliée"} <= set(_texts(window))
    _toggle_of(window, "Module activé").toggled.emit(True)
    assert coach.status is ModuleStatus.STARTING


def test_the_shared_ai_consent_appears_once(qt_app: QApplication, coach: FakeCoach) -> None:
    """Email Coach reformule avec l'accord donné à Writing Coach, pas avec un second."""
    del qt_app
    window = HomeWindow(writing_coach=coach, email_coach=coach)
    window._navigate(SCREEN_CONSENTS)
    assert _texts(window).count(WRITING_AI_TITLE) == 1


def test_the_email_coach_page_exists_in_english(qt_app: QApplication, coach: FakeCoach) -> None:
    del qt_app
    translator.set_language("en")
    screen = build_email_coach_screen(
        THEMES["dark"], coach, on_back=lambda: None, on_changed=lambda: None
    )
    shown = _texts(screen)
    assert {"Tone too casual", "Forgotten attachment", "You press Send"} <= set(shown)
    assert not _FRENCH_WORDS.intersection(" ".join(shown).lower().split())
