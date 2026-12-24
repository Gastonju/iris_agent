"""Tests d'Article Reader dans la fenêtre d'Iris : tuile, catalogue, réglages, consentement."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime

import pytest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton, QWidget

from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.launcher.article_reader_screen import (
    READING_AI_TITLE,
    build_article_reader_screen,
)
from shared.launcher.home_window import (
    SCREEN_ARTICLE_READER_DETAIL,
    SCREEN_CONSENTS,
    SCREEN_MODULES,
    HomeWindow,
)
from shared.launcher.qml_accueil_widget import AccueilQmlWidget
from shared.launcher.widgets import ToggleSwitch
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import THEMES

_FRENCH_WORDS = {"les", "une", "tes", "ton", "texte", "le", "clique", "envoyé", "passage,"}


@dataclass(frozen=True)
class FakeNote:
    id: int
    title: str
    source: str = "Cours.pdf"
    kept_at: datetime = datetime(2026, 12, 24, 21, 5)


class FakeReader:
    """Module factice : note ce que la fenêtre lui demande."""

    def __init__(self) -> None:
        self.current = ModuleStatus.RUNNING
        self.granted = False
        self.notes: list[FakeNote] = []
        self.opened: list[int] = []

    def open_note(self, note_id: int) -> None:
        self.opened.append(note_id)

    def forget_note(self, note_id: int) -> None:
        self.notes = [note for note in self.notes if note.id != note_id]

    @property
    def status(self) -> ModuleStatus:
        return self.current

    def set_enabled(self, enabled: bool) -> None:
        self.current = ModuleStatus.RUNNING if enabled else ModuleStatus.PAUSED

    @property
    def ai_consent_granted(self) -> bool:
        return self.granted

    def set_ai_consent(self, granted: bool) -> None:
        self.granted = granted


@pytest.fixture
def reader(qt_app: QApplication) -> Iterator[FakeReader]:
    del qt_app
    yield FakeReader()
    translator.set_language(DEFAULT_LANGUAGE)


def _home(window: HomeWindow) -> QObject:
    widget = window.findChild(AccueilQmlWidget)
    assert widget is not None
    root = widget.rootObject()
    assert root is not None
    return root


def _texts(widget: QWidget) -> list[str]:
    return [label.text() for label in widget.findChildren(QLabel)]


def _toggle_of(window: QWidget, title: str) -> ToggleSwitch:
    label = next(label for label in window.findChildren(QLabel) if label.text() == title)
    row = label.parentWidget()
    assert row is not None
    return row.findChildren(ToggleSwitch)[0]


def test_the_tile_switches_the_module_and_opens_its_settings(
    qt_app: QApplication, reader: FakeReader
) -> None:
    window = HomeWindow(article_reader=reader)
    getattr(_home(window), "moduleToggled").emit("article_reader", False)
    qt_app.processEvents()
    assert reader.status is ModuleStatus.PAUSED
    assert window._focus_guard_running is True

    getattr(_home(window), "moduleOpenRequested").emit("article_reader")
    qt_app.processEvents()
    assert window._active_screen == SCREEN_ARTICLE_READER_DETAIL
    assert "En pause" in _texts(window)


def test_the_module_list_leads_to_the_settings_and_back(reader: FakeReader) -> None:
    window = HomeWindow(article_reader=reader)
    window._navigate(SCREEN_MODULES)
    buttons = window.findChildren(QPushButton)
    configure = [button for button in buttons if button.text() == "Configurer"]
    assert len(configure) == 2
    configure[1].click()
    assert window._active_screen == SCREEN_ARTICLE_READER_DETAIL
    back = next(b for b in window.findChildren(QPushButton) if b.text() == "Modules")
    back.click()
    assert window._active_screen == SCREEN_MODULES


@pytest.mark.parametrize("screen", [SCREEN_ARTICLE_READER_DETAIL, SCREEN_CONSENTS])
def test_the_consent_can_be_given_and_withdrawn(reader: FakeReader, screen: str) -> None:
    window = HomeWindow(article_reader=reader)
    window._navigate(screen)
    for granted in (True, False):
        _toggle_of(window, READING_AI_TITLE).toggled.emit(granted)
        assert reader.granted is granted
        assert _toggle_of(window, READING_AI_TITLE).isChecked() is granted


def test_the_module_is_only_announced_where_it_does_not_exist(qt_app: QApplication) -> None:
    del qt_app
    window = HomeWindow()
    window._navigate(SCREEN_CONSENTS)
    assert READING_AI_TITLE not in _texts(window)


def _notes_screen(reader: FakeReader) -> HomeWindow:
    window = HomeWindow(article_reader=reader)
    window._navigate(SCREEN_ARTICLE_READER_DETAIL)
    return window


def _click(window: QWidget, text: str) -> None:
    next(b for b in window.findChildren(QPushButton) if b.text() == text).click()


def test_the_kept_notes_are_listed_and_open(reader: FakeReader) -> None:
    assert "Rien pour l'instant" in _texts(_notes_screen(reader))
    reader.notes = [FakeNote(2, "La marge baisse."), FakeNote(1, "Le capital augmente.", "")]
    window = _notes_screen(reader)
    texts = _texts(window)
    assert "Rien pour l'instant" not in texts
    assert "Cours.pdf · 24 décembre 2026" in texts
    assert "24 décembre 2026" in texts
    assert texts.index("La marge baisse.") < texts.index("Le capital augmente.")
    _click(window, "Ouvrir")
    assert reader.opened == [2]


@pytest.mark.parametrize("agreed", [True, False])
def test_a_note_is_deleted_only_after_a_confirmation(
    qt_app: QApplication, reader: FakeReader, monkeypatch: pytest.MonkeyPatch, agreed: bool
) -> None:
    buttons = QMessageBox.StandardButton
    answer = buttons.Yes if agreed else buttons.No
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: answer)
    reader.notes = [FakeNote(1, "La marge baisse.")]
    window = _notes_screen(reader)
    _click(window, "Supprimer")
    qt_app.processEvents()
    assert reader.notes == ([] if agreed else [FakeNote(1, "La marge baisse.")])
    assert ("Rien pour l'instant" in _texts(window)) is agreed


def test_the_settings_exist_in_english(reader: FakeReader) -> None:
    translator.set_language("en")
    reader.notes = [FakeNote(1, "Margins fall.")]
    screen = build_article_reader_screen(
        THEMES["dark"], reader, on_back=lambda: None, on_changed=lambda: None
    )
    shown = _texts(screen) + [button.text() for button in screen.findChildren(QPushButton)]
    assert "AI summaries, explanations and answers" in shown
    assert "Cours.pdf · 24 December 2026" in shown
    assert not _FRENCH_WORDS.intersection(" ".join(shown).lower().split())
