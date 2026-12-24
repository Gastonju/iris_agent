"""Éléments visuels communs aux cartes, au panneau et à la fenêtre du Tutor."""

from __future__ import annotations

import re
from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QFrame, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from shared.side_panel.parts import panel_label
from shared.ui_theme.theme import theme_manager

_BUTTON_HEIGHT_PX = 36
_CARD_PADDING_PX = 14
_CARD_SPACING_PX = 6
_CARD_RADIUS_PX = 14
_SERIF_FAMILY = "Georgia"
# Taille des lettres selon la longueur : un long texte doit tenir sur la fiche.
_READING_SIZES = ((110, 20), (220, 17))
_SMALLEST_READING_PX = 14
# Espaces où le français interdit d'aller à la ligne : avant « ? » ou « € », après « ».
_STICKY_SPACE = re.compile(r" (?=[?!:;»€%])|(?<=«) ")
_NO_BREAK_SPACE = "\u00a0"


def text_label(text: str, color: str, size_px: int, *, bold: bool = False) -> QLabel:
    """Texte sur plusieurs lignes, sans « ? » ni « € » seul au début d'une ligne.

    Args:
        text: Texte déjà traduit. Il peut venir d'une page ou de l'IA.
        color: Couleur du thème courant.
        size_px: Taille des lettres.
        bold: Texte en gras.
    """
    return panel_label(_STICKY_SPACE.sub(_NO_BREAK_SPACE, text), color, size_px, bold=bold)


def outline_button(text: str, on_click: Callable[[], None]) -> QPushButton:
    """Bouton secondaire : contour fin sur fond de carte.

    Args:
        text: Libellé déjà traduit.
        on_click: Appelé au clic.
    """
    theme = theme_manager.current
    button = _button(text, on_click)
    button.setFixedHeight(_BUTTON_HEIGHT_PX)
    button.setStyleSheet(
        f"QPushButton {{ color: {theme.slate_900}; background: {theme.bg_card};"
        f" border: 1px solid {theme.slate_200}; border-radius: {_BUTTON_HEIGHT_PX // 2}px;"
        f" font-size: 13px; font-weight: 600; font-family: {theme.font_family};"
        " padding: 0 14px; }"
        f"QPushButton:hover {{ background: {theme.slate_50}; }}"
    )
    return button


def link_button(text: str, on_click: Callable[[], None]) -> QPushButton:
    """Action discrète, écrite comme un simple texte.

    Args:
        text: Libellé déjà traduit.
        on_click: Appelé au clic.
    """
    theme = theme_manager.current
    button = _button(text, on_click)
    button.setStyleSheet(
        f"QPushButton {{ color: {theme.slate_500}; background: transparent; border: none;"
        f" font-size: 12px; font-family: {theme.font_family}; padding: 2px; }}"
        f"QPushButton:hover {{ color: {theme.slate_900}; }}"
    )
    return button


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


def _button(text: str, on_click: Callable[[], None]) -> QPushButton:
    button = QPushButton(text)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    # Prendre le focus ferait sortir l'élève du champ où il écrit sa réponse.
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.clicked.connect(lambda: on_click())
    return button
