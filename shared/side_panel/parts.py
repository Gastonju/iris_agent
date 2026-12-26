"""Éléments communs au panneau et à la carte du coin : textes et boutons."""

from __future__ import annotations

import re
from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton

from shared.ui_theme.theme import theme_manager

_BUTTON_HEIGHT_PX = 36
# Espaces où le français interdit d'aller à la ligne : avant « ? » ou « € », après « ».
_STICKY_SPACE = re.compile(r" (?=[?!:;»€%])|(?<=«) ")
_NO_BREAK_SPACE = "\u00a0"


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


def text_label(text: str, color: str, size_px: int, *, bold: bool = False) -> QLabel:
    """Texte sur plusieurs lignes, sans « ? » ni « € » seul au début d'une ligne.

    Args:
        text: Texte déjà traduit. Il peut venir d'une page ou de l'IA.
        color: Couleur du thème courant.
        size_px: Taille des lettres.
        bold: Texte en gras.
    """
    return panel_label(with_sticky_spaces(text), color, size_px, bold=bold)


def with_sticky_spaces(text: str) -> str:
    """Même texte, qui ne va jamais à la ligne juste avant « ? » ou « € »."""
    return _STICKY_SPACE.sub(_NO_BREAK_SPACE, text)


def panel_button(text: str, on_click: Callable[[], None], *, primary: bool) -> QPushButton:
    """Bouton en pilule, sur toute la largeur. Ne prend jamais le focus.

    Args:
        text: Libellé déjà traduit.
        on_click: Appelé au clic.
        primary: Action principale (couleur de marque) ou secondaire (gris).
    """
    theme = theme_manager.current
    button = _button(text, on_click)
    button.setFixedHeight(_BUTTON_HEIGHT_PX)
    color, background = (
        (theme.bg_card, theme.teal) if primary else (theme.slate_700, theme.slate_100)
    )
    button.setStyleSheet(
        f"color: {color}; background: {background}; border: none; font-size: 13px;"
        f" border-radius: {_BUTTON_HEIGHT_PX // 2}px; font-family: {theme.font_family};"
        " font-weight: 600;"
    )
    return button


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


def _button(text: str, on_click: Callable[[], None]) -> QPushButton:
    button = QPushButton(text)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    # Prendre le focus ferait sortir l'utilisateur du champ où il écrit.
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.clicked.connect(lambda: on_click())
    return button
