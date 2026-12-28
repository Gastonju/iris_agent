"""Écran du module Autonomous Actions : demander, confirmer, retrouver ce qui a été fait."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QVBoxLayout, QWidget

from shared.launcher.actions_controls import ActionsControls
from shared.launcher.widgets import build_module_breadcrumb, style_frame
from shared.ui_theme.theme import Theme

_NAME = "Autonomous Actions"
ACTIONS_AI_TITLE = "Comprendre tes demandes avec l'IA"
ACTIONS_AI_DESCRIPTION = (
    "Quand tu envoies une demande, ses mots et les fiches pas encore confirmées partent à l'IA "
    "(Groq). Jamais tes contacts, ni un numéro ou une adresse rempli dans une fiche. Sans cet "
    "accord, tu remplis les fiches toi-même."
)


class ActionsScreen(QWidget):
    """Se met à jour seul : la fenêtre ne le reconstruit pas, pour garder la saisie."""

    def __init__(self, theme: Theme, actions: ActionsControls, on_back: Callable[[], None]) -> None:
        """Construit l'écran.

        Args:
            theme: Thème actif.
            actions: Le module.
            on_back: Appelé au clic sur « Modules », dans le fil d'Ariane.
        """
        super().__init__()
        self._theme, self._actions = theme, actions
        style_frame(self, "ui-actions-screen", f"background-color: {theme.bg_app};")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 20, 32, 32)
        layout.addWidget(build_module_breadcrumb(theme, _NAME, on_back))
        layout.addStretch(1)
