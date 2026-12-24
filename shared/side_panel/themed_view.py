"""Contenu du panneau qui se refait quand l'utilisateur change de thème ou de langue."""

from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget

from shared.i18n.translator import translator
from shared.ui_theme.theme import theme_manager

_SPACING_PX = 10


class ThemedView(QWidget):
    """Vue qui garde son état et sait se redessiner entièrement.

    Textes et boutons reçoivent leurs couleurs et leur langue à leur création :
    en changer oblige à les recréer. Une vue écrit `build`, puis appelle `rebuild` à
    la fin de sa construction et à chaque changement d'état.
    """

    def __init__(self) -> None:
        """Prépare une vue vide."""
        super().__init__()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._body: QWidget | None = None
        theme_manager.theme_changed.connect(self._on_appearance_changed)
        translator.language_changed.connect(self._on_appearance_changed)

    def build(self, column: QVBoxLayout) -> None:
        """Ajoute à `column` le contenu correspondant à l'état actuel, aux couleurs du thème."""
        raise NotImplementedError

    def rebuild(self) -> None:
        """Remplace le contenu affiché."""
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(_SPACING_PX)
        self.build(column)
        if self._body is not None:
            self._layout.removeWidget(self._body)
            # Masqué tout de suite : la suppression n'a lieu qu'au prochain tour de Qt.
            self._body.hide()
            self._body.deleteLater()
        self._body = body
        self._layout.addWidget(body)
        # Sinon Qt ne l'affiche qu'au tour suivant, et le panneau se mesure sans lui.
        body.show()

    def _on_appearance_changed(self, choice: object) -> None:
        del choice
        self.rebuild()
