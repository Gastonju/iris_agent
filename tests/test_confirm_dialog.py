"""Tests de la fenêtre de confirmation au style d'Iris."""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QWidget

from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.launcher.confirm_dialog import confirm
from shared.ui_theme.theme import DEFAULT_THEME_NAME, THEMES, theme_manager


@pytest.fixture
def window(qt_app: QApplication) -> Iterator[QWidget]:
    window = QWidget()
    window.resize(900, 600)
    yield window
    window.deleteLater()
    theme_manager.set_theme(DEFAULT_THEME_NAME)
    translator.set_language(DEFAULT_LANGUAGE)


def _answer(window: QWidget, act: Callable[[QDialog], None], *, is_final: bool = True) -> bool:
    """Pose la question, et répond avec `act` une fois la fenêtre ouverte."""

    def _act() -> None:
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, QDialog)
        try:
            act(dialog)
        finally:
            # Une vérification ratée ne doit pas laisser le test attendre pour toujours.
            if dialog.isVisible():
                dialog.reject()

    QTimer.singleShot(0, _act)
    question = "Supprimer « Lire » ? Tu ne pourras pas la retrouver."
    return confirm(window, "Supprimer la tâche", question, "Supprimer", is_final=is_final)


def _button(dialog: QDialog, text: str) -> QPushButton:
    return next(button for button in dialog.findChildren(QPushButton) if button.text() == text)


def test_only_the_named_button_accepts(window: QWidget) -> None:
    assert _answer(window, lambda dialog: _button(dialog, "Supprimer").click()) is True
    assert _answer(window, lambda dialog: _button(dialog, "Annuler").click()) is False


@pytest.mark.parametrize("key", [Qt.Key.Key_Escape, Qt.Key.Key_Return])
def test_a_key_pressed_too_fast_deletes_nothing(window: QWidget, key: Qt.Key) -> None:
    assert _answer(window, lambda dialog: QTest.keyClick(dialog, key)) is False


def test_the_window_has_no_system_frame_nor_english_word(window: QWidget) -> None:
    seen: list[str] = []

    def _look(dialog: QDialog) -> None:
        assert dialog.windowFlags() & Qt.WindowType.FramelessWindowHint
        seen.extend(label.text() for label in dialog.findChildren(QLabel))
        seen.extend(button.text() for button in dialog.findChildren(QPushButton))

    _answer(window, _look)
    assert seen == [
        "Supprimer la tâche",
        "Supprimer « Lire » ? Tu ne pourras pas la retrouver.",
        "Annuler",
        "Supprimer",
    ]


def test_the_window_behind_is_dimmed_only_during_the_question(window: QWidget) -> None:
    window.show()

    def _veils() -> list[bool]:
        return [veil.isVisible() for veil in window.findChildren(QWidget, "ui-veil")]

    seen: list[list[bool]] = []
    _answer(window, lambda _dialog: seen.append(_veils()))
    assert seen == [[True]] and not any(_veils())


@pytest.mark.parametrize("name", list(THEMES))
def test_the_colors_follow_the_theme(window: QWidget, name: str) -> None:
    theme_manager.set_theme(name)
    theme = theme_manager.current
    styles: list[str] = []

    def _look(dialog: QDialog) -> None:
        styles.append(_button(dialog, "Supprimer").styleSheet())

    _answer(window, _look)
    _answer(window, _look, is_final=False)
    assert theme.red in styles[0] and theme.teal in styles[1]
