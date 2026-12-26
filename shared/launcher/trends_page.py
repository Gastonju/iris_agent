"""Onglet « Tendances » du Portfolio : ce qui monte et descend, ce qui bouge avec, et les pièges.

Un sujet n'est jamais montré sans ce qui le contredit. Tous restent affichables, y compris ceux qui
baissent : ne garder que les gagnants donnerait une fausse idée des tendances.
"""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from shared.i18n import long_date, tr
from shared.launcher.ideas_page import CURRENCY_LABELS, number, percent
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.trends_controls import GainsItem, LinkItem, TrendBookItem, TrendItem
from shared.launcher.widgets import (
    Card,
    build_message_card,
    fill_card,
    make_button,
    make_chip,
    make_label,
    make_paragraph,
    make_pill,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_SHOWN_FIRST = 8
# Dans « Tout » : assez pour comparer, sans qu'une famille prenne toute la place.
_SHOWN_FIRST_PER_KIND = 2
_CHIPS_PER_ROW = 6
# Assez pour « −100 % » : les colonnes de toutes les cartes restent alignées.
_FIGURE_PX = 62
_CURRENCY = "currency"
_FASHION = "fashion"
_FASHION_STUDY = "https://www.nber.org/papers/w28369"

# Textes sources en français, à traduire avec `tr()`.
KIND_LABELS = {
    "raw_material": "Matières premières",
    "sector": "Secteurs",
    "country": "Pays",
    "bond": "Obligations d'État",
    _CURRENCY: "Devises",
}
TOPIC_LABELS = {
    "oil": "Pétrole",
    "gas": "Gaz naturel",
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
    "euro_bonds": "États de la zone euro",
    "american_bonds": "État américain",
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
    "contracts": (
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
}
AGAINST_LABELS = {"EUR": "face à l'euro", "USD": "face au dollar"}


def caveat_text(caveat: str, trend: TrendItem, world: GainsItem) -> str:
    """Phrase qui dit de se méfier, avec ses chiffres.

    Args:
        caveat: Laquelle, parmi `CAVEAT_TEXTS`.
        trend: Le sujet.
        world: Évolution du fonds Monde.
    """
    return tr(CAVEAT_TEXTS[caveat]).format(
        year=_gain(trend.gains.year),
        world=_gain(world.year),
        fall=percent(trend.fall),
        times=number(trend.shake, 1),
    )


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


def _gain(value: float | None) -> str:
    return "–" if value is None else percent(value, signed=True)


class TrendsPage(QWidget):
    """Les sujets suivis, ce qui a bougé ce mois-ci en premier."""

    def __init__(self, theme: Theme, portfolio: PortfolioControls) -> None:
        """Construit la page. Elle se met à jour seule quand le module change.

        Args:
            theme: Thème actif.
            portfolio: Le module.
        """
        super().__init__()
        self._theme, self._portfolio = theme, portfolio
        self._kind = ""
        self._shows_all = False
        self._opened: set[str] = set()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(18)
        subtitle = tr(
            "Ce que font les matières premières, les secteurs, les pays et les devises, ce qui "
            "bouge vraiment avec, et de quoi se méfier. À étudier, pas à suivre les yeux fermés."
        )
        self._layout.addWidget(make_paragraph(subtitle, theme.slate_500))
        self._body = QWidget()
        self._layout.addWidget(self._body)
        self._show()
        portfolio.changed.connect(self._show)

    def _show(self) -> None:
        """Remplace tout ce qui est sous l'introduction."""
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        for widget in self._content():
            layout.addWidget(widget)
        self._body = swap_widget(self._layout, self._body, body)

    def _content(self) -> list[QWidget]:
        book = self._portfolio.trends
        if self._portfolio.status is ModuleStatus.PAUSED:
            button = make_button(tr("Activer"), bg=self._theme.teal, fg=self._theme.white)
            button.clicked.connect(lambda: self._portfolio.set_enabled(True))
            return [
                build_message_card(
                    self._theme,
                    tr("Portfolio est en pause"),
                    tr("Iris ne va plus chercher les tendances."),
                    button,
                )
            ]
        if book is None:
            return [self._nothing_received()]
        if self._portfolio.are_trends_outdated:
            text = tr(
                "Les derniers cours reçus datent du {day}. Les tendances reviendront avec des "
                "cours plus récents."
            ).format(day=long_date(book.prices_until))
            return [build_message_card(self._theme, tr("Des cours trop vieux"), text)]
        return self._received(book)

    def _nothing_received(self) -> QWidget:
        if self._portfolio.status is ModuleStatus.STARTING:
            return build_message_card(self._theme, tr("Iris va chercher les tendances…"), "")
        return build_message_card(
            self._theme,
            tr("Pas encore de tendances"),
            tr(
                "Iris n'a rien reçu pour l'instant. Il réessaiera tout seul dans quelques heures, "
                "si ton ordinateur est connecté à Internet."
            ),
        )

    def _received(self, book: TrendBookItem) -> list[QWidget]:
        chosen = [trend for trend in book.trends if self._kind in ("", trend.kind)]
        ranked = most_unusual_first(chosen)
        shown = ranked
        if not self._shows_all:
            shown = (
                ranked[:_SHOWN_FIRST]
                if self._kind
                else first_of_each_kind(ranked, _SHOWN_FIRST_PER_KIND)
            )
        widgets = [self._choices(), self._comparison(book)]
        widgets += [self._card(trend, book.world) for trend in shown]
        if not ranked:
            text = tr("Aucun sujet de cette famille n'a pu être mesuré cette nuit.")
            widgets.append(make_paragraph(text, self._theme.slate_600))
        if len(shown) < len(ranked):
            widgets.append(self._show_all_button(len(ranked)))
        return [*widgets, self._small_print(book)]

    # ─── Choix ────────────────────────────────────────────────────────────────

    def _choices(self) -> QWidget:
        """Famille et devise. Toutes les mesures sont refaites dans chaque devise."""
        choices = QWidget()
        layout = QVBoxLayout(choices)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        kinds = QGridLayout()
        kinds.setSpacing(8)
        for index, (kind, label) in enumerate({"": "Tout", **KIND_LABELS}.items()):
            chip = make_chip(self._theme, tr(label), kind == self._kind)
            chip.clicked.connect(lambda _=False, kind=kind: self._choose_kind(kind))
            kinds.addWidget(chip, index // _CHIPS_PER_ROW, index % _CHIPS_PER_ROW)
        layout.addLayout(kinds)
        currencies = QHBoxLayout()
        currencies.setSpacing(8)
        currencies.addWidget(make_label(tr("Mesuré en"), color=self._theme.slate_500))
        for currency in self._portfolio.currencies:
            is_chosen = currency == self._portfolio.chosen_currency
            chip = make_chip(self._theme, tr(CURRENCY_LABELS[currency]), is_chosen)
            chip.clicked.connect(
                lambda _=False, currency=currency: self._portfolio.choose_currency(currency)
            )
            currencies.addWidget(chip)
        currencies.addStretch(1)
        layout.addLayout(currencies)
        return choices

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

    def _comparison(self, book: TrendBookItem) -> QWidget:
        """Le fonds Monde, aligné sur les colonnes des sujets : c'est lui qu'il faut battre."""
        theme = self._theme
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(20, 6, 20, 0)
        layout.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(
            make_label(tr("Pour comparer : le fonds Monde"), color=theme.slate_700, bold=True)
        )
        order = tr("En premier, ce qui a bougé plus que d'habitude ce mois-ci.")
        texts.addWidget(make_paragraph(order, theme.slate_500, size=12))
        layout.addLayout(texts, 1)
        layout.addLayout(self._figures(book.world))
        return row

    def _figures(self, gains: GainsItem) -> QHBoxLayout:
        theme = self._theme
        row = QHBoxLayout()
        row.setSpacing(6)
        right = Qt.AlignmentFlag.AlignRight
        for title, value in (
            (tr("1 mois"), gains.month),
            (tr("6 mois"), gains.half_year),
            (tr("1 an"), gains.year),
        ):
            block = QVBoxLayout()
            block.setSpacing(0)
            figure = make_label(_gain(value), color=theme.slate_900, size=14, bold=True)
            figure.setMinimumWidth(_FIGURE_PX)
            figure.setAlignment(right)
            block.addWidget(make_label(title, color=theme.slate_500, size=10), 0, right)
            block.addWidget(figure)
            row.addLayout(block)
        return row

    def _card(self, trend: TrendItem, world: GainsItem) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card, spacing=8)
        top = QHBoxLayout()
        top.setSpacing(8)
        name = tr(TOPIC_LABELS[trend.topic])
        top.addWidget(make_label(name, color=theme.slate_900, size=15, bold=True))
        family = (
            AGAINST_LABELS[self._portfolio.chosen_currency]
            if trend.kind == _CURRENCY
            else KIND_LABELS[trend.kind]
        )
        top.addWidget(make_pill(tr(family), fg=theme.slate_600, bg=theme.slate_100, size=11))
        top.addStretch(1)
        top.addLayout(self._figures(trend.gains))
        layout.addLayout(top)
        bottom = QHBoxLayout()
        bottom.setSpacing(12)
        strongest = caveat_text(trend.caveats[0], trend, world)
        bottom.addWidget(make_paragraph(strongest, theme.amber_dark, size=12, bold=True), 1)
        is_open = trend.topic in self._opened
        more = make_button(
            tr("Fermer") if is_open else tr("Détail"),
            bg=theme.bg_card,
            fg=theme.slate_700,
            border=theme.slate_200,
        )
        more.setAccessibleName(f"{more.text()} : {name}")
        more.clicked.connect(lambda: self._toggle(trend.topic))
        bottom.addWidget(more, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(bottom)
        if is_open:
            self._add_detail(layout, trend, world)
        return card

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

        if len(trend.caveats) > 1:
            others = [caveat_text(caveat, trend, world) for caveat in trend.caveats[1:]]
            add(tr("À savoir aussi"), others)
        add(tr("Ce qui bouge en même temps"), _link_texts(trend))
        if trend.products:
            add(tr("Produits à étudier"), ())
            layout.addLayout(self._products(trend))
        layout.addWidget(make_paragraph(_origin(trend), theme.slate_500, size=11))
        if _FASHION in trend.caveats:
            layout.addWidget(self._study())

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
        return grid

    def _study(self) -> QWidget:
        """L'étude derrière la mise en garde sur les thèmes à la mode."""
        theme = self._theme
        label = make_paragraph("", theme.slate_500, size=11)
        label.setTextFormat(Qt.TextFormat.RichText)
        title = tr("étude du NBER, 2021")
        link = f'<a href="{_FASHION_STUDY}" style="color: {theme.teal}">{title}</a>'
        label.setText(tr("Sur les thèmes à la mode : {study}.").format(study=link))
        label.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        label.setOpenExternalLinks(True)
        return label

    def _small_print(self, book: TrendBookItem) -> QWidget:
        """Ce que la page ne dit pas, et les mentions des fournisseurs, mot pour mot."""
        theme = self._theme
        block = QWidget()
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(8)
        limits = tr(
            "Cours jusqu'au {day}. Iris ne lit pas encore la presse, et ne dit donc pas pourquoi "
            "un prix bouge. Un lien mesuré n'est pas une cause, et il peut se défaire. Les sujets "
            "sont les mêmes pour tous, et aucun n'est retiré quand il baisse."
        ).format(day=long_date(book.prices_until))
        layout.addWidget(make_paragraph(limits, theme.slate_600, size=12))
        notices = "\n".join(self._portfolio.trend_notices)
        layout.addWidget(make_paragraph(notices, theme.slate_500, size=10))
        return block


def _link_texts(trend: TrendItem) -> list[str]:
    """Liens mesurés, puis ceux dont on parle mais que l'année ne montre pas."""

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
    if trend.absent_links:
        absent = tr(
            "On lit souvent qu'il y a un lien avec : {topics}. L'année écoulée ne le montre pas "
            "clairement dans cette devise."
        )
        texts.append(absent.format(topics=listed(trend.absent_links)))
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
