"""Thème et langue choisis par l'utilisateur, retrouvés à chaque lancement."""

from __future__ import annotations

from shared.app_settings import SettingsStore
from shared.i18n.translator import translator
from shared.ui_theme.theme import theme_manager


def restore_appearance(settings: SettingsStore) -> None:
    """Réapplique le thème et la langue choisis, et enregistre leurs prochains changements."""
    theme_name = settings.get("theme")
    if isinstance(theme_name, str):
        theme_manager.set_theme(theme_name)
    language = settings.get("language")
    if isinstance(language, str):
        translator.set_language(language)
    theme_manager.theme_changed.connect(lambda theme: settings.set("theme", theme.name))
    translator.language_changed.connect(lambda code: settings.set("language", code))
