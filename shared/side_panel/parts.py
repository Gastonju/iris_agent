"""Éléments communs aux contenus du panneau : textes et boutons."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton

from shared.ui_theme.theme import theme_manager

_BUTTON_HEIGHT_PX = 36


def panel_label(text: str, color: str, size_px: int, *, bold: bool = False) -> QLabel:
    """Texte sur plusieurs lignes, jamais interprété comme du HTML.

    Args:
        text: Texte déjà traduit. Il peut venir d'une autre application.
        color: Couleur du thème courant.
        size_px: Taille des lettres.
        bold: Texte en gras.
    """
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    weight = "700" if bold else "400"
    label.setStyleSheet(
        f"color: {color}; background: transparent; border: none; font-size: {size_px}px;"
        f" font-weight: {weight}; font-family: {theme_manager.current.font_family};"
    )
    return label


def panel_button(text: str, on_click: Callable[[], None], *, primary: bool) -> QPushButton:
    """Bouton en pilule, sur toute la largeur. Ne prend jamais le focus.

    Args:
        text: Libellé déjà traduit.
        on_click: Appelé au clic.
        primary: Action principale (couleur de marque) ou secondaire (gris).
    """
    theme = theme_manager.current
    button = QPushButton(text)
    button.setFixedHeight(_BUTTON_HEIGHT_PX)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    color, background = (
        (theme.bg_card, theme.teal) if primary else (theme.slate_700, theme.slate_100)
    )
    button.setStyleSheet(
        f"color: {color}; background: {background}; border: none; font-size: 13px;"
        f" border-radius: {_BUTTON_HEIGHT_PX // 2}px; font-family: {theme.font_family};"
        " font-weight: 600;"
    )
    button.clicked.connect(lambda: on_click())
    return button
