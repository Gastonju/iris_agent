"""Tests du gestionnaire de thèmes et du traducteur FR/EN (logique pure, sans fenêtre)."""

from collections.abc import Iterator
from datetime import date

import pytest
from PySide6.QtWidgets import QApplication

from shared.i18n import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, long_date, tr, translator
from shared.ui_theme.theme import DEFAULT_THEME_NAME, THEMES, theme_manager


@pytest.fixture(autouse=True)
def _reset_theme_and_language(qt_app: QApplication) -> Iterator[None]:
    """Remet thème et langue par défaut après chaque test (états globaux partagés).

    Dépend de `qt_app` (session) : `theme_manager`/`translator` sont des
    `QObject` globaux, valides seulement tant qu'une `QApplication` vit.
    """
    yield
    theme_manager.set_theme(DEFAULT_THEME_NAME)
    translator.set_language(DEFAULT_LANGUAGE)


def test_four_themes_are_registered() -> None:
    """Le projet propose bien 4 thèmes distincts."""
    assert len(THEMES) == 4


def test_set_theme_switches_current_and_emits_signal() -> None:
    """Changer de thème met à jour `current` et notifie les abonnés."""
    received: list[str] = []
    theme_manager.theme_changed.connect(lambda theme: received.append(theme.name))

    theme_manager.set_theme("dark")

    assert theme_manager.current.name == "dark"
    assert received == ["dark"]


def test_set_theme_unknown_name_is_ignored() -> None:
    """Un nom de thème inconnu n'a aucun effet."""
    theme_manager.set_theme("does-not-exist")

    assert theme_manager.current.name == DEFAULT_THEME_NAME


def test_set_language_translates_known_strings() -> None:
    """Basculer en anglais traduit un texte connu du catalogue."""
    translator.set_language("en")

    assert tr("Ouvrir") == "Open"


def test_set_language_leaves_unknown_strings_unchanged() -> None:
    """Un texte sans traduction est renvoyé tel quel, même en anglais."""
    translator.set_language("en")

    assert tr("Focus Guard") == "Focus Guard"


def test_default_language_is_french_passthrough() -> None:
    """En français (langue source), `tr()` ne modifie jamais le texte."""
    assert translator.language == DEFAULT_LANGUAGE
    assert tr("Ouvrir") == "Ouvrir"


def test_supported_languages_contains_fr_and_en() -> None:
    """Les deux langues annoncées sont bien supportées."""
    assert set(SUPPORTED_LANGUAGES) == {"fr", "en"}


@pytest.mark.parametrize(
    ("language", "moment", "written"),
    [
        ("fr", date(2027, 3, 1), "1er mars 2027"),
        ("fr", date(2027, 3, 2), "2 mars 2027"),
        ("fr", date(2027, 3, 21), "21 mars 2027"),
        ("en", date(2027, 3, 1), "1 March 2027"),
    ],
)
def test_the_first_day_of_a_month(language: str, moment: date, written: str) -> None:
    """Le français écrit « 1er mars », et aucun autre jour n'a de terminaison."""
    translator.set_language(language)
    try:
        assert long_date(moment) == written
    finally:
        translator.set_language(DEFAULT_LANGUAGE)
