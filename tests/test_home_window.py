"""Tests de construction de l'écran d'accueil (pas de vérification visuelle)."""

from collections.abc import Iterator

import pytest
from PyQt6.QtWidgets import QApplication

from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.launcher.home_window import (
    MODULE_FILTER_LOCKED,
    SCREEN_CONSENTS,
    SCREEN_FOCUS_GUARD_DETAIL,
    SCREEN_HOME,
    SCREEN_MODULES,
    SCREEN_OVERVIEW,
    SCREEN_SETTINGS,
    DailySummaryView,
    HomeWindow,
)
from shared.ui_theme.theme import DEFAULT_THEME_NAME, theme_manager

_NO_APPS = (("", "0 min", 0.0), ("", "0 min", 0.0), ("", "0 min", 0.0))

_CUSTOM_SUMMARY = DailySummaryView(
    focus_percent=42,
    focused_time_label="1 h 05",
    distracted_time_label="12 min",
    pomodoro_cycle=2,
    pomodoro_total=8,
    minutes_to_break=5,
    hourly_bars=(),
    productive_apps=_NO_APPS,
    distractions=_NO_APPS,
    distraction_count=3,
)
_OTHER_CUSTOM_SUMMARY = DailySummaryView(
    focus_percent=90,
    focused_time_label="4 h 00",
    distracted_time_label="5 min",
    pomodoro_cycle=6,
    pomodoro_total=8,
    minutes_to_break=20,
    hourly_bars=(),
    productive_apps=_NO_APPS,
    distractions=_NO_APPS,
    distraction_count=1,
)


@pytest.fixture(autouse=True)
def _reset_theme_and_language() -> Iterator[None]:
    """Remet thème et langue par défaut après chaque test (états globaux partagés)."""
    yield
    theme_manager.set_theme(DEFAULT_THEME_NAME)
    translator.set_language(DEFAULT_LANGUAGE)


def test_home_window_builds_without_error(qt_app: QApplication) -> None:
    """La fenêtre se construit sans lever d'exception et affiche le bon titre."""
    window = HomeWindow()

    assert "Iris" in window.windowTitle()


def test_home_window_lists_all_catalog_modules(qt_app: QApplication) -> None:
    """Chaque module du catalogue a une entrée correspondante dans la fenêtre."""
    window = HomeWindow()

    total_modules = sum(len(section.modules) for section in window._catalog)

    assert total_modules == 10


def test_home_window_rebuilds_on_theme_change(qt_app: QApplication) -> None:
    """Changer de thème met à jour l'état de la fenêtre sans lever d'exception."""
    window = HomeWindow()

    theme_manager.set_theme("dark")

    assert window._theme.name == "dark"


def test_home_window_rebuilds_on_language_change(qt_app: QApplication) -> None:
    """Changer de langue traduit le titre de la fenêtre sans lever d'exception."""
    window = HomeWindow()

    translator.set_language("en")

    assert window.windowTitle() == "Iris — personal agent"


def test_home_window_navigates_to_settings_screen(qt_app: QApplication) -> None:
    """Naviguer vers "Réglages" change l'écran actif sans lever d'exception."""
    window = HomeWindow()
    assert window._active_screen == SCREEN_HOME

    window._navigate(SCREEN_SETTINGS)

    assert window._active_screen == SCREEN_SETTINGS


def test_home_window_navigate_to_same_screen_is_noop(qt_app: QApplication) -> None:
    """Naviguer vers l'écran déjà actif ne fait rien (pas de reconstruction inutile)."""
    window = HomeWindow()

    window._navigate(SCREEN_HOME)

    assert window._active_screen == SCREEN_HOME


def test_home_window_navigates_to_modules_screen(qt_app: QApplication) -> None:
    """Naviguer vers "Modules" change l'écran actif sans lever d'exception."""
    window = HomeWindow()

    window._navigate(SCREEN_MODULES)

    assert window._active_screen == SCREEN_MODULES


def test_home_window_module_filter_changes_without_error(qt_app: QApplication) -> None:
    """Changer le filtre de modules reconstruit l'écran sans lever d'exception."""
    window = HomeWindow()
    window._navigate(SCREEN_MODULES)

    window._set_module_filter(MODULE_FILTER_LOCKED)

    assert window._module_filter == MODULE_FILTER_LOCKED


def test_home_window_navigates_to_overview_screen(qt_app: QApplication) -> None:
    """Naviguer vers "Bilan" change l'écran actif sans lever d'exception."""
    window = HomeWindow()

    window._navigate(SCREEN_OVERVIEW)

    assert window._active_screen == SCREEN_OVERVIEW


def test_home_window_navigates_to_consents_screen(qt_app: QApplication) -> None:
    """Naviguer vers "Consentements" change l'écran actif sans lever d'exception."""
    window = HomeWindow()

    window._navigate(SCREEN_CONSENTS)

    assert window._active_screen == SCREEN_CONSENTS


def test_home_window_navigates_to_focus_guard_detail_screen(qt_app: QApplication) -> None:
    """Naviguer vers le détail de Focus Guard change l'écran actif sans lever d'exception."""
    window = HomeWindow()

    window._navigate(SCREEN_FOCUS_GUARD_DETAIL)

    assert window._active_screen == SCREEN_FOCUS_GUARD_DETAIL


def test_home_window_uses_placeholder_summary_without_provider(qt_app: QApplication) -> None:
    """Sans `summary_provider`, la fenêtre garde le gabarit de présentation."""
    window = HomeWindow()

    assert window._summary.distraction_count != _CUSTOM_SUMMARY.distraction_count


def test_home_window_uses_injected_summary_provider(qt_app: QApplication) -> None:
    """Avec `summary_provider`, la fenêtre affiche le vrai bilan dès la construction."""
    window = HomeWindow(summary_provider=lambda: _CUSTOM_SUMMARY)

    assert window._summary == _CUSTOM_SUMMARY


def test_home_window_refresh_live_data_pulls_latest_summary(qt_app: QApplication) -> None:
    """`_refresh_live_data` relit le provider (simule le tick du minuteur de rafraîchissement)."""
    summaries = [_CUSTOM_SUMMARY, _OTHER_CUSTOM_SUMMARY]
    window = HomeWindow(summary_provider=lambda: summaries.pop(0))
    assert window._summary == _CUSTOM_SUMMARY

    window._refresh_live_data()

    assert window._summary == _OTHER_CUSTOM_SUMMARY


def test_home_window_ai_consent_defaults_to_granted_without_provider(
    qt_app: QApplication,
) -> None:
    """Sans `ai_consent_provider`, la ligne de consentement IA reste affichée comme accordée."""
    window = HomeWindow()

    assert window._ai_consent_granted is True


def test_home_window_ai_consent_reflects_injected_provider(qt_app: QApplication) -> None:
    """Avec `ai_consent_provider`, la fenêtre reflète l'état réel du consentement."""
    window = HomeWindow(ai_consent_provider=lambda: False)

    assert window._ai_consent_granted is False


def test_home_window_toggling_ai_consent_calls_back_to_composition_root(
    qt_app: QApplication,
) -> None:
    """Basculer le consentement IA relaie le nouvel état au callback injecté."""
    received: list[bool] = []
    window = HomeWindow(ai_consent_provider=lambda: True, on_ai_consent_toggled=received.append)

    window._on_ai_consent_toggled(False)

    assert received == [False]
    assert window._ai_consent_granted is False
