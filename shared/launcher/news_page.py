"""Onglet « Actualité » du Portfolio : les événements en cours, et les sujets dont on parle.

Trois choses y restent séparées : ce que la presse rapporte, ce qu'on peut en supposer, et ce que
les prix ont vraiment fait. Un sujet dont on parle n'est pas un sujet qui rapporte.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from shared.i18n import long_date, tr
from shared.launcher.charts import Bar
from shared.launcher.dashboard import (
    Figure,
    make_chart_card,
    make_figure_card,
    make_row,
    make_section,
)
from shared.launcher.ideas_page import number
from shared.launcher.module_screen import build_paused_card
from shared.launcher.news_controls import (
    AttentionItem,
    EffectItem,
    EventItem,
    HeadlineItem,
    NewsBookItem,
)
from shared.launcher.press_links import make_headline
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.trends_page import TOPIC_LABELS, gain_or_dash
from shared.launcher.widgets import (
    Card,
    HourlyBars,
    build_message_card,
    fill_card,
    make_button,
    make_label,
    make_line,
    make_paragraph,
    make_pill,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_SHOWN_FIRST = 8
_BARS_PX, _BARS_HEIGHT_PX, _BAR_GAP_PX = 104, 30, 3.0
_FIGURE_PX, _COLUMN_GAP_PX = 74, 12
# Assez pour « Fermer » et « Articles », dans les deux langues : les colonnes restent alignées.
_MORE_PX = 84
_EFFECT_PX = 150
# La presse n'est comptée que sur un an : un événement plus vieux n'a pas de vrai début.
_ONE_YEAR = timedelta(days=350)

# Textes sources en français, à traduire avec `tr()`.
STAGE_LABELS = {
    "emerging": "On commence à en parler",
    "accelerating": "On en parle de plus en plus",
    "overheated": "Emballement",
    "mainstream": "Tout le monde en parle",
    "steady": "Comme d'habitude",
    "declining": "On en parle moins",
}
STAGE_TEXTS = {
    "emerging": (
        "Encore peu de titres, mais deux fois plus que d'habitude. Cela peut retomber aussi vite."
    ),
    "accelerating": (
        "Deux fois plus de titres que d'habitude. Cela ne dit pas si le sujet rapporte."
    ),
    "overheated": (
        "On n'en a jamais autant parlé cette année, et le prix a déjà beaucoup monté : le risque "
        "d'acheter trop cher est grand."
    ),
    "mainstream": (
        "Beaucoup de titres, comme d'habitude : ce que tout le monde sait est sans doute déjà dans "
        "le prix."
    ),
    "steady": "Ni plus ni moins de titres que d'habitude.",
    "declining": "Deux fois moins de titres que d'habitude : l'attention est partie ailleurs.",
}
VERDICT_LABELS = {
    "as_expected": "Comme prévu",
    "opposite": "À l'inverse",
    "leans_expected": "Plutôt comme prévu",
    "leans_opposite": "Plutôt à l'inverse",
    "unclear": "Pas net",
}
# Pour chaque événement : son nom, le mécanisme, et ce qui rendrait la suite fausse.
EVENT_TEXTS = {
    "oil_route": (
        "Attaques sur la route du pétrole",
        "Une grande partie du pétrole et du gaz du monde passe par le détroit d'Ormuz. Si les "
        "bateaux y passent moins, il en arrive moins, et les pays qui l'achètent paient plus cher.",
        "Les bateaux repassent normalement, ou d'autres pays produisent assez pour compenser.",
    ),
    "ai_spending": (
        "Dépenses géantes dans l'intelligence artificielle",
        "Les géants d'Internet achètent des puces et construisent des centres de calcul, qui "
        "demandent beaucoup d'électricité et de cuivre.",
        "Un de ces géants réduit ses achats, ou ces dépenses ne rapportent pas assez.",
    ),
    "rate_cuts": (
        "Baisse des taux d'intérêt",
        "Emprunter coûte moins cher. Les obligations déjà émises valent plus, et les banques "
        "gagnent moins sur leurs prêts.",
        "Les prix à la consommation repartent, et les banques centrales arrêtent de baisser.",
    ),
    "rate_hikes": (
        "Hausse des taux d'intérêt",
        "Emprunter coûte plus cher. Les obligations déjà émises valent moins, et les secteurs qui "
        "empruntent beaucoup souffrent.",
        "Les prix à la consommation se calment, et les banques centrales arrêtent de monter.",
    ),
    "trade_war": (
        "Guerre commerciale",
        "Les droits de douane rendent les ventes à l'étranger plus chères. Les pays et les "
        "secteurs qui exportent beaucoup sont les plus exposés.",
        "Un accord supprime ces droits de douane.",
    ),
    "chip_curbs": (
        "Limites sur la vente de puces",
        "Des pays interdisent de vendre leurs meilleures puces à d'autres. Les fabricants perdent "
        "des clients, et la Chine peut répondre en limitant ses terres rares.",
        "Les interdictions sont levées, ou contournées.",
    ),
    "rearmament": (
        "Réarmement",
        "Des pays augmentent leur budget militaire. Les fabricants reçoivent plus de commandes, et "
        "les États empruntent davantage.",
        "Un accord de paix, ou des budgets votés plus petits que prévu.",
    ),
}
# Du plus inhabituel au plus ordinaire.
_RISING = ("overheated", "accelerating", "emerging")
_STAGE_ORDER = ("overheated", "accelerating", "emerging", "declining", "mainstream", "steady")


def why_no_news(portfolio: PortfolioControls) -> tuple[str, str] | None:
    """Pourquoi rien n'est dit de la presse : un titre et une phrase, `None` s'il y en a.

    Args:
        portfolio: Le module, allumé.
    """
    if portfolio.news is not None:
        return None
    if portfolio.status is ModuleStatus.STARTING:
        return tr("Iris va chercher l'actualité…"), ""
    if portfolio.trends is not None and not portfolio.are_trends_outdated:
        # Le reste est bien arrivé : ce n'est pas la connexion de la personne.
        return tr("Pas d'actualité récente"), tr(
            "La source qui relève la presse est en panne. Ton ordinateur n'y est pour rien : "
            "l'actualité reviendra toute seule."
        )
    return tr("Pas d'actualité récente"), tr(
        "Iris n'a rien reçu ces derniers jours. Il réessaiera tout seul dans quelques heures, si "
        "ton ordinateur est connecté à Internet."
    )


def most_unusual_attention(attention: Sequence[AttentionItem]) -> list[AttentionItem]:
    """Range les sujets : ceux dont on parle autrement que d'habitude en premier."""
    return sorted(attention, key=lambda item: (_STAGE_ORDER.index(item.stage), -item.share))


