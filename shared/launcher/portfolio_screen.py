"""Écran du module Portfolio : tout ce qu'il montre, rangé en onglets.

Ces pages ne sont pas dans la barre latérale : elles s'ouvrent depuis « Modules » ou depuis la tuile
de l'Accueil, comme celles des autres modules.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.i18n import tr
from shared.launcher.company_page import CompanyPage
from shared.launcher.economy_page import EconomyPage
from shared.launcher.fit_row import FitRow
from shared.launcher.holdings_page import DISCLAIMER as HOLDINGS_DISCLAIMER
from shared.launcher.holdings_page import HoldingsPage
from shared.launcher.ideas_page import CURRENCY_LABELS, DISCLAIMER, IdeasPage
from shared.launcher.module_catalog import PORTFOLIO_KEY
from shared.launcher.module_screen import build_enabled_toggle
from shared.launcher.news_page import NewsPage
from shared.launcher.overview_page import (
    ECONOMY,
    HOLDINGS,
    IDEAS,
    NEWS,
    SECURITIES,
    TRENDS,
    YOUNG,
    OverviewPage,
)
from shared.launcher.plugins_page import PluginsPage
from shared.launcher.price_page import FUND, PricePage, Title
from shared.launcher.securities_controls import PortfolioControls, SecurityItem
from shared.launcher.securities_page import SecuritiesPage
from shared.launcher.trends_page import TrendsPage
from shared.launcher.widgets import (
    build_module_breadcrumb,
    make_button,
    make_choice_button,
    make_icon_badge,
    make_label,
    make_line,
    make_paragraph,
    make_status_pill,
    scroll_area_of,
    style_frame,
    swap_widget,
)
from shared.launcher.young_page import YoungPage
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_NAME = "Portfolio"
_TAB_GAP_PX = 20
_OVERVIEW = "Vue d'ensemble"
UPDATE_NOTICE = (
    "Les nouvelles données sont écrites pour une version plus récente d'Iris. Mets Iris à jour : "
    "celles affichées ici ne changeront plus."
)
# Titre de chaque onglet (texte source en français). Le premier s'ouvre d'abord.
TABS = (_OVERVIEW, HOLDINGS, IDEAS, TRENDS, NEWS, ECONOMY, YOUNG, SECURITIES)


class PortfolioScreen(QWidget):
    """L'état du module, ses deux réglages, et une page à la fois."""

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
        self._layout.setContentsMargins(32, 20, 32, 32)
        self._layout.setSpacing(10)
        self._layout.addWidget(build_module_breadcrumb(theme, _NAME, on_back))
        self._header, self._tabs, self._page = self._build_header(), QWidget(), QWidget()
        self._layout.addWidget(self._header)
        self._update_notice = make_paragraph(tr(UPDATE_NOTICE), theme.amber_dark)
        self._update_notice.setVisible(portfolio.needs_update)
        self._layout.addWidget(self._update_notice)
        self._layout.addWidget(self._tabs)
        self._disclaimer = make_paragraph("", theme.slate_500, size=11)
        self._layout.addWidget(self._disclaimer)
        self._layout.addWidget(self._page)
        self._layout.addStretch(1)
        # Où en était la page quittée pour une fiche, en pixels.
        self._left_at = 0
        self._open(_OVERVIEW)
        portfolio.changed.connect(self._show_header)

    def _open(self, chosen: str, searched: str = "") -> None:
        """Montre un onglet. Celui d'avant est détruit : caché, il croirait encore être lu.

        Args:
            chosen: Son titre, parmi `TABS`.
            searched: Recherche tapée dans la vue d'ensemble, pour l'onglet des titres.
        """
        self._tabs = swap_widget(self._layout, self._tabs, self._build_tabs(chosen))
        self._disclaimer.setText(tr(HOLDINGS_DISCLAIMER if chosen == HOLDINGS else DISCLAIMER))
        self._show_page(self._build_page(chosen, searched))

    def _show_page(self, page: QWidget) -> None:
        """Met une page à la place de l'autre, et la montre depuis le haut."""
        self._page = swap_widget(self._layout, self._page, page)
        if (area := scroll_area_of(self)) is not None:
            area.verticalScrollBar().setValue(0)

    def _way_back(self, origin: str, searched: str) -> Callable[[], None]:
        """De quoi revenir à l'onglet quitté pour une fiche, là où la personne en était."""
        area = scroll_area_of(self)
        if area is not None and not isinstance(self._page, CompanyPage | PricePage):
            self._left_at = area.verticalScrollBar().value()

        def go_back() -> None:
            self._open(origin, searched)
            if area is not None:
                # Au tour de boucle suivant : la page n'a pas encore sa hauteur.
                bar, value = area.verticalScrollBar(), self._left_at
                QTimer.singleShot(0, bar, lambda: bar.setValue(value))

        return go_back

    def _open_plugins(self) -> None:
        """Montre les plug-ins. Aucun onglet n'est alors choisi : chacun ramène à sa page."""
        self._tabs = swap_widget(self._layout, self._tabs, self._build_tabs(""))
        self._show_page(PluginsPage(self._theme, self._portfolio.plugins))

    def _open_company(self, code: str, origin: str, searched: str = "") -> None:
        """Montre les comptes d'une société, à la place de la page d'où ils sont demandés.

        Args:
            code: La société.
            origin: Onglet où revenir.
            searched: Recherche à y retrouver.
        """
        share = self._find_share(code)

        def see_prices() -> None:
            if share is not None:
                self._open_title(share, origin, searched)

        page = CompanyPage(
            self._theme,
            self._portfolio.companies,
            code,
            on_back=self._way_back(origin, searched),
            on_prices=see_prices if share else None,
            plugins=self._portfolio.plugins,
            holdings=self._portfolio.holdings,
        )
        self._show_page(page)

    def _open_title(self, title: Title, origin: str, searched: str = "") -> None:
        """Montre le cours d'un titre et son risque.

        Args:
            title: Le titre.
            origin: Onglet où revenir.
            searched: Recherche à y retrouver.
        """
        page = PricePage(
            self._theme,
            self._portfolio,
            title,
            on_back=self._way_back(origin, searched),
            on_company=lambda: self._open_company(title.isin, origin, searched),
        )
        self._show_page(page)

    def _find_share(self, code: str) -> Title | None:
        """L'action de ce code, si Iris suit son cours. Un numéro de la SEC n'en désigne aucune."""
        if not self._portfolio.price_sheets.knows(code):
            return None
        found = self._portfolio.securities.find(code).securities
        return next((_title_of(known) for known in found if known.isin == code), None)

    def _build_page(self, chosen: str, searched: str) -> QWidget:
        if chosen == HOLDINGS:
            return HoldingsPage(
                self._theme,
                self._portfolio,
                on_title=lambda line: self._open_title(
                    Title(line.isin, line.name, line.kind), HOLDINGS
                ),
            )
        if chosen == IDEAS:
            return IdeasPage(
                self._theme,
                self._portfolio,
                on_company=lambda code: self._open_company(code, IDEAS),
            )
        if chosen == TRENDS:
            return TrendsPage(
                self._theme,
                self._portfolio,
                on_product=lambda isin, name: self._open_title(Title(isin, name, FUND), TRENDS),
            )
        if chosen == NEWS:
            return NewsPage(self._theme, self._portfolio)
        if chosen == ECONOMY:
            return EconomyPage(self._theme, self._portfolio)
        if chosen == YOUNG:
            return YoungPage(
                self._theme,
                self._portfolio,
                on_company=lambda code: self._open_company(code, YOUNG),
            )
        if chosen == SECURITIES:
            return SecuritiesPage(
                self._theme,
                self._portfolio,
                searched,
                on_company=lambda code, text: self._open_company(code, SECURITIES, text),
                on_title=lambda known, text: self._open_title(_title_of(known), SECURITIES, text),
            )
        return OverviewPage(
            self._theme,
            self._portfolio,
            on_open=self._open,
            on_search=lambda text: self._open(SECURITIES, text),
        )

    def _build_tabs(self, chosen: str) -> QWidget:
        tabs = QWidget()
        layout = QVBoxLayout(tabs)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        # Sur deux lignes quand la fenêtre est étroite.
        row = FitRow(_TAB_GAP_PX, [0] * len(TABS), line_gap=0)
        for title in TABS:
            tab = _make_tab(self._theme, tr(title), title == chosen)
            tab.clicked.connect(lambda _=False, title=title: self._open(title))
            row.addWidget(tab)
        layout.addLayout(row)
        layout.addWidget(make_line(self._theme))
        return tabs

    def _show_header(self) -> None:
        self._header = swap_widget(self._layout, self._header, self._build_header())
        self._update_notice.setVisible(self._portfolio.needs_update)

    def _build_header(self) -> QWidget:
        """Nom, état et réglages sur une ligne. L'état change seul, quand les données arrivent."""
        theme, portfolio = self._theme, self._portfolio
        header = QWidget()
        row = QHBoxLayout(header)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        row.addWidget(
            make_icon_badge(
                PORTFOLIO_KEY,
                accent=theme.teal,
                tint=theme.teal_tint_active,
                box_size=34,
                icon_size=18,
            )
        )
        row.addWidget(make_label(_NAME, color=theme.slate_900, size=20, bold=True))
        row.addWidget(make_status_pill(theme, portfolio.status))
        row.addStretch(1)
        plugins = make_button(
            tr("Plug-ins"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        plugins.setToolTip(tr("Relier Claude, ajouter une méthode ou une source de données"))
        plugins.clicked.connect(lambda: self._open_plugins())
        row.addWidget(plugins)
        row.addSpacing(8)
        if portfolio.status is not ModuleStatus.PAUSED:
            choice = make_choice_button(
                theme,
                {str(code): tr(CURRENCY_LABELS[code]) for code in portfolio.currencies},
                portfolio.chosen_currency,
                portfolio.choose_currency,
            )
            choice.setToolTip(
                tr("Devise des cours, des sociétés, des tendances et du portefeuille")
            )
            choice.setAccessibleName(tr("Devise"))
            row.addWidget(choice)
            row.addSpacing(8)
        toggle = build_enabled_toggle(theme, portfolio, lambda: None)
        toggle.setToolTip(tr("Module activé"))
        row.addWidget(toggle)
        return header


def _title_of(known: SecurityItem) -> Title:
    return Title(known.isin, known.name, known.kind, known.income)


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
