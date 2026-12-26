"""Écran du module Portfolio : tout ce qu'il montre, rangé en onglets.

Ces pages ne sont pas dans la barre latérale : elles s'ouvrent depuis « Modules » ou depuis la tuile
de l'Accueil, comme celles des autres modules.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from shared.i18n import tr
from shared.launcher.ideas_page import DISCLAIMER, IdeasPage
from shared.launcher.module_catalog import PORTFOLIO_KEY
from shared.launcher.module_screen import build_enabled_toggle
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.securities_page import SecuritiesPage
from shared.launcher.trends_page import TrendsPage
from shared.launcher.widgets import (
    build_module_breadcrumb,
    build_module_header,
    make_chip,
    make_paragraph,
    style_frame,
    swap_widget,
)
from shared.ui_theme.theme import Theme

_NAME = "Portfolio"
# Titre de chaque onglet (texte source en français) et sa page. Le premier s'ouvre d'abord.
TABS: dict[str, Callable[[Theme, PortfolioControls], QWidget]] = {
    "Idées": IdeasPage,
    "Tendances": TrendsPage,
    "Actions et ETF": SecuritiesPage,
}


class PortfolioScreen(QWidget):
    """L'état du module, son interrupteur, et une page à la fois."""

    def __init__(
        self, theme: Theme, portfolio: PortfolioControls, on_back: Callable[[], None]
    ) -> None:
        """Construit l'écran, sur son premier onglet.

        Args:
            theme: Thème actif.
            portfolio: Le module.
            on_back: Appelé au clic sur « Modules », dans le fil d'Ariane.
        """
        super().__init__()
        self._theme, self._portfolio = theme, portfolio
        style_frame(self, "ui-portfolio-screen", f"background-color: {theme.bg_app};")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(32, 28, 32, 32)
        self._layout.setSpacing(16)
        self._layout.addWidget(build_module_breadcrumb(theme, _NAME, on_back))
        self._header, self._tabs, self._page = self._build_header(), QWidget(), QWidget()
        self._layout.addWidget(self._header)
        self._layout.addWidget(make_paragraph(tr(DISCLAIMER), theme.slate_600, size=12))
        self._layout.addWidget(self._tabs)
        self._layout.addWidget(self._page)
        self._layout.addStretch(1)
        self._open(next(iter(TABS)))
        portfolio.changed.connect(self._show_header)

    def _open(self, chosen: str) -> None:
        """Montre un onglet. Celui d'avant est détruit : caché, il croirait encore être lu."""
        self._tabs = swap_widget(self._layout, self._tabs, self._build_tabs(chosen))
        page = TABS[chosen](self._theme, self._portfolio)
        self._page = swap_widget(self._layout, self._page, page)

    def _build_tabs(self, chosen: str) -> QWidget:
        tabs = QWidget()
        row = QHBoxLayout(tabs)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for title in TABS:
            tab = make_chip(self._theme, tr(title), title == chosen)
            tab.clicked.connect(lambda _=False, title=title: self._open(title))
            row.addWidget(tab)
        row.addStretch(1)
        return tabs

    def _show_header(self) -> None:
        self._header = swap_widget(self._layout, self._header, self._build_header())

    def _build_header(self) -> QWidget:
        """L'état affiché change seul, quand le module reçoit ses données."""
        return build_module_header(
            self._theme,
            icon_key=PORTFOLIO_KEY,
            name=_NAME,
            status=self._portfolio.status,
            toggle=build_enabled_toggle(self._theme, self._portfolio, lambda: None),
            text=tr("De quoi chercher et étudier, les mêmes informations pour tout le monde."),
        )