def make_stage_pill(theme: Theme, stage: str) -> QWidget:
    """Étiquette qui dit où en est l'attention.

    Args:
        theme: Thème actif.
        stage: Parmi `STAGE_LABELS`.
    """
    color = theme.amber_dark if stage == "overheated" else theme.slate_600
    tint = theme.amber_surface if stage == "overheated" else theme.slate_100
    return make_pill(tr(STAGE_LABELS[stage]), fg=color, bg=tint, size=11)


def since_text(event: EventItem, book: NewsBookItem) -> str:
    """Depuis quand la presse en parle, sans inventer un début plus vieux que ce qui est lu."""
    if book.read_until - event.since > _ONE_YEAR:
        return tr("depuis un an au moins")
    return tr("depuis le {day}").format(day=long_date(event.since))


def attention_text(item: AttentionItem) -> str:
    """Part d'un sujet dans la presse, comparée à d'habitude."""
    return tr("{share} titres sur 1 000 ce mois-ci, contre {usual} d'habitude.").format(
        share=number(item.share, 1), usual=number(item.usual_share, 1)
    )


class NewsPage(QWidget):
    """Les événements en cours, puis les sujets suivis dans la presse."""

    def __init__(self, theme: Theme, portfolio: PortfolioControls) -> None:
        """Construit la page. Elle se met à jour seule quand le module change.

        Args:
            theme: Thème actif.
            portfolio: Le module.
        """
        super().__init__()
        self._theme, self._portfolio = theme, portfolio
        self._shows_all = False
        self._opened: set[str] = set()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._body = QWidget()
        self._layout.addWidget(self._body)
        self._show()
        portfolio.changed.connect(self._show)

    def _show(self) -> None:
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        for widget in self._content():
            layout.addWidget(widget)
        self._body = swap_widget(self._layout, self._body, body)

    def _content(self) -> list[QWidget]:
        if self._portfolio.status is ModuleStatus.PAUSED:
            text = tr("Iris ne va plus chercher l'actualité.")
            return [build_paused_card(self._theme, self._portfolio, text)]
        why, book = why_no_news(self._portfolio), self._portfolio.news
        if why or book is None:
            return [build_message_card(self._theme, *(why or ("", "")))]
        return [
            self._figures(book),
            make_section(self._theme, "article", tr("Événements en cours")),
            *self._events(book),
            make_section(self._theme, "chart", tr("Les sujets dont on parle")),
            self._subjects(book),
            self._small_print(book),
        ]

    def _figures(self, book: NewsBookItem) -> QWidget:
        """Ce qui a été lu, et ce qui en ressort."""
        rising = sum(item.stage in _RISING for item in book.attention)
        figures = (
            Figure(
                tr("Événements en cours"),
                str(len(book.events)),
                tr("sur {n} suivis").format(n=len(EVENT_TEXTS)),
                info=tr(
                    "Iris sépare ce que la presse rapporte, ce qu'on peut en supposer, et ce que "
                    "les prix ont vraiment fait."
                ),
            ),
            Figure(
                tr("Sujets en hausse"),
                str(rising),
                tr("sur {n} suivis").format(n=len(book.attention)),
            ),
            Figure(
                tr("Titres lus"),
                number(book.titles, 0),
                tr("jusqu'au {day}").format(day=long_date(book.read_until)),
            ),
            Figure(tr("Sites lus"), number(book.sites, 0), tr("du monde entier")),
        )
        cards = [
            make_figure_card(self._theme, figure, is_strong=index == 0)
            for index, figure in enumerate(figures)
        ]
        return make_row(*cards)

    def _more(self, key: str, closed: str, name: str) -> QWidget:
        """Bouton qui ouvre ou ferme un détail."""
        theme = self._theme
        text = tr("Fermer") if key in self._opened else closed
        more = make_button(text, bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
        more.setFixedWidth(_MORE_PX)
        more.setAccessibleName(f"{text} : {name}")
        more.clicked.connect(lambda: self._toggle(key))
        return more

    def _toggle(self, key: str) -> None:
        self._opened ^= {key}
        self._show()

    # ─── Événements ───────────────────────────────────────────────────────────

    def _events(self, book: NewsBookItem) -> list[QWidget]:
        if not book.events:
            text = tr("Aucun des événements suivis ne revient dans la presse cette semaine.")
            return [build_message_card(self._theme, tr("Rien de net"), text)]
        rows: list[QWidget] = []
        largest = max(event.sites for event in book.events)
        for start in range(0, len(book.events), 2):
            pair = book.events[start : start + 2]
            cards = [self._event_card(event, book, largest) for event in pair]
            # Seule sur sa ligne, une carte garde sa largeur.
            rows.append(make_row(*cards, *([QWidget()] if len(cards) == 1 else ())))
            rows += [self._event_detail(event) for event in pair if event.event in self._opened]
        return rows

    def _event_card(self, event: EventItem, book: NewsBookItem, largest: int) -> QWidget:
        """L'événement en un coup d'œil : combien de sites en parlent, et un article."""
        theme, name = self._theme, tr(EVENT_TEXTS[event.event][0])
        card, layout = make_chart_card(
            theme, name, action=self._more(event.event, tr("Détail"), name)
        )
        count = QHBoxLayout()
        count.setSpacing(8)
        sites = make_label(number(event.sites, 0), color=theme.slate_900, size=22, bold=True)
        count.addWidget(sites)
        reported = tr("sites cette semaine, {since}").format(since=since_text(event, book))
        count.addWidget(make_paragraph(reported, theme.slate_600, size=12), 1)
        layout.addLayout(count)
        layout.addWidget(Bar(theme, event.sites, largest, theme.chart[0]))
        layout.addWidget(make_stage_pill(theme, event.stage), 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(make_headline(theme, event.headlines[0]))
        layout.addStretch(1)
        return card

    def _event_detail(self, event: EventItem) -> QWidget:
        """Ce que la presse dit, ce qu'on suppose, et ce que les prix ont fait."""
        theme = self._theme
        name, mechanism, falsified_by = EVENT_TEXTS[event.event]
        card, layout = make_chart_card(theme, tr(name))
        self._add_block(layout, tr("Ce que la presse rapporte"))
        for headline in event.headlines:
            layout.addWidget(make_headline(theme, headline))
        self._add_block(layout, tr("Ce qu'on peut en supposer"))
        layout.addWidget(make_paragraph(tr(mechanism), theme.slate_900))
        self._add_block(layout, tr("Ce que les prix ont fait depuis"))
        layout.addLayout(self._effects(event.effects))
        note = tr(
            "« Comme prévu » ou « À l'inverse » : le mouvement dépasse nettement ce que ce prix "
            "fait d'habitude, une fois retiré celui de toute la bourse. « Plutôt » : le hasard en "
            "fait autant une fois sur trois. Même « Comme prévu » ne prouve pas que l'événement en "
            "est la cause. Dans une autre devise, le résultat peut changer : le cours de la devise "
            "compte aussi."
        )
        layout.addWidget(make_paragraph(note, theme.slate_500, size=11))
        self._add_block(layout, tr("Ce qui rendrait ces suppositions fausses"))
        layout.addWidget(make_paragraph(tr(falsified_by), theme.slate_900))
        return card

    def _add_block(self, layout: QVBoxLayout, title: str) -> None:
        layout.addSpacing(6)
        layout.addWidget(make_label(title, color=self._theme.slate_500, size=12, bold=True))

    def _effects(self, effects: Sequence[EffectItem]) -> QGridLayout:
        """Gagnants attendus d'abord, puis perdants, chacun avec ce que son prix a fait."""
        theme = self._theme
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(0, 1)
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        titles = ("", tr("Attendu"), "", tr("Prix"), tr("Fonds Monde"), "")
        for column, title in enumerate(titles):
            grid.addWidget(make_label(title, color=theme.slate_500, size=11), 0, column, right)
        moves = [effect.moves.get(self._portfolio.chosen_currency) for effect in effects]
        largest = max((abs(move.gain or 0.0) for move in moves if move), default=0.0)
        for row, effect in enumerate(sorted(effects, key=lambda item: not item.rises), start=1):
            name = make_label(tr(TOPIC_LABELS[effect.topic]), color=theme.slate_900, size=13)
            grid.addWidget(name, row, 0)
            expected = tr("hausse") if effect.rises else tr("baisse")
            grid.addWidget(make_label(expected, color=theme.slate_600), row, 1, right)
            move = effect.moves.get(self._portfolio.chosen_currency)
            if move is None:
                missing = make_label(tr("pas mesurable"), color=theme.slate_500)
                grid.addWidget(missing, row, 2, 1, 4, right)
                continue
            value = move.gain or 0.0
            color = theme.chart[3 if value < 0 else 0]
            bar = Bar(theme, value, largest, color, is_signed=True, has_track=False)
            bar.setFixedWidth(_EFFECT_PX)
            grid.addWidget(bar, row, 2)
            gain = make_label(gain_or_dash(move.gain), color=theme.slate_900, size=13, bold=True)
            grid.addWidget(gain, row, 3, right)
            grid.addWidget(
                make_label(gain_or_dash(move.world), color=theme.slate_600), row, 4, right
            )
            grid.addWidget(self._verdict(move.verdict), row, 5, right)
        return grid

    def _verdict(self, verdict: str) -> QLabel:
        theme = self._theme
        colors = {"as_expected": theme.green_dark, "opposite": theme.red}
        color = colors.get(verdict, theme.slate_500)
        return make_label(tr(VERDICT_LABELS[verdict]), color=color, bold=verdict in colors)

    # ─── Sujets ───────────────────────────────────────────────────────────────

    def _subjects(self, book: NewsBookItem) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        caution = tr("Un sujet dont on parle n'est pas un sujet qui rapporte.")
        layout.addWidget(make_paragraph(caution, theme.slate_600, size=12))
        titles = QHBoxLayout()
        titles.setSpacing(_COLUMN_GAP_PX)
        titles.addStretch(1)
        for text, width in ((tr("Titres, sur un an"), _BARS_PX), (tr("Prix, 1 an"), _FIGURE_PX)):
            title = make_label(text, color=theme.slate_500, size=11)
            title.setFixedWidth(width)
            title.setAlignment(Qt.AlignmentFlag.AlignRight)
            titles.addWidget(title)
        titles.addSpacing(_MORE_PX + _COLUMN_GAP_PX)
        layout.addLayout(titles)
        ranked = most_unusual_attention(book.attention)
        shown = ranked if self._shows_all else ranked[:_SHOWN_FIRST]
        for item in shown:
            layout.addWidget(make_line(theme))
            self._add_subject(layout, item)
        if len(shown) < len(ranked):
            text = tr("Voir les {n} sujets").format(n=len(ranked))
            button = make_button(text, bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
            button.clicked.connect(self._show_all)
            layout.addWidget(button)
        return card

    def _show_all(self) -> None:
        self._shows_all = True
        self._show()

    def _add_subject(self, layout: QVBoxLayout, item: AttentionItem) -> None:
        theme, name = self._theme, tr(TOPIC_LABELS[item.topic])
        row = QHBoxLayout()
        row.setSpacing(_COLUMN_GAP_PX)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        title = QHBoxLayout()
        title.setSpacing(8)
        title.addWidget(make_label(name, color=theme.slate_900, size=14, bold=True))
        title.addWidget(make_stage_pill(theme, item.stage))
        title.addStretch(1)
        texts.addLayout(title)
        texts.addWidget(make_paragraph(attention_text(item), theme.slate_600, size=12))
        row.addLayout(texts, 1)
        row.addWidget(self._bars(item))
        price = make_label(self._yearly_gain(item.topic), color=theme.slate_900, size=14, bold=True)
        price.setFixedWidth(_FIGURE_PX)
        price.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(price)
        row.addWidget(self._more(item.topic, tr("Articles"), name))
        layout.addLayout(row)
        if item.topic in self._opened:
            layout.addWidget(make_paragraph(tr(STAGE_TEXTS[item.stage]), theme.amber_dark, size=12))
            self._add_headlines(layout, item.headlines)

    def _add_headlines(self, layout: QVBoxLayout, headlines: Sequence[HeadlineItem]) -> None:
        for headline in headlines:
            layout.addWidget(make_headline(self._theme, headline))
        if not headlines:
            text = tr("Aucun article à proposer cette semaine parmi les sites qu'Iris reconnaît.")
            layout.addWidget(make_paragraph(text, self._theme.slate_500, size=12))

    def _bars(self, item: AttentionItem) -> QWidget:
        """Treize blocs de quatre semaines. Le dernier, celui dont on parle, est coloré."""
        theme = self._theme
        highest = max(item.months, default=0.0) or 1.0
        last = len(item.months) - 1
        bars = HourlyBars(
            [
                (share / highest, theme.teal if rank == last else theme.slate_300)
                for rank, share in enumerate(item.months)
            ],
            height=_BARS_HEIGHT_PX,
            gap=_BAR_GAP_PX,
        )
        bars.setFixedWidth(_BARS_PX)
        bars.setAccessibleName(attention_text(item))
        return bars

    def _yearly_gain(self, topic: str) -> str:
        book = self._portfolio.trends
        trends = () if book is None or self._portfolio.are_trends_outdated else book.trends
        return gain_or_dash(next((t.gains.year for t in trends if t.topic == topic), None))

    def _small_print(self, book: NewsBookItem) -> QWidget:
        """Ce qui est compté, ce qui ne l'est pas, et les mentions des fournisseurs."""
        theme = self._theme
        block = QWidget()
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)
        limits = tr(
            "D'après {titles} titres en anglais, lus sur {sites} sites du monde entier jusqu'au "
            "{day}. Iris compte les titres et ne lit pas les articles : un titre peut se tromper. "
            "Ils sont rangés d'après leurs mots : environ un sur quinze est mal rangé. Un même "
            "titre repris par plusieurs sites n'est compté qu'une fois, sauf s'il est réécrit. La "
            "liste des événements et des suppositions est écrite d'avance, la même pour tous."
        ).format(
            titles=number(book.titles, 0),
            sites=number(book.sites, 0),
            day=long_date(book.read_until),
        )
        layout.addWidget(make_paragraph(limits, theme.slate_600, size=12))
        notices = "\n".join(self._portfolio.news_notices)
        layout.addWidget(make_paragraph(notices, theme.slate_500, size=10))
        return block
