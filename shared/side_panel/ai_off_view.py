"""Panneau d'un module dont l'IA est coupée. L'accord se donne dans Iris, jamais ici."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QVBoxLayout

from shared.i18n.translator import tr
from shared.side_panel.parts import panel_button, text_label
from shared.side_panel.themed_view import ThemedView
from shared.ui_theme.theme import theme_manager


class AiOffView(ThemedView):
    """Dit que rien n'est envoyé, et mène aux réglages du module."""

    def __init__(self, title: str, explanation: str, on_open_settings: Callable[[], None]) -> None:
        """Construit la vue.

        Args:
            title: Quel module est concerné, texte source en français.
            explanation: Ce que l'IA apporte à ce module, texte source en français.
            on_open_settings: Montre les réglages du module dans Iris.
        """
        super().__init__()
        self._title, self._explanation = title, explanation
        self._on_open_settings = on_open_settings
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """Explication et bouton vers les réglages."""
        theme = theme_manager.current
        column.addWidget(text_label(tr(self._title), theme.slate_900, 15, bold=True))
        column.addWidget(text_label(tr(self._explanation), theme.slate_700, 13))
        column.addWidget(
            panel_button(tr("Ouvrir les réglages"), self._on_open_settings, primary=True)
        )
