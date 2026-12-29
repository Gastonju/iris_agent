"""Onglet « Tendances » du Portfolio : ce qui monte et descend, ce qui bouge avec, et les pièges.

Un sujet n'est jamais montré sans ce qui le contredit. Tous restent affichables, y compris ceux qui
baissent : ne garder que les gagnants donnerait une fausse idée des tendances.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.i18n import long_date, tr
from shared.launcher.charts import Bar
from shared.launcher.dashboard import Figure, make_chart_card, make_figure_card, make_row
from shared.launcher.economy_controls import PositionItem
from shared.launcher.fit_row import FitRow
from shared.launcher.ideas_page import number, percent
from shared.launcher.links_card import LinksCard, verdict_text
from shared.launcher.module_screen import build_paused_card
from shared.launcher.raw_material_texts import (
    PRODUCERS,
    RAW_MATERIAL,
    build_contract_grid,
    producers_text,
    study_text,
    switch_text,
    vault_text,
)
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.trends_controls import (
    GainsItem,
    LinkItem,
    ProductItem,
    TrendBookItem,
    TrendItem,
)
from shared.launcher.widgets import (
    build_message_card,
    make_button,
    make_chip,
    make_label,
    make_line,
    make_paragraph,
    make_rich_text,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_SHOWN_FIRST = 8
# Dans « Tout » : assez pour comparer, sans qu'une famille prenne toute la place.
_SHOWN_FIRST_PER_KIND = 2
# Assez pour « −100 % » et pour « Fermer », dans les deux langues : les colonnes restent alignées.
_FIGURE_PX, _MORE_PX, _COLUMN_GAP_PX, _BAR_PX = 58, 78, 12, 190
# Plus étroit, le nom d'un sujet passe au-dessus de ses chiffres.
_NAME_PX = 230
CURRENCY = "currency"
_LINKS = "links"
# En dessous de 20 % d'écart, la Bourse n'est ni calme ni agitée.
_AGITATED, _QUIET = 1.2, 0.8
_FASHION = "fashion"
_CONTRACTS = "contracts"
_FASHION_STUDY = "https://www.nber.org/papers/w28369"

# Textes sources en français, à traduire avec `tr()`.
KIND_LABELS = {
    "raw_material": "Matières premières",
    "sector": "Secteurs",
    "country": "Pays",
    "bond": "Obligations d'État",
    CURRENCY: "Devises",
}
TOPIC_LABELS = {
    "oil": "Pétrole",
    "gas": "Gaz naturel américain",
    "european_gas": "Gaz naturel européen",
    "gold": "Or",
    "silver": "Argent (métal)",
    "platinum": "Platine",
    "copper": "Cuivre",
    "agriculture": "Produits agricoles",
    "energy": "Sociétés de l'énergie",
    "gold_miners": "Mines d'or",
    "rare_earths": "Terres rares",
    "uranium": "Uranium et nucléaire",
    "clean_energy": "Énergies propres",
    "power_grids": "Réseaux électriques",
    "batteries": "Batteries",
    "semiconductors": "Puces électroniques",
    "artificial_intelligence": "Intelligence artificielle",
    "robotics": "Robotique",
    "cybersecurity": "Cybersécurité",
    "quantum": "Ordinateurs quantiques",
    "space": "Secteur spatial",
    "defence": "Défense",
    "health": "Santé",
    "biotech": "Biotechnologies",
    "banks": "Banques européennes",
    "water": "Gestion de l'eau",
    "luxury": "Luxe",
    "real_estate": "Immobilier en bourse",
    "united_states": "États-Unis",
    "europe": "Europe",
    "france": "France",
    "germany": "Allemagne",
    "united_kingdom": "Royaume-Uni",
    "canada": "Canada",
    "japan": "Japon",
    "china": "Chine",
    "india": "Inde",
    "korea": "Corée du Sud",
    "taiwan": "Taïwan",
    "brazil": "Brésil",
    "emerging": "Pays émergents",
    "euro_bonds": "Obligations de la zone euro",
    "american_bonds": "Obligations américaines",
    "euro": "Euro",
    "dollar": "Dollar américain",
    "pound": "Livre sterling",
    "swiss_franc": "Franc suisse",
    "yen": "Yen",
    "yuan": "Yuan",
    "rupee": "Roupie indienne",
    "canadian_dollar": "Dollar canadien",
    "australian_dollar": "Dollar australien",
    "norwegian_krone": "Couronne norvégienne",
    "real": "Real brésilien",
    "rand": "Rand sud-africain",
}
CAVEAT_TEXTS = {
    "already_up": "Déjà {year} en un an : une grande partie de la hausse est peut-être passée.",
    "turned": "{fall} depuis son plus haut des six derniers mois : la baisse peut continuer.",
    "behind_world": (
        "Sur un an, moins bien qu'un simple fonds qui achète le monde entier : {year} contre "
        "{world}."
    ),
    "shaky": "Son prix bouge {times} fois plus que le fonds Monde, à la hausse comme à la baisse.",
    _CONTRACTS: (
        "Ces produits suivent des contrats à terme, pas la matière elle-même : leur résultat peut "
        "s'éloigner beaucoup du prix dont parlent les journaux."
    ),
    "no_income": "Une matière première ne verse ni dividende ni intérêt : seul son prix compte.",
    _FASHION: (
        "C'est un thème à la mode. Aux États-Unis, les ETF lancés sur ces thèmes ont ensuite fait "
        "moins bien que la bourse, en moyenne."
    ),
    "one_sector": "C'est un seul secteur : une mauvaise nouvelle le touche en entier.",
    "one_country": "C'est un seul pays : sa politique et sa monnaie pèsent sur tout.",
    "many_countries": "Ce sont plusieurs pays, mais une seule partie du monde.",
    "rates": (
        "Une obligation baisse quand les taux d'intérêt montent, surtout celles qui durent "
        "longtemps."
    ),
    "not_a_placement": (
        "Une devise ne rapporte rien toute seule. Son cours compte surtout pour ce que tu as déjà "
        "dans cette monnaie."
    ),
    "needs_update": (
        "Il y a une raison de plus de se méfier, que cette version d'Iris ne sait pas lire. Mets "
        "Iris à jour."
    ),
}
# Les mêmes en quelques mots, à côté d'un chiffre. La phrase entière est dans le détail.
SHORT_CAVEATS = {
    "already_up": "déjà {year} en un an, peut-être trop tard",
    "turned": "{fall} depuis son plus haut de six mois, et la baisse peut continuer",
    "behind_world": "moins bien que le fonds Monde sur un an",
    "shaky": "bouge {times} fois plus que le fonds Monde",
    _CONTRACTS: "contrats à terme, pas la matière elle-même",
    "no_income": "ni dividende ni intérêt",
    _FASHION: "à la mode : en moyenne, ces thèmes ont ensuite fait moins bien que la bourse",
    "one_sector": "un seul secteur : une mauvaise nouvelle le touche en entier",
    "one_country": "un seul pays : sa politique et sa monnaie pèsent sur tout",
    "many_countries": "une seule partie du monde",
    "rates": "baisse quand les taux montent",
    "not_a_placement": "ne rapporte rien toute seule",
    "needs_update": "mets Iris à jour pour en savoir plus",
}
AGAINST_LABELS = {
    "EUR": "face à l'euro",
    "USD": "face au dollar",
    "GBP": "face à la livre sterling",
    "CHF": "face au franc suisse",
    "JPY": "face au yen",
    "CAD": "face au dollar canadien",
    "AUD": "face au dollar australien",
    "CNY": "face au yuan",
}


def caveat_text(
    caveat: str, trend: TrendItem, world: GainsItem, texts: Mapping[str, str] = CAVEAT_TEXTS
) -> str:
    """Phrase qui dit de se méfier, avec ses chiffres.

    Args:
        caveat: Laquelle, parmi `CAVEAT_TEXTS`.
        trend: Le sujet.
        world: Évolution du fonds Monde.
        texts: Phrases entières, ou `SHORT_CAVEATS`.
    """
    return tr(texts[caveat]).format(
        year=gain_or_dash(trend.gains.year),
        world=gain_or_dash(world.year),
        fall=percent(trend.fall),
        times=number(trend.shake, 1),
    )


def crowd_text(position: PositionItem) -> str:
    """Où sont les fonds spéculatifs, comparé à leurs trois dernières années.

    Args:
        position: Leur relevé.
    """
    # Un rang de 1 serait écrit « 100 % des semaines » : autant dire jamais vu.
    share = round(position.rank, 2)
    if share >= 1:
        return tr("Jamais aussi acheteurs depuis trois ans.")
    if share <= 0:
        return tr("Jamais aussi peu acheteurs depuis trois ans.")
    if position.rank >= 0.5:
        return tr("Plus acheteurs que {share} des semaines depuis trois ans.").format(
            share=percent(position.rank)
        )
    return tr("Moins acheteurs que {share} des semaines depuis trois ans.").format(
        share=percent(1 - position.rank)
    )


def family_text(trend: TrendItem, currency: str) -> str:
    """Famille d'un sujet. Pour une devise, celle à laquelle son cours est comparé.

    Args:
        trend: Le sujet.
        currency: Devise choisie, parmi `AGAINST_LABELS`.
    """
    return tr(AGAINST_LABELS[currency] if trend.kind == CURRENCY else KIND_LABELS[trend.kind])


def why_no_trend(portfolio: PortfolioControls) -> tuple[str, str] | None:
    """Pourquoi aucune tendance n'est montrée : un titre et une phrase, `None` s'il y en a.

    Args:
        portfolio: Le module, allumé.
    """
    book = portfolio.trends
    if book is None:
        if portfolio.status is ModuleStatus.STARTING:
            return tr("Iris va chercher les tendances…"), ""
        return tr("Pas encore de tendances"), tr(
            "Iris n'a rien reçu pour l'instant. Il réessaiera tout seul dans quelques heures, "
            "si ton ordinateur est connecté à Internet."
        )
    if portfolio.are_trends_outdated:
        return tr("Des cours trop vieux"), tr(
            "Les derniers cours reçus datent du {day}. Les tendances reviendront avec des "
            "cours plus récents."
        ).format(day=long_date(book.prices_until))
    return None


def unrest_text(unrest: float) -> str:
    """Dit si la bourse mondiale est calme ou agitée, comparée à son année.

    Args:
        unrest: Taille de ses mouvements depuis trois mois, comparée à celle de l'année.
    """
    if unrest >= _AGITATED:
        text = tr(
            "Depuis trois mois, la Bourse mondiale est agitée : ses mouvements sont {times} fois "
            "plus grands que sur l'année."
        )
    elif unrest <= _QUIET:
        text = tr("Depuis trois mois, la Bourse mondiale est plus calme que d'habitude.")
    else:
        text = tr("Depuis trois mois, la Bourse mondiale bouge comme d'habitude.")
    return text.format(times=number(unrest, 1))


def most_unusual_first(trends: Sequence[TrendItem]) -> list[TrendItem]:
    """Range les sujets selon leur mouvement du mois, comparé à leurs mouvements habituels.

    Sans cette comparaison, les prix les plus agités seraient toujours en tête.
    """

    def surprise(trend: TrendItem) -> float:
        return abs(trend.gains.month or 0.0) / trend.shake if trend.shake else 0.0

    return sorted(trends, key=surprise, reverse=True)


def first_of_each_kind(ranked: Sequence[TrendItem], count: int) -> list[TrendItem]:
    """Garde les premiers sujets de chaque famille, sans changer leur ordre.

    Args:
        ranked: Sujets rangés.
        count: Sujets gardés par famille.
    """
    kept: list[TrendItem] = []
    for trend in ranked:
        if sum(other.kind == trend.kind for other in kept) < count:
            kept.append(trend)
    return kept


def gain_or_dash(value: float | None) -> str:
    """Évolution d'un prix, ou un tiret si elle est inconnue."""
    return "–" if value is None else percent(value, signed=True)


