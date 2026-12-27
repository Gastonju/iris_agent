"""Onglet « Vue d'ensemble » du Portfolio : l'essentiel des autres onglets, à un clic du reste.

Une idée ou une tendance n'y est pas montrée sans son argument contraire, comme partout ailleurs.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from shared.i18n import long_date, tr
from shared.launcher.holdings_page import make_light_pill, summary_notes, why_no_holdings
from shared.launcher.ideas_controls import IdeaItem
from shared.launcher.ideas_page import (
    SHORT_PAST_WARNING,
    doubt_text,
    idea_country,
    make_sources,
    money,
    one_line,
    percent,
    why_no_idea,
)
from shared.launcher.module_screen import build_paused_card
from shared.launcher.news_controls import EventItem
from shared.launcher.news_page import EVENT_TEXTS, make_stage_pill, why_no_news
from shared.launcher.press_links import make_headline
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.securities_page import LONGEST_TEXT
from shared.launcher.trends_controls import GainsItem, TrendItem
from shared.launcher.trends_page import (
    TOPIC_LABELS,
    caveat_text,
    family_text,
    first_of_each_kind,
    gain_or_dash,
    most_unusual_first,
    why_no_trend,
)
from shared.launcher.widgets import (
    Card,
    fill_card,
    make_button,
    make_label,
    make_line,
    make_paragraph,
    make_text_field,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

# Titres des autres onglets (textes sources en français, à traduire avec `tr()`).
IDEAS, TRENDS, NEWS = "Sociétés à étudier", "Tendances", "Actualité"
ECONOMY, YOUNG, SECURITIES = "Économie", "Jeunes sociétés", "Actions et ETF"
HOLDINGS = "Ton portefeuille"
_IDEAS_SHARE, _TRENDS_SHARE = 3, 2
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
            layout.addWidget(self._holdings())
            columns = QHBoxLayout()
            columns.setSpacing(14)
            columns.addWidget(self._ideas(), _IDEAS_SHARE)
            columns.addWidget(self._trends(), _TRENDS_SHARE)
            layout.addLayout(columns)
            layout.addWidget(self._news())
            layout.addWidget(self._notices())
        self._body = swap_widget(self._layout, self._body, body)

    def _card(self, title: str, tab: str) -> tuple[Card, QVBoxLayout]:
        """Carte avec son titre, et le bouton qui ouvre l'onglet complet."""
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        top = QHBoxLayout()
        top.addWidget(make_paragraph(title, theme.slate_900, size=15, bold=True), 1)
        see = make_button(
            tr("Tout voir"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        see.setAccessibleName(f"{see.text()} : {tr(tab)}")
        see.clicked.connect(lambda: self._on_open(tab))
        top.addWidget(see, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)
        return card, layout

    def _add_reason(self, layout: QVBoxLayout, reason: tuple[str, str]) -> None:
        """Dit pourquoi il n'y a rien dans une carte."""
        title, text = reason
        layout.addWidget(make_paragraph(title, self._theme.slate_700, bold=True))
        if text:
            layout.addWidget(make_paragraph(text, self._theme.slate_600))

    # ─── Portefeuille ─────────────────────────────────────────────────────────

    def _holdings(self) -> QWidget:
        """Sa valeur et ses voyants. Jamais une idée : elles n'en dépendent pas."""
        theme, holdings = self._theme, self._portfolio.holdings
        card, layout = self._card(tr(HOLDINGS), HOLDINGS)
        why, review = why_no_holdings(self._portfolio), holdings.review
        if why or review is None:
            self._add_reason(layout, why or ("", ""))
            return card
        valuation, row = review.valuation, QHBoxLayout()
        row.setSpacing(12)
        value = money(valuation.value, valuation.currency, 0)
        row.addWidget(make_label(value, color=theme.slate_900, size=20, bold=True))
        if valuation.cost:
            gain = tr("{gain} depuis tes achats").format(
                gain=money(valuation.gain, valuation.currency, 0, signed=True)
            )
            row.addWidget(make_label(gain, color=theme.slate_600, size=13))
        row.addStretch(1)
        if review.risk is not None:
            for name, light in (
                (tr("Poids des sociétés"), review.risk.concentration),
                (tr("Diversification"), review.risk.diversification),
                (tr("Mouvements"), review.risk.movement),
            ):
                row.addWidget(make_light_pill(theme, str(light), name))
        layout.addLayout(row)
        for note in summary_notes(valuation):
            layout.addWidget(make_paragraph(note, theme.amber_dark, size=12))
        return card

    # ─── Idées ────────────────────────────────────────────────────────────────

    def _ideas(self) -> QWidget:
        card, layout = self._card(tr(IDEAS), IDEAS)
        why = why_no_idea(self._portfolio)
        if why:
            self._add_reason(layout, why)
        else:
            warning = tr(SHORT_PAST_WARNING)
            layout.addWidget(make_paragraph(warning, self._theme.amber_dark, size=12))
            for idea in self._portfolio.ideas[:_COMPANIES_SHOWN]:
                layout.addWidget(make_line(self._theme))
                self._add_idea(layout, idea)
            others = len(self._portfolio.ideas) - _COMPANIES_SHOWN
            if others > 0:
                text = tr(
                    "Et {n} autres. Les sociétés sont par ordre alphabétique, sans classement."
                )
                more = make_paragraph(text.format(n=others), self._theme.slate_500, size=12)
                layout.addWidget(more)
            self._portfolio.mark_seen()
        layout.addStretch(1)
        return card

    def _add_idea(self, layout: QVBoxLayout, idea: IdeaItem) -> None:
        theme = self._theme
        name = f"{one_line(idea.name)} ({idea.ticker}), {idea_country(idea)}"
        figures = tr(
            "Ventes : {growth} sur un an.\nAction : {fall} depuis son plus haut, au {day}."
        )
        block = QVBoxLayout()
        block.setSpacing(4)
        block.addWidget(make_paragraph(name, theme.slate_900, size=14, bold=True))
        block.addWidget(
            make_paragraph(
                figures.format(
                    growth=percent(idea.growth, signed=True),
                    fall=percent(idea.fall),
                    day=long_date(idea.price_day),
                ),
                theme.slate_700,
            )
        )
        block.addWidget(make_paragraph(doubt_text(idea.arguments[0]), theme.amber_dark, size=12))
        block.addWidget(make_sources(theme, idea, self._portfolio.currency))
        layout.addLayout(block)

    # ─── Tendances ────────────────────────────────────────────────────────────

    def _trends(self) -> QWidget:
        """Un sujet par famille : celui qui sort le plus de l'ordinaire, en hausse ou en baisse."""
        card, layout = self._card(tr("Ce qui bouge depuis un mois"), TRENDS)
        why, book = why_no_trend(self._portfolio), self._portfolio.trends
        if why or book is None:
            self._add_reason(layout, why or ("", ""))
        else:
            layout.addWidget(make_line(self._theme))
            reference = tr("Pour comparer : le fonds Monde")
            layout.addLayout(self._figure_row(reference, "", book.world))
            for trend in first_of_each_kind(most_unusual_first(book.trends), 1):
                layout.addWidget(make_line(self._theme))
                self._add_trend(layout, trend, book.world)
            day = tr("Cours jusqu'au {day}.").format(day=long_date(book.prices_until))
            layout.addWidget(make_paragraph(day, self._theme.slate_500, size=11))
        layout.addStretch(1)
        return card

    def _figure_row(self, name: str, family: str, gains: GainsItem) -> QHBoxLayout:
        theme = self._theme
        row = QHBoxLayout()
        row.setSpacing(8)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        color = theme.slate_900 if family else theme.slate_600
        texts.addWidget(make_paragraph(name, color, bold=True))
        if family:
            texts.addWidget(make_label(family, color=theme.slate_500, size=11))
        row.addLayout(texts, 1)
        figure = make_label(gain_or_dash(gains.month), color=theme.slate_900, size=14, bold=True)
        row.addWidget(figure, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _add_trend(self, layout: QVBoxLayout, trend: TrendItem, world: GainsItem) -> None:
        block = QVBoxLayout()
        block.setSpacing(4)
        family = family_text(trend, self._portfolio.chosen_currency)
        block.addLayout(self._figure_row(tr(TOPIC_LABELS[trend.topic]), family, trend.gains))
        strongest = caveat_text(trend.caveats[0], trend, world)
        block.addWidget(make_paragraph(strongest, self._theme.amber_dark, size=12))
        layout.addLayout(block)

    # ─── Actualité ────────────────────────────────────────────────────────────

    def _news(self) -> QWidget:
        """Les événements dont on parle le plus. Leurs suites possibles sont dans l'onglet."""
        card, layout = self._card(tr("Dans l'actualité"), NEWS)
        why, book = why_no_news(self._portfolio), self._portfolio.news
        if why or book is None:
            self._add_reason(layout, why or ("", ""))
            return card
        for event in book.events[:_EVENTS_SHOWN]:
            layout.addWidget(make_line(self._theme))
            self._add_event(layout, event)
        if not book.events:
            text = tr("Aucun des événements suivis ne revient dans la presse cette semaine.")
            layout.addWidget(make_paragraph(text, self._theme.slate_600))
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
