"""Onglets d'un écran de module : le titre de chaque page, celui de la page affichée souligné."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

from shared.i18n import tr
from shared.launcher.fit_row import FitRow
from shared.launcher.widgets import make_line
from shared.ui_theme.theme import Theme

_GAP_PX = 20


def build_tabs(
    theme: Theme, titles: Sequence[str], chosen: str, on_open: Callable[[str], None]
) -> QWidget:
    """Construit la rangée d'onglets, sur deux lignes quand la fenêtre est étroite.

    Args:
        theme: Thème actif.
        titles: Titre de chaque page (texte source en français).
        chosen: Celui de la page affichée, vide si aucune ne l'est.
        on_open: Appelé avec le titre cliqué.
    """
    tabs = QWidget()
    layout = QVBoxLayout(tabs)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    row = FitRow(_GAP_PX, [0] * len(titles), line_gap=0)
    for title in titles:
        tab = _make_tab(theme, tr(title), title == chosen)
        tab.clicked.connect(lambda _=False, title=title: on_open(title))
        row.addWidget(tab)
    layout.addLayout(row)
    layout.addWidget(make_line(theme))
    return tabs


def _make_tab(theme: Theme, text: str, is_chosen: bool) -> QPushButton:
    """Titre d'onglet, souligné quand sa page est affichée."""
    tab = QPushButton(text)
    tab.setCursor(Qt.CursorShape.PointingHandCursor)
    tab.setCheckable(True)
    tab.setChecked(is_chosen)
    color, underline = (theme.teal, theme.teal) if is_chosen else (theme.slate_600, "transparent")
    tab.setStyleSheet(
        "QPushButton { border: none; background: transparent; padding: 8px 2px;"
        f" border-bottom: 2px solid {underline}; color: {color}; font-size: 13px;"
        " font-weight: 600; }"
        f"QPushButton:hover {{ color: {theme.teal}; }}"
    )
    return tab
