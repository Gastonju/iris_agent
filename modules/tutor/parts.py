"""Éléments visuels communs au panneau et à la fenêtre du Tutor."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QFrame, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from shared.side_panel.parts import outline_button, text_label
from shared.side_panel.side_panel import CONTENT_WIDTH_PX
from shared.ui_theme.theme import theme_manager

_CARD_PADDING_PX = 14
_CARD_SPACING_PX = 6
_CARD_RADIUS_PX = 14
_SERIF_FAMILY = "Georgia"
# Place perdue de chaque côté du texte d'un bouton.
_BUTTON_PADDING_PX = 16
# Taille des lettres selon la longueur : un long texte doit tenir sur la fiche.
_READING_SIZES = ((110, 20), (220, 17))
_SMALLEST_READING_PX = 14


def tinted_card(background: str, border: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    """Bloc arrondi et la colonne où placer son contenu.

    Args:
        background: Couleur de fond du thème courant.
        border: Couleur du contour, `None` pour ne pas en mettre.
    """
    card = QFrame()
    card.setObjectName("tutorCard")
    outline = f"1px solid {border}" if border else "none"
    card.setStyleSheet(
        f"#tutorCard {{ background: {background}; border: {outline};"
        f" border-radius: {_CARD_RADIUS_PX}px; }}"
    )
    column = QVBoxLayout(card)
    column.setContentsMargins(*(_CARD_PADDING_PX,) * 4)
    column.setSpacing(_CARD_SPACING_PX)
    return card, column


def reading_label(text: str) -> QLabel:
    """Texte à lire et à réfléchir (question, réponse), dans une police de livre."""
    sizes = (size for max_chars, size in _READING_SIZES if len(text) <= max_chars)
    return serif_label(text, next(sizes, _SMALLEST_READING_PX))


def serif_label(text: str, size_px: int, *, bold: bool = False) -> QLabel:
    """Texte dans une police de livre."""
    label = text_label(text, theme_manager.current.slate_900, size_px, bold=bold)
    label.setStyleSheet(f"{label.styleSheet()} font-family: {_SERIF_FAMILY};")
    return label


def choice_button(text: str, on_click: Callable[[], None]) -> QPushButton:
    """Un choix d'une liste du panneau, sur une ligne, coupé s'il est trop long.

    Args:
        text: Texte tel quel : il peut venir d'une autre application.
        on_click: Appelé au clic.
    """
    button = outline_button("", on_click)
    style = "QPushButton { text-align: left; font-weight: 500; }"
    button.setStyleSheet(button.styleSheet() + style)
    # Sinon la police mesurée n'est pas celle qui s'affiche.
    button.ensurePolished()
    room = CONTENT_WIDTH_PX - 2 * _BUTTON_PADDING_PX
    shown = button.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, room)
    # Pour Qt, « & » souligne la lettre qui suit.
    button.setText(shown.replace("&", "&&"))
    button.setAccessibleName(text)
    return button


class WritingBox(QPlainTextEdit):
    """Champ sur plusieurs lignes. Avec `on_send`, Entrée envoie et Maj+Entrée va à la ligne."""

    def __init__(
        self, placeholder: str, height_px: int, on_send: Callable[[], None] | None = None
    ) -> None:
        """Construit un champ vide.

        Args:
            placeholder: Ce qu'il faut y écrire, déjà traduit.
            height_px: Hauteur fixe : un long texte défile.
            on_send: Appelé par Entrée, `None` pour que Entrée aille à la ligne.
        """
        super().__init__()
        self._on_send = on_send
        theme = theme_manager.current
        self.setPlaceholderText(placeholder)
        self.setFixedHeight(height_px)
        self.setTabChangesFocus(True)
        self.setStyleSheet(
            f"color: {theme.slate_900}; background: {theme.bg_card};"
            f" border: 1px solid {theme.slate_200}; border-radius: 12px; padding: 8px;"
            f" font-size: 13px; font-family: {theme.font_family};"
        )

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Entrée envoie, s'il y a quelqu'un à qui envoyer."""
        is_enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        is_new_line = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if self._on_send is not None and is_enter and not is_new_line:
            self._on_send()
        else:
            super().keyPressEvent(event)
