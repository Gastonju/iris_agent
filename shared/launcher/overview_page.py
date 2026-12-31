"""Onglet « Vue d'ensemble » du Portfolio : l'essentiel des autres onglets, à un clic du reste.

Une idée ou une tendance n'y est pas montrée sans son argument contraire, comme partout ailleurs.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from shared.i18n import long_date, tr
from shared.launcher.dashboard import (
    RankedBar,
    make_chart_card,
    make_more_button,
    make_ranked_bars,
    make_row,
)
from shared.launcher.holdings_cards import (
    build_figures,
    build_notes,
    build_path_card,
    build_titles_card,
)
from shared.launcher.holdings_page import summary_notes, why_no_holdings
from shared.launcher.ideas_controls import IdeaItem
from shared.launcher.ideas_page import (
    SHORT_PAST_WARNING,
    doubt_text,
    idea_country,
    make_sources,
    one_line,
    percent,
    why_no_idea,
)
from shared.launcher.module_screen import build_paused_card
from shared.launcher.news_controls import EventItem
from shared.launcher.news_page import EVENT_TEXTS, make_stage_pill, why_no_news
from shared.launcher.press_links import make_headline
from shared.launcher.risk_cards import build_short_gauges
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.securities_page import LONGEST_TEXT
from shared.launcher.trends_page import (
    CURRENCY,
    SHORT_CAVEATS,
    TOPIC_LABELS,
    caveat_text,
    family_text,
    first_of_each_kind,
    gain_or_dash,
    most_unusual_first,
    why_no_trend,
)
from shared.launcher.widgets import (
    make_button,
    make_label,
    make_line,
    make_paragraph,
    make_text_field,
    style_frame,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

# Titres des autres onglets (textes sources en français, à traduire avec `tr()`).
IDEAS, TRENDS, NEWS = "Sociétés à étudier", "Tendances", "Actualité"
ECONOMY, YOUNG, SECURITIES = "Économie", "Jeunes sociétés", "Actions et ETF"
HOLDINGS = "Ton portefeuille"
_EVENTS_SHOWN = 3
_COMPANIES_SHOWN = 3


class OverviewPage(QWidget):
    """Une recherche, ton portefeuille, les idées du moment, ce qui bouge, et l'actualité."""

    def __init__(
        self,
        theme: Theme,
        portfolio: PortfolioControls,
        *,
        on_open: Callable[[str], None],
        on_search: Callable[[str], None],
    ) -> None:
        """Construit la page. Elle se met à jour seule quand le module change.

        Args:
            theme: Thème actif.
            portfolio: Le module.
            on_open: Appelé avec le titre de l'onglet à ouvrir.
            on_search: Appelé avec le texte à chercher.
        """
        super().__init__()
        self._theme, self._portfolio, self._on_open = theme, portfolio, on_open
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(14)
        self._search = self._build_search(on_search)
        self._layout.addWidget(self._search)
        self._body = QWidget()
        self._layout.addWidget(self._body)
        self._show()
        portfolio.changed.connect(self._show)
        portfolio.holdings.changed.connect(self._show)

    def _build_search(self, on_search: Callable[[str], None]) -> QWidget:
        search = QWidget()
        row = QHBoxLayout(search)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        field = make_text_field(self._theme, LONGEST_TEXT)
        field.setPlaceholderText(tr("Cherche une action ou un ETF : son nom, ou son code ISIN"))
        field.returnPressed.connect(lambda: on_search(field.text()))
        row.addWidget(field, 1)
        button = make_button(tr("Chercher"), bg=self._theme.teal, fg=self._theme.white)
        button.clicked.connect(lambda: on_search(field.text()))
        row.addWidget(button)
        return search

    def _show(self) -> None:
        """Remplace tout ce qui est sous la recherche."""
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        is_paused = self._portfolio.status is ModuleStatus.PAUSED
        self._search.setVisible(not is_paused)
        if is_paused:
            text = tr("Iris ne va plus chercher ni sociétés, ni tendances.")
            layout.addWidget(build_paused_card(self._theme, self._portfolio, text))
        else:
            for widget in (*self._holdings(), self._ideas(), self._notices()):
                layout.addWidget(widget)
        self._body = swap_widget(self._layout, self._body, body)

    def _see(self, tab: str) -> QWidget:
        """Bouton qui ouvre l'onglet complet."""
        button = make_more_button(self._theme, tr(tab))
        button.clicked.connect(lambda: self._on_open(tab))
        return button

    def _add_reason(self, layout: QVBoxLayout, reason: tuple[str, str]) -> None:
        """Dit pourquoi il n'y a rien dans une carte."""
        title, text = reason
        layout.addWidget(make_paragraph(title, self._theme.slate_700, bold=True))
        if text:
            layout.addWidget(make_paragraph(text, self._theme.slate_600))

    # ─── Portefeuille ─────────────────────────────────────────────────────────

    def _holdings(self) -> list[QWidget]:
        """Sa valeur, son risque et ce qui bouge. Jamais une idée : elles n'en dépendent pas."""
        theme, holdings = self._theme, self._portfolio.holdings
        why, review = why_no_holdings(self._portfolio), holdings.review
        if why or review is None:
            card, layout = make_chart_card(theme, tr(HOLDINGS), action=self._see(HOLDINGS))
            self._add_reason(layout, why or ("", ""))
            return [card, make_row(self._trends(), self._news())]
        valuation, risk = review.valuation, review.risk
        widgets = [build_figures(theme, review)]
        if notes := summary_notes(holdings, valuation):
            widgets.append(build_notes(theme, notes))
        if not valuation.value:
            return [*widgets, make_row(self._trends(), self._news())]
        titles = build_titles_card(theme, valuation, self._see(HOLDINGS))
        if review.path is None:
            widgets.append(titles)
        else:
            path = build_path_card(theme, valuation, review.path)
            widgets.append(make_row(path, titles, stretches=(3, 2)))
        if risk is None:
            return [*widgets, make_row(self._trends(), self._news())]
        gauges = build_short_gauges(theme, valuation, risk, self._see(HOLDINGS))
        return [*widgets, make_row(gauges, self._trends()), self._news()]

    # ─── Idées ────────────────────────────────────────────────────────────────

    def _ideas(self) -> QWidget:
        theme = self._theme
        card, layout = make_chart_card(theme, tr(IDEAS), action=self._see(IDEAS))
        why = why_no_idea(self._portfolio)
        if why:
            self._add_reason(layout, why)
            return card
        layout.addWidget(make_paragraph(tr(SHORT_PAST_WARNING), theme.amber_dark, size=12))
        shown = self._portfolio.ideas[:_COMPANIES_SHOWN]
        layout.addWidget(make_row(*(self._idea(idea) for idea in shown)))
        others = len(self._portfolio.ideas) - len(shown)
        if others > 0:
            text = tr("Et {n} autres. Les sociétés sont par ordre alphabétique, sans classement.")
            layout.addWidget(make_paragraph(text.format(n=others), theme.slate_500, size=12))
        self._portfolio.mark_seen()
        return card

    def _idea(self, idea: IdeaItem) -> QWidget:
        """Une société en deux chiffres, avec le premier argument contre elle."""
        theme = self._theme
        box = QWidget()
        style_frame(
            box,
            "ui-idea-tile",
            f"background-color: {theme.slate_50}; border: 1px solid {theme.border_card};"
            " border-radius: 10px;",
        )
        layout = QVBoxLayout(box)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        name = f"{one_line(idea.name)} ({idea.ticker})"
        layout.addWidget(make_paragraph(name, theme.slate_900, size=13, bold=True))
        layout.addWidget(make_label(idea_country(idea), color=theme.slate_500, size=11))
        figures = QHBoxLayout()
        for figure, note in (
            (percent(idea.growth, signed=True), tr("ventes sur un an")),
            (percent(idea.fall), tr("depuis son plus haut, au {day}")),
        ):
            column = QVBoxLayout()
            column.setSpacing(0)
            column.addWidget(make_label(figure, color=theme.slate_900, size=20, bold=True))
            text = note.format(day=long_date(idea.price_day))
            column.addWidget(make_paragraph(text, theme.slate_600, size=11))
            column.addStretch(1)
            figures.addLayout(column, 1)
        layout.addLayout(figures)
        layout.addWidget(
            make_paragraph(doubt_text(idea, idea.arguments[0]), theme.amber_dark, size=12)
        )
        layout.addStretch(1)
        layout.addWidget(make_sources(theme, idea, self._portfolio.currency))
        return box

    # ─── Tendances ────────────────────────────────────────────────────────────

    def _trends(self) -> QWidget:
        """Un sujet par famille : celui qui sort le plus de l'ordinaire, en hausse ou en baisse."""
        why, book = why_no_trend(self._portfolio), self._portfolio.trends
        until = (
            ""
            if book is None
            else tr("Cours jusqu'au {day}.").format(day=long_date(book.prices_until))
        )
        card, layout = make_chart_card(
            self._theme, tr("Ce qui bouge depuis un mois"), note=until, action=self._see(TRENDS)
        )
        if why or book is None:
            self._add_reason(layout, why or ("", ""))
            layout.addStretch(1)
            return card
        world = book.world
        bars = [
            RankedBar(
                tr("Fonds Monde"),
                world.month or 0.0,
                gain_or_dash(world.month),
                tr("pour comparer"),
                self._theme.slate_400,
            )
        ]
        for trend in first_of_each_kind(most_unusual_first(book.trends), 1):
            name, month = tr(TOPIC_LABELS[trend.topic]), trend.gains.month
            if trend.kind == CURRENCY:
                name = f"{name} {family_text(trend, self._portfolio.chosen_currency)}"
            caveat = caveat_text(trend.caveats[0], trend, world, SHORT_CAVEATS)
            bars.append(RankedBar(name, month or 0.0, gain_or_dash(month), caveat))
        layout.addWidget(make_ranked_bars(self._theme, bars, is_signed=True))
        layout.addStretch(1)
        return card

    # ─── Actualité ────────────────────────────────────────────────────────────

    def _news(self) -> QWidget:
        """Les événements dont on parle le plus. Leurs suites possibles sont dans l'onglet."""
        card, layout = make_chart_card(self._theme, tr("Dans l'actualité"), action=self._see(NEWS))
        why, book = why_no_news(self._portfolio), self._portfolio.news
        if why or book is None:
            self._add_reason(layout, why or ("", ""))
            layout.addStretch(1)
            return card
        for event in book.events[:_EVENTS_SHOWN]:
            layout.addWidget(make_line(self._theme))
            self._add_event(layout, event)
        if not book.events:
            text = tr("Aucun des événements suivis ne revient dans la presse cette semaine.")
            layout.addWidget(make_paragraph(text, self._theme.slate_600))
        layout.addStretch(1)
        return card

    def _add_event(self, layout: QVBoxLayout, event: EventItem) -> None:
        theme = self._theme
        top = QHBoxLayout()
        top.setSpacing(8)
        name = tr(EVENT_TEXTS[event.event][0])
        top.addWidget(make_label(name, color=theme.slate_900, size=14, bold=True))
        top.addWidget(make_stage_pill(theme, event.stage))
        top.addStretch(1)
        layout.addLayout(top)
        layout.addWidget(make_headline(theme, event.headlines[0]))

    def _notices(self) -> QWidget:
        """Mentions des fournisseurs, mot pour mot, une seule fois chacune."""
        portfolio = self._portfolio
        every = dict.fromkeys(
            (
                *portfolio.notices,
                *portfolio.trend_notices,
                *portfolio.news_notices,
                *portfolio.holdings.notices,
            )
        )
        return make_paragraph("\n".join(every), self._theme.slate_500, size=10)