class TrendsPage(QWidget):
    """Les sujets suivis, ce qui a bougé ce mois-ci en premier."""

    def __init__(
        self, theme: Theme, portfolio: PortfolioControls, on_product: Callable[[str, str], None]
    ) -> None:
        """Construit la page. Elle se met à jour seule quand le module change.

        Args:
            theme: Thème actif.
            portfolio: Le module.
            on_product: Appelé avec le code et le nom d'un produit dont voir la fiche.
        """
        super().__init__()
        self._theme, self._portfolio, self._on_product = theme, portfolio, on_product
        self._kind = ""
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
            text = tr("Iris ne va plus chercher les tendances.")
            return [build_paused_card(self._theme, self._portfolio, text)]
        why, book = why_no_trend(self._portfolio), self._portfolio.trends
        if why or book is None:
            return [build_message_card(self._theme, *(why or ("", "")))]
        return self._received(book)

    def _received(self, book: TrendBookItem) -> list[QWidget]:
        if self._kind == _LINKS:
            card = LinksCard(
                self._theme,
                book,
                self._portfolio.chosen_currency,
                lambda topic: tr(TOPIC_LABELS[topic]),
                self._opened,
                self._toggle,
            )
            return [self._kinds(), card, self._small_print(book)]
        chosen = [trend for trend in book.trends if self._kind in ("", trend.kind)]
        ranked = most_unusual_first(chosen)
        shown = ranked
        if not self._shows_all:
            shown = (
                ranked[:_SHOWN_FIRST]
                if self._kind
                else first_of_each_kind(ranked, _SHOWN_FIRST_PER_KIND)
            )
        widgets = [self._figures(book), self._kinds(), self._table(shown, book.world)]
        if len(shown) < len(ranked):
            widgets.append(self._show_all_button(len(ranked)))
        return [*widgets, self._small_print(book)]

    def _figures(self, book: TrendBookItem) -> QWidget:
        """Le fonds Monde, à battre, et l'humeur de la bourse."""
        theme, world = self._theme, book.world
        about = tr("Un fonds qui achète le monde entier : c'est lui qu'il faut battre.")
        cards = [
            make_figure_card(
                theme,
                Figure(tr("Fonds Monde"), gain_or_dash(value), title, info=about),
                is_strong=index == 0,
            )
            for index, (title, value) in enumerate(
                (
                    (tr("en un mois"), world.month),
                    (tr("en six mois"), world.half_year),
                    (tr("en un an"), world.year),
                )
            )
        ]
        unrest = Figure(
            tr("Agitation de la bourse"),
            tr("{n} fois").format(n=number(book.unrest, 1)),
            tr("sur trois mois, face à l'année"),
            info=unrest_text(book.unrest),
        )
        return make_row(*cards, make_figure_card(theme, unrest))

    # ─── Choix ────────────────────────────────────────────────────────────────

    def _kinds(self) -> QWidget:
        kinds, labels = QWidget(), {"": "Tout", **KIND_LABELS, _LINKS: "Liens vérifiés"}
        row = FitRow(8, [0] * len(labels))
        kinds.setLayout(row)
        for kind, label in labels.items():
            chip = make_chip(self._theme, tr(label), kind == self._kind)
            chip.clicked.connect(lambda _=False, kind=kind: self._choose_kind(kind))
            row.addWidget(chip)
        return kinds

    def _choose_kind(self, kind: str) -> None:
        self._kind, self._shows_all = kind, False
        self._show()

    def _show_all_button(self, count: int) -> QWidget:
        text = tr("Voir les {n} sujets").format(n=count)
        theme = self._theme
        button = make_button(text, bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
        button.clicked.connect(self._show_all)
        return button

    def _show_all(self) -> None:
        self._shows_all = True
        self._show()

    # ─── Un sujet ─────────────────────────────────────────────────────────────

    def _table(self, trends: Sequence[TrendItem], world: GainsItem) -> QWidget:
        """Un sujet par ligne : une barre pour le mois, puis les trois durées."""
        theme = self._theme
        card, layout = make_chart_card(
            theme,
            tr("Ce qui bouge depuis un mois"),
            info=tr("En premier, ce qui a bougé plus que d'habitude ce mois-ci."),
            note=tr("À étudier, pas à suivre les yeux fermés."),
        )
        titles = QHBoxLayout()
        titles.setSpacing(_COLUMN_GAP_PX)
        titles.addStretch(1)
        for title in (tr("1 mois"), tr("6 mois"), tr("1 an")):
            titles.addWidget(self._figure(make_label(title, color=theme.slate_500, size=11)))
        titles.addSpacing(_MORE_PX + _COLUMN_GAP_PX)
        layout.addLayout(titles)
        largest = max((abs(trend.gains.month or 0.0) for trend in trends), default=0.0)
        for trend in trends:
            layout.addWidget(make_line(theme))
            self._add_topic(layout, trend, world, largest)
        if not trends:
            text = tr("Aucun sujet de cette famille n'a pu être mesuré cette nuit.")
            layout.addWidget(make_line(theme))
            layout.addWidget(make_paragraph(text, theme.slate_600))
        return card

    def _figure(self, label: QLabel) -> QLabel:
        """Aligne un chiffre ou un titre sur sa colonne."""
        label.setFixedWidth(_FIGURE_PX)
        label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return label

    def _add_figures(self, row: QHBoxLayout, gains: GainsItem) -> None:
        for value in (gains.month, gains.half_year, gains.year):
            text = gain_or_dash(value)
            figure = make_label(text, color=self._theme.slate_900, size=14, bold=True)
            row.addWidget(self._figure(figure))

    def _add_topic(
        self, layout: QVBoxLayout, trend: TrendItem, world: GainsItem, largest: float
    ) -> None:
        theme = self._theme
        about, figures = QWidget(), QWidget()
        about.setMinimumWidth(_NAME_PX)
        row = QHBoxLayout(figures)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(_COLUMN_GAP_PX)
        row.addStretch(1)
        texts = QVBoxLayout(about)
        texts.setContentsMargins(0, 0, 0, 0)
        texts.setSpacing(3)
        title = QHBoxLayout()
        title.setSpacing(8)
        name = tr(TOPIC_LABELS[trend.topic])
        title.addWidget(make_label(name, color=theme.slate_900, size=14, bold=True))
        family = family_text(trend, self._portfolio.chosen_currency)
        title.addWidget(make_label(family, color=theme.slate_500, size=11))
        title.addStretch(1)
        texts.addLayout(title)
        strongest = caveat_text(trend.caveats[0], trend, world, SHORT_CAVEATS)
        texts.addWidget(make_paragraph(strongest, theme.amber_dark, size=12))
        month = trend.gains.month or 0.0
        color = theme.chart[3 if month < 0 else 0]
        bar = Bar(theme, month, largest, color, is_signed=True, has_track=False)
        bar.setFixedWidth(_BAR_PX)
        row.addWidget(bar)
        self._add_figures(row, trend.gains)
        is_open = trend.topic in self._opened
        more = make_button(
            tr("Fermer") if is_open else tr("Détail"),
            bg=theme.bg_card,
            fg=theme.slate_700,
            border=theme.slate_200,
        )
        more.setFixedWidth(_MORE_PX)
        more.setAccessibleName(f"{more.text()} : {name}")
        more.clicked.connect(lambda: self._toggle(trend.topic))
        row.addWidget(more)
        layout.addWidget(make_row(about, figures, stretches=(1, 0)))
        if is_open:
            self._add_detail(layout, trend, world)

    def _toggle(self, topic: str) -> None:
        self._opened ^= {topic}
        self._show()

    def _add_detail(self, layout: QVBoxLayout, trend: TrendItem, world: GainsItem) -> None:
        theme = self._theme

        def add(title: str, texts: Sequence[str]) -> None:
            layout.addSpacing(6)
            layout.addWidget(make_label(title, color=theme.slate_500, size=12, bold=True))
            for text in texts:
                layout.addWidget(make_paragraph(text, theme.slate_900))

        add(tr("À savoir"), [caveat_text(caveat, trend, world) for caveat in trend.caveats])
        add(tr("Ce qui bouge en même temps"), [*_link_texts(trend), *self._known_links(trend)])
        economy = self._portfolio.economy
        for position in economy.positions if economy else ():
            if position.topic == trend.topic:
                add(tr("Les paris des fonds spéculatifs"), (crowd_text(position),))
        if trend.products:
            add(tr("Produits à étudier"), ())
            layout.addLayout(self._products(trend))
        if trend.products and _CONTRACTS in trend.caveats:
            fees = tr(
                "Frais annoncés, sans le coût de l'échange avec la banque qui s'y ajoute chaque "
                "année : le total est écrit dans le document d'informations clés du produit."
            )
            layout.addWidget(make_paragraph(fees, theme.slate_600, size=12))
        if trend.kind == RAW_MATERIAL:
            producers = PRODUCERS.get(trend.topic)
            other = producers_text(tr(TOPIC_LABELS[producers]) if producers else "")
            study = self._portfolio.contract_study(trend.topic)
            first = vault_text() if study is None else switch_text()
            add(tr("Ce que tu achètes vraiment"), (first,))
            if study is not None:
                layout.addLayout(build_contract_grid(theme, study))
                layout.addWidget(make_paragraph(study_text(study), theme.slate_600, size=12))
            layout.addWidget(make_paragraph(other, theme.slate_900))
        layout.addWidget(make_paragraph(_origin(trend), theme.slate_500, size=11))
        if _FASHION in trend.caveats:
            layout.addWidget(self._study())

    def _known_links(self, trend: TrendItem) -> list[str]:
        """Ce qu'on lit partout sur ce sujet, et ce que l'année en dit."""
        book = self._portfolio.trends
        said = tr("On lit souvent qu'il y a un lien avec « {topic} ». {verdict}")
        return [
            said.format(
                topic=tr(TOPIC_LABELS[check.second if check.first == trend.topic else check.first]),
                verdict=verdict_text(check, self._portfolio.chosen_currency, book.other_currency),
            )
            for check in (book.checks if book else ())
            if book and trend.topic in (check.first, check.second)
        ]

    def _products(self, trend: TrendItem) -> QGridLayout:
        theme = self._theme
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(0, 1)
        for row, product in enumerate(trend.products):
            fee = (
                tr("frais à vérifier")
                if product.fee is None
                else tr("{fee} de frais par an").format(fee=percent(product.fee, decimals=2))
            )
            code = make_label(product.isin, color=theme.slate_700, size=13)
            code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(make_paragraph(product.name, theme.slate_900), row, 0)
            grid.addWidget(code, row, 1)
            grid.addWidget(
                make_label(fee, color=theme.slate_600), row, 2, Qt.AlignmentFlag.AlignRight
            )
            grid.addWidget(self._sheet_button(product), row, 3)
        return grid

    def _sheet_button(self, product: ProductItem) -> QPushButton:
        theme = self._theme
        button = make_button(
            tr("Voir sa fiche"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        button.setAccessibleName(tr("Voir la fiche de {name}").format(name=product.name))
        button.clicked.connect(lambda: self._on_product(product.isin, product.name))
        return button

    def _study(self) -> QWidget:
        """L'étude derrière la mise en garde sur les thèmes à la mode."""
        theme = self._theme
        title = tr("étude du NBER, 2021")
        link = f'<a href="{_FASHION_STUDY}" style="color: {theme.teal}">{title}</a>'
        text = tr("Sur les thèmes à la mode : {study}.").format(study=link)
        return make_rich_text(text, theme.slate_500, size=11)

    def _small_print(self, book: TrendBookItem) -> QWidget:
        """Ce que la page ne dit pas, et les mentions des fournisseurs, mot pour mot."""
        theme = self._theme
        block = QWidget()
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)
        limits = tr(
            "« 1 mois » va du {start} au {day}, dernier jour de cours connu. Iris ne sait pas "
            "pourquoi un prix bouge : l'onglet « Actualité » donne des pistes, pas des preuves. Un "
            "lien mesuré n'est pas une cause, et il peut se défaire. Les sujets sont les mêmes "
            "pour tous, et aucun n'est retiré quand il baisse."
        ).format(start=long_date(book.month_start), day=long_date(book.prices_until))
        layout.addWidget(make_paragraph(limits, theme.slate_600, size=12))
        notices = "\n".join(self._portfolio.trend_notices)
        layout.addWidget(make_paragraph(notices, theme.slate_500, size=10))
        return block


def _link_texts(trend: TrendItem) -> list[str]:
    """Liens nets, trouvés parmi tous les sujets."""

    def listed(links: Sequence[LinkItem]) -> str:
        return ", ".join(
            f"{tr(TOPIC_LABELS[link.topic])} ({number(abs(link.strength), 2)})" for link in links
        )

    same = [link for link in trend.links if link.strength > 0]
    opposite = [link for link in trend.links if link.strength < 0]
    texts = []
    if same:
        texts.append(tr("Dans le même sens : {topics}.").format(topics=listed(same)))
    if opposite:
        texts.append(tr("En sens inverse : {topics}.").format(topics=listed(opposite)))
    if texts:
        texts.append(
            tr(
                "0 : aucun lien ; 1 : toujours ensemble. Mesuré sur un an, sans les mouvements de "
                "toute la bourse."
            )
        )
    else:
        texts.append(tr("Rien de net sur un an, une fois retirés les mouvements de la bourse."))
    return texts


def _origin(trend: TrendItem) -> str:
    day = long_date(trend.price_day)
    if not trend.measured_with:
        return tr("D'après les taux de la Banque centrale européenne, jusqu'au {day}.").format(
            day=day
        )
    name = next(p.name for p in trend.products if p.isin == trend.measured_with)
    return tr("Mesuré avec {name}, sans les dividendes versés, jusqu'au {day}.").format(
        name=name, day=day
    )
