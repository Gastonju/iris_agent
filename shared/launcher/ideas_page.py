"""Page « Idées » de la fenêtre d'Iris : des sociétés à étudier, et ce que les idées sont devenues.

Une idée n'est jamais montrée seule : ce qui la contredit, la date des chiffres et leurs documents
sont sur la même carte, sans clic. Les phrases sont écrites ici, les faits viennent du module.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import replace
from datetime import date
from html import escape

from PySide6.QtCore import QLocale, Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.i18n import long_date, tr, translator
from shared.launcher.country_names import country_name
from shared.launcher.ideas_controls import (
    ArgumentItem,
    BookItem,
    IdeaItem,
    IdeasControls,
    RecordItem,
    StepsItem,
    TrackedItem,
)
from shared.launcher.module_screen import module_tile
from shared.launcher.qml_data_adapter import TileStatus
from shared.launcher.widgets import (
    Card,
    build_page_header,
    make_button,
    make_label,
    make_pill,
    style_frame,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

# Assez pour le mot le plus long, dans les deux langues : les cartes restent alignées.
_FACT_LABEL_PX = 90
_CHOICES_PER_ROW = 5
_MOST_NEIGHBOURS_NAMED = 4
_RECENT_TRACKED = 8
_BILLION, _MILLION = 1e9, 1e6

# Textes sources en français, à traduire avec `tr()`.
DISCLAIMER = (
    "Iris n'est pas un conseiller financier. Ces informations sont générales, identiques pour "
    "tous, et ne tiennent pas compte de ta situation. La décision t'appartient."
)
REGION_LABELS = {
    "united_states": "États-Unis",
    "france": "France",
    "europe": "Reste de l'Europe",
    "asia": "Asie",
    "elsewhere": "Reste du monde",
}
THEME_LABELS = {
    "electronics": "Électronique",
    "software": "Logiciels",
    "health": "Santé",
    "energy": "Énergie",
    "industry": "Industrie",
    "materials": "Matériaux",
    "consumer": "Consommation",
    "transport": "Transport",
    "media": "Médias",
    "other": "Autres",
}
_EURO, _DOLLAR = "EUR", "USD"
CURRENCY_LABELS = {_EURO: "Euro", _DOLLAR: "Dollar"}
_SYMBOLS = {_EURO: "€", _DOLLAR: "$"}
OBSTACLE_LABELS = {
    "dilution": "beaucoup de nouvelles actions créées",
    "cash_goes_out": "plus d'argent qui sort que d'argent qui rentre",
    "operating_loss": "une perte dans leur activité",
    "slowing_growth": "des ventes qui ralentissent",
    "bought_growth": "une croissance achetée, en rachetant d'autres sociétés",
    "falling_margin": "une marge qui baisse",
    "falling_backlog": "moins de commandes à livrer",
    "lowered_guidance": "des prévisions abaissées, ou revues sans dire qu'elles montent",
    "other_business": "une banque, un assureur ou une foncière",
    "unclear_accounts": "des comptes qu'Iris ne lit pas avec certitude",
    "no_announcement": "aucune annonce de résultats retrouvée",
    "newer_announcement": "une annonce plus récente que les comptes",
}
DOUBT_TEXTS = {
    "rebound": (
        "Ses ventes ne font peut-être que revenir à leur niveau d'il y a deux ans : {percent} "
        "depuis."
    ),
    "unpaid_sales": (
        "Ce que ses clients lui doivent monte plus vite que ses ventes : {percent} sur un an. Une "
        "partie de ces ventes n'est pas encore payée."
    ),
    "piling_stocks": (
        "Ses stocks montent plus vite que ses ventes : {percent} sur un an. Elle a peut-être trop "
        "produit."
    ),
    "whole_sector": (
        "Toutes les sociétés du même métier baissent : la moitié ont perdu {fall} ou plus, en "
        "euros. La raison ne vient peut-être pas d'elle."
    ),
    "heavy_debt": "Sa dette est lourde : il faudrait {years} ans de résultats pour la rembourser.",
    "maybe_bought": (
        "Les chiffres reçus ne disent pas si elle a racheté d'autres sociétés : une partie de sa "
        "croissance peut avoir été achetée."
    ),
    "unread_news": (
        "Iris n'a lu aucune de ses annonces : la raison de la baisse y est peut-être écrite."
    ),
    "unknown_cause": (
        "Iris n'a pas trouvé pourquoi l'action a baissé ; quelqu'un d'autre le sait peut-être."
    ),
}
_DEBT_WITHOUT_PROFIT = "Elle a des dettes, et aucun résultat pour les rembourser."
# Aux États-Unis les comptes sont lus chaque trimestre, dans les documents officiels ; ailleurs,
# chaque semestre, dans les chiffres relevés par Sparcero.
_AMERICAN, _WORLD = "american", "world"
MARKET_TITLES = {_AMERICAN: "Aux États-Unis", _WORLD: "Dans le reste du monde"}
SALES_TEXTS = {
    _AMERICAN: (
        "{amount} au trimestre fini le {day}, soit {growth} sur un an, après {before} au "
        "trimestre d'avant."
    ),
    _WORLD: (
        "{amount} au semestre fini le {day}, soit {growth} sur un an, après {before} au semestre "
        "d'avant."
    ),
}
MARGIN_TEXTS = {
    _AMERICAN: "{margin} des ventes, contre {before} un an plus tôt.",
    _WORLD: (
        "{margin} des ventes, contre {before} un an plus tôt. Avant intérêts et impôt, gains "
        "exceptionnels compris."
    ),
}
PROOF_TEXTS = {
    _AMERICAN: (
        "Des ventes qui montent de moins de {growth} au prochain trimestre. Ces comptes-là "
        "doivent sortir avant le {day} environ."
    ),
    _WORLD: (
        "Des ventes qui montent de moins de {growth} au prochain semestre. Ces comptes-là "
        "doivent sortir avant le {day} environ."
    ),
}
STEP_LABELS = {
    _AMERICAN: (
        "sociétés lues",
        "dont les ventes montent fort",
        "dont l'action a en plus beaucoup baissé",
    ),
    _WORLD: (
        "sociétés avec un cours",
        "dont l'action a beaucoup baissé, avec des comptes récents",
        "dont les ventes montent en plus fort",
    ),
}
COVERAGE_TEXTS = {
    _AMERICAN: (
        "Iris lit les sociétés cotées aux États-Unis qui publient leurs comptes chaque trimestre "
        "et dont l'action s'échange aussi en Europe, et leurs annonces de résultats."
    ),
    _WORLD: (
        "Iris part des actions qui ont un cours en euros, et lit les comptes de celles qui ont "
        "beaucoup baissé, 300 au plus. Ces chiffres sont relevés par Sparcero dans les rapports, "
        "chaque semestre. Iris n'y lit aucune annonce."
    ),
}


def ideas_tile(ideas: IdeasControls) -> TileStatus:
    """Ce qu'affiche la tuile de l'Accueil."""
    tile, count = module_tile(ideas.status), len(ideas.ideas)
    if not count:
        return tile
    label = tr("idée à étudier") if count == 1 else tr("idées à étudier")
    return replace(tile, metric=str(count), metric_label=label)


def build_new_ideas_card(
    theme: Theme, ideas: IdeasControls, on_open: Callable[[], None]
) -> QWidget | None:
    """Prévient sur l'Accueil qu'il y a du nouveau, `None` si tout a été vu.

    Aucun nom de société ici : une idée n'est montrée qu'avec ce qui la contredit.

    Args:
        theme: Thème actif.
        ideas: Le module.
        on_open: Appelé au clic sur « Voir ».
    """
    count = ideas.new_ideas
    if not count:
        return None
    card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
    row = QHBoxLayout(card)
    row.setContentsMargins(18, 14, 18, 14)
    texts = QVBoxLayout()
    texts.setSpacing(2)
    title = (
        tr("Une nouvelle idée à étudier")
        if count == 1
        else tr("{n} nouvelles idées à étudier").format(n=count)
    )
    texts.addWidget(make_label(title, color=theme.slate_900, size=14, bold=True))
    texts.addWidget(
        _text(tr("Avec leurs sources et ce qui les contredit."), theme.slate_500, size=12)
    )
    row.addLayout(texts, 1)
    see = make_button(tr("Voir"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
    see.clicked.connect(lambda: on_open())
    row.addWidget(see)
    return card


def doubt_text(argument: ArgumentItem) -> str:
    """Phrase d'un argument contre une idée, avec son chiffre."""
    value = argument.value
    if value is None:
        is_debt = argument.doubt == "heavy_debt"
        return tr(_DEBT_WITHOUT_PROFIT if is_debt else DOUBT_TEXTS[argument.doubt])
    return tr(DOUBT_TEXTS[argument.doubt]).format(
        percent=percent(value, signed=True), fall=percent(abs(value)), years=_number(value, 1)
    )


def percent(share: float, *, signed: bool = False, decimals: int = 0) -> str:
    """Part écrite en pourcentage, comme « +25 % ».

    Args:
        share: 0,25 pour 25 %.
        signed: Écrit aussi le signe d'une hausse.
        decimals: Chiffres après la virgule.
    """
    return tr("{n}\u202f%").format(n=_number(share * 100, decimals, signed=signed))


def _number(value: float, decimals: int, *, signed: bool = False) -> str:
    rounded = round(value, decimals)
    digits = QLocale(translator.language).toString(float(abs(rounded)), "f", decimals)
    sign = "−" if rounded < 0 else "+" if signed and rounded > 0 else ""
    return f"{sign}{digits}"


def _price(amount: float, currency: str) -> str:
    return QLocale(translator.language).toCurrencyString(amount, _SYMBOLS[currency], 2)


def _sales(amount: float, currency: str) -> str:
    if amount >= _BILLION:
        return tr("{n} Md {currency}").format(n=_number(amount / _BILLION, 1), currency=currency)
    return tr("{n} M {currency}").format(n=_number(amount / _MILLION, 0), currency=currency)


def _name(name: str) -> str:
    """Nom sur une ligne : la SEC y laisse des espaces insécables ou doublés."""
    return " ".join(name.split())


def _text(text: str, color: str, *, size: int = 13, bold: bool = False) -> QLabel:
    label = make_label(text, color=color, size=size, bold=bold)
    label.setWordWrap(True)
    return label


def _column(card: QWidget, spacing: int = 10) -> QVBoxLayout:
    layout = QVBoxLayout(card)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(spacing)
    return layout


class IdeasPage(QWidget):
    """Les idées du moment, comment elles ont été trouvées, et ce que les autres sont devenues."""

    def __init__(self, theme: Theme, ideas: IdeasControls) -> None:
        """Construit la page. Elle se met à jour seule quand le module change.

        Args:
            theme: Thème actif.
            ideas: Le module.
        """
        super().__init__()
        self._theme, self._ideas = theme, ideas
        self._shows_all_tracked = False
        style_frame(self, "ui-ideas-page", f"background-color: {theme.bg_app};")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(32, 28, 32, 32)
        self._layout.setSpacing(18)
        subtitle = tr(
            "Des sociétés dont les ventes montent fort et dont l'action a beaucoup baissé, sans "
            "raison visible dans ce qu'Iris a pu lire. À étudier, pas à acheter les yeux fermés."
        )
        self._layout.addWidget(build_page_header(theme, tr("Idées"), subtitle))
        self._layout.addWidget(_text(tr(DISCLAIMER), theme.slate_600, size=12))
        self._body = QWidget()
        self._layout.addWidget(self._body)
        self._layout.addStretch(1)
        self._show()
        ideas.changed.connect(self._show)

    def _show(self) -> None:
        """Remplace tout ce qui est sous l'en-tête."""
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(18)
        book = self._ideas.book
        if self._ideas.status is ModuleStatus.PAUSED:
            layout.addWidget(self._paused())
        elif book is None:
            layout.addWidget(self._nothing_received())
        else:
            for widget in self._received(book):
                layout.addWidget(widget)
        self._layout.replaceWidget(self._body, body)
        # `replaceWidget` ne détruit pas l'ancien contenu, qui resterait affiché par-dessus.
        self._body.hide()
        self._body.deleteLater()
        self._body = body

    def _paused(self) -> QWidget:
        button = make_button(tr("Activer"), bg=self._theme.teal, fg=self._theme.white)
        button.clicked.connect(lambda: self._ideas.set_enabled(True))
        return self._message(
            tr("Portfolio est en pause"), tr("Iris ne va plus chercher d'idées."), button
        )

    def _nothing_received(self) -> QWidget:
        if self._ideas.status is ModuleStatus.STARTING:
            return self._message(tr("Iris va chercher les idées…"), "")
        return self._message(
            tr("Pas encore d'idées"),
            tr(
                "Iris n'a rien reçu pour l'instant. Il réessaiera tout seul dans quelques heures, "
                "si ton ordinateur est connecté à Internet."
            ),
        )

    def _received(self, book: BookItem) -> list[QWidget]:
        record = self._ideas.record
        shown = [self._idea_card(idea, book) for idea in self._ideas.ideas]
        self._ideas.mark_seen()
        if record.failed:
            shown = [self._failure()]
        elif self._ideas.is_outdated:
            shown = [self._outdated(book)]
        elif not shown:
            shown = [self._nothing_solid()]
        blocks = [] if record.failed else [self._choices(), self._search(book)]
        return [*shown, *blocks, self._record(book, record), self._notices()]

    # ─── Sans idée à montrer ──────────────────────────────────────────────────

    def _message(self, title: str, text: str, button: QWidget | None = None) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = _column(card)
        layout.addWidget(make_label(title, color=theme.slate_900, size=16, bold=True))
        if text:
            layout.addWidget(_text(text, theme.slate_600))
        if button is not None:
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def _nothing_solid(self) -> QWidget:
        text = (
            tr("Aucune idée dans tes choix en ce moment. C'est normal : Iris préfère se taire.")
            if self._ideas.chosen_themes or self._ideas.chosen_regions
            else tr("Aucune société n'a passé le tri. C'est normal : Iris préfère se taire.")
        )
        return self._message(tr("Rien de solide cette semaine"), text)

    def _outdated(self, book: BookItem) -> QWidget:
        text = tr(
            "Les derniers cours reçus datent du {day}. Les idées reviendront avec des cours plus "
            "récents."
        )
        return self._message(
            tr("Des cours trop vieux"), text.format(day=long_date(book.prices_until))
        )

    def _failure(self) -> QWidget:
        return self._message(
            tr("Iris ne propose plus d'idées"),
            tr(
                "Suivies pendant un an, elles n'ont pas fait mieux qu'un simple fonds qui achète "
                "le monde entier. Le bilan complet reste affiché ici."
            ),
        )

    # ─── Une idée ─────────────────────────────────────────────────────────────

    def _idea_card(self, idea: IdeaItem, book: BookItem) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = _column(card, spacing=14)
        top = QHBoxLayout()
        top.setSpacing(8)
        name = make_label(_name(idea.name), color=theme.slate_900, size=17, bold=True)
        top.addWidget(name)
        country = country_name(idea.country) if idea.country else tr("États-Unis")
        for text in (idea.ticker, country, tr(THEME_LABELS[idea.theme])):
            top.addWidget(make_pill(text, fg=theme.slate_600, bg=theme.slate_100, size=11))
        top.addStretch(1)
        layout.addLayout(top)
        layout.addLayout(self._facts(idea))
        layout.addWidget(self._against(idea))
        layout.addLayout(self._what_next(idea))
        neighbours = self._neighbours(idea, book)
        if neighbours:
            layout.addWidget(_text(neighbours, theme.slate_600, size=12))
        layout.addWidget(self._sources(idea))
        return card

    def _facts(self, idea: IdeaItem) -> QGridLayout:
        facts = [
            (
                tr("Ventes"),
                tr(SALES_TEXTS[idea.market]).format(
                    amount=_sales(idea.revenue, idea.currency),
                    day=long_date(idea.period_end),
                    growth=percent(idea.growth, signed=True),
                    before=percent(idea.growth_before, signed=True),
                ),
            ),
            (
                tr("Action"),
                tr("{price} le {day}, soit {fall} depuis les {high} du {high_day}.").format(
                    price=_price(idea.price, self._ideas.currency),
                    day=long_date(idea.price_day),
                    fall=percent(idea.fall),
                    high=_price(idea.high, self._ideas.currency),
                    high_day=long_date(idea.high_day),
                ),
            ),
            (
                tr("Marge"),
                tr(MARGIN_TEXTS[idea.market]).format(
                    margin=percent(idea.margin, decimals=1),
                    before=percent(idea.margin_before, decimals=1),
                ),
            ),
        ]
        if idea.backlog_growth is not None:
            backlog = tr("{growth} sur un an pour celles qui restent à livrer.")
            growth = percent(idea.backlog_growth, signed=True)
            facts.append((tr("Commandes"), backlog.format(growth=growth)))
        if idea.guidance_raised:
            facts.append((tr("Direction"), tr("Elle dit avoir relevé ses prévisions.")))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        grid.setColumnMinimumWidth(0, _FACT_LABEL_PX)
        grid.setColumnStretch(1, 1)
        for row, (label, text) in enumerate(facts):
            title = make_label(label, color=self._theme.slate_500, size=13)
            grid.addWidget(title, row, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(_text(text, self._theme.slate_900), row, 1)
        return grid

    def _against(self, idea: IdeaItem) -> QWidget:
        """Ce qui contredit l'idée, aussi visible que l'idée elle-même."""
        theme = self._theme
        box = QWidget()
        style_frame(
            box,
            "ui-idea-against",
            f"background-color: {theme.amber_surface};"
            f" border: 1px solid {theme.amber_surface_border}; border-radius: 10px;",
        )
        layout = QVBoxLayout(box)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        title = tr("Ce qui contredit cette idée")
        layout.addWidget(make_label(title, color=theme.amber_dark, size=12, bold=True))
        for index, argument in enumerate(idea.arguments):
            is_strongest = index == 0
            layout.addWidget(_text(doubt_text(argument), theme.slate_900, bold=is_strongest))
        return box

    def _what_next(self, idea: IdeaItem) -> QVBoxLayout:
        theme = self._theme
        layout = QVBoxLayout()
        layout.setSpacing(4)
        title = tr("Ce qui prouverait qu'elle est fausse")
        layout.addWidget(make_label(title, color=theme.slate_500, size=12, bold=True))
        text = tr(PROOF_TEXTS[idea.market]).format(
            growth=percent(idea.least_growth), day=long_date(idea.next_accounts_by)
        )
        layout.addWidget(_text(text, theme.slate_900))
        return layout

    def _neighbours(self, idea: IdeaItem, book: BookItem) -> str:
        """Prévient que plusieurs idées du tri ne sont qu'un seul pari."""
        close = [
            # En Asie, le code en bourse est un nombre, qui ne dit rien à personne.
            _name(other.name) if other.ticker.isdecimal() else other.ticker
            for other in book.ideas
            if other.company in idea.moves_with
        ]
        if not close:
            return ""
        names = ", ".join(close[:_MOST_NEIGHBOURS_NAMED])
        if len(close) > _MOST_NEIGHBOURS_NAMED:
            more = len(close) - _MOST_NEIGHBOURS_NAMED
            names = tr("{names} et {n} autres").format(names=names, n=more)
        return tr(
            "Même pari que {names} : ces actions bougent en partie ensemble, ou manquent de passé "
            "commun pour le savoir."
        ).format(names=names)

    def _sources(self, idea: IdeaItem) -> QLabel:
        """Documents officiels, à un clic, et origine du cours et des chiffres."""
        color = self._theme.teal

        def link(text: str, day: date | None, address: str) -> str:
            if day is None:
                return ""
            shown = escape(tr(text).format(day=long_date(day)))
            return f'<a href="{escape(address)}" style="color: {color}">{shown}</a>'

        accounts = link("ses comptes du {day}", idea.accounts_day, idea.accounts_source)
        announcement = link("son annonce du {day}", idea.announcement_day, idea.announcement_source)
        if idea.market == _AMERICAN:
            parts = [tr("D'après {accounts} et {announcement}.")]
        else:
            parts = [
                tr("Chiffres relevés par Sparcero. Document officiel : {accounts}.")
                if accounts
                else tr("Chiffres relevés par Sparcero, sans lien public ni date de sortie.")
            ]
            if announcement:
                parts.append(tr("À lire aussi, car Iris ne l'a pas lue : {announcement}."))
        parts.append(
            tr("Cours : Sparcero, convertis au taux de la Banque centrale européenne.")
            if self._ideas.currency == _DOLLAR
            else tr("Cours : Sparcero.")
        )
        text = escape(" ".join(parts)).format(accounts=accounts, announcement=announcement)
        label = _text("", self._theme.slate_500, size=11)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setText(text)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        label.setOpenExternalLinks(True)
        return label

    # ─── Choix et tri ─────────────────────────────────────────────────────────

    def _choices(self) -> QWidget:
        """Parties du monde, thèmes et devise : la liste publiée, elle, ne change pas."""
        theme, ideas = self._theme, self._ideas
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = _column(card)
        layout.addWidget(make_label(tr("Tes marchés"), color=theme.slate_900, size=14, bold=True))
        note = tr("Choisis ce qui t'intéresse. Sans choix, Iris montre tout.")
        layout.addWidget(_text(note, theme.slate_500, size=12))
        layout.addLayout(
            self._chips(REGION_LABELS, ideas.regions, ideas.chosen_regions, ideas.choose_region)
        )
        layout.addWidget(make_label(tr("Tes thèmes"), color=theme.slate_900, size=14, bold=True))
        layout.addLayout(
            self._chips(THEME_LABELS, ideas.themes, ideas.chosen_themes, ideas.choose_theme)
        )
        title = tr("Ta devise pour les cours")
        layout.addWidget(make_label(title, color=theme.slate_900, size=14, bold=True))
        layout.addLayout(
            self._chips(
                CURRENCY_LABELS,
                ideas.currencies,
                {ideas.chosen_currency},
                # Une devise est toujours choisie : recliquer dessus ne l'enlève pas.
                lambda currency, _: ideas.choose_currency(currency),
            )
        )
        layout.addWidget(_text(self._currency_note(), theme.slate_500, size=12))
        return card

    def _currency_note(self) -> str:
        if self._ideas.currency != self._ideas.chosen_currency:
            return tr("Iris n'a pas encore reçu les taux du dollar : les cours restent en euros.")
        if self._ideas.currency == _DOLLAR:
            return tr(
                "Chaque cours est converti au taux officiel de son jour. Les baisses et les gains "
                "changent donc un peu, car le dollar bouge aussi. Le tri et le bilan se font "
                "toujours en euros, pour rester les mêmes pour tout le monde."
            )
        return tr("Les cours viennent de bourses européennes, où ils sont en euros.")

    def _chips(
        self,
        labels: Mapping[str, str],
        keys: Sequence[str],
        chosen: Collection[str],
        choose: Callable[[str, bool], None],
    ) -> QGridLayout:
        grid = QGridLayout()
        grid.setSpacing(8)
        for index, key in enumerate(keys):
            chip = self._chip(tr(labels[key]), key in chosen)
            chip.toggled.connect(lambda on, key=key: choose(key, on))
            grid.addWidget(chip, index // _CHOICES_PER_ROW, index % _CHOICES_PER_ROW)
        return grid

    def _chip(self, text: str, is_chosen: bool) -> QPushButton:
        theme = self._theme
        chip = make_button(
            text,
            bg=theme.teal if is_chosen else theme.bg_card,
            fg=theme.white if is_chosen else theme.slate_600,
            border=theme.teal if is_chosen else theme.slate_200,
        )
        chip.setCheckable(True)
        chip.setChecked(is_chosen)
        return chip

    def _search(self, book: BookItem) -> QWidget:
        """Le tri, étape par étape : la même règle pour toutes les sociétés d'un marché."""
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = _column(card)
        layout.addWidget(
            make_label(tr("Comment Iris a cherché"), color=theme.slate_900, size=14, bold=True)
        )
        note = tr("Tri du {day}, avec les cours jusqu'au {prices}.").format(
            day=long_date(book.searched_on), prices=long_date(book.prices_until)
        )
        layout.addWidget(_text(note, theme.slate_500, size=12))
        for market in (_AMERICAN, _WORLD):
            title = tr(MARKET_TITLES[market])
            layout.addWidget(make_label(title, color=theme.slate_700, size=13, bold=True))
            if market in book.steps:
                kept = sum(idea.market == market for idea in book.ideas)
                self._add_steps(layout, market, book.steps[market], kept)
            else:
                missing = tr("Des données ont manqué ce jour-là : aucune idée n'y a été cherchée.")
                layout.addWidget(_text(missing, theme.slate_700, size=12))
        limits = tr(
            "Iris ne lit ni la presse, ni les décisions de justice ou des autorités : la raison "
            "d'une baisse peut s'y trouver."
        )
        layout.addWidget(_text(limits, theme.slate_500, size=12))
        return card

    def _add_steps(self, layout: QVBoxLayout, market: str, steps: StepsItem, kept: int) -> None:
        theme = self._theme
        # Hors des États-Unis, la chute est cherchée avant la croissance.
        both = (
            (steps.growing, steps.fallen) if market == _AMERICAN else (steps.fallen, steps.growing)
        )
        labels = (*STEP_LABELS[market], "sans raison visible")
        row = QHBoxLayout()
        row.setSpacing(16)
        for count, label in zip((steps.examined, *both, kept), labels, strict=True):
            block = QVBoxLayout()
            block.setSpacing(0)
            number = make_label(_number(count, 0), color=theme.slate_900, size=22, bold=True)
            block.addWidget(number)
            block.addWidget(
                _text(tr(label), theme.slate_500, size=12), 1, Qt.AlignmentFlag.AlignTop
            )
            row.addLayout(block, 1)
        layout.addLayout(row)
        reasons = sorted(steps.obstacles.items(), key=lambda reason: (-reason[1], reason[0]))
        if reasons:
            title = tr("Ce qui a écarté les autres (parfois plusieurs raisons à la fois) :")
            layout.addWidget(_text(title, theme.slate_500, size=12))
            listed = " · ".join(f"{tr(OBSTACLE_LABELS[key])} ({count})" for key, count in reasons)
            layout.addWidget(_text(listed, theme.slate_700, size=12))
        layout.addWidget(_text(tr(COVERAGE_TEXTS[market]), theme.slate_500, size=12))

    # ─── Bilan ────────────────────────────────────────────────────────────────

    def _record(self, book: BookItem, record: RecordItem) -> QWidget:
        """Ce que toutes les idées sont devenues. Aucune n'est retirée."""
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = _column(card)
        title = tr("Ce que les idées sont devenues")
        layout.addWidget(make_label(title, color=theme.slate_900, size=14, bold=True))
        layout.addWidget(_text(record_text(record), theme.slate_700))
        if not book.tracked:
            return card
        newest = [*reversed(book.tracked)]
        shown = newest if self._shows_all_tracked else newest[:_RECENT_TRACKED]
        layout.addLayout(self._table(shown))
        if len(shown) < len(newest):
            text = tr("Voir les {n} idées").format(n=len(newest))
            button = make_button(text, bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
            button.clicked.connect(self._show_all_tracked)
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        note = tr(
            "Toutes les idées du tri sont suivies un an, pas seulement les trois affichées. Le "
            "fonds Monde achète plus de mille grandes sociétés. L'action est comptée sans ses "
            "dividendes."
        )
        notes = [note]
        if any(idea.is_worst_case for idea in shown):
            notes.append(
                tr(
                    "« Au pire » : le cours a sauté sans qu'Iris sache pourquoi. Dans le doute, "
                    "une chute est comptée, une hausse ne l'est pas."
                )
            )
        if any(idea.is_stale for idea in shown):
            notes.append(
                tr("Avec une date : Iris n'a plus reçu de cours de cette action depuis ce jour-là.")
            )
        layout.addWidget(_text("\n".join(notes), theme.slate_500, size=11))
        return card

    def _show_all_tracked(self) -> None:
        self._shows_all_tracked = True
        self._show()

    def _table(self, tracked: Sequence[TrackedItem]) -> QGridLayout:
        theme = self._theme
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(7)
        grid.setColumnStretch(0, 1)
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        titles = ("Société", "Trouvée le", "Ventes", "Comptes suivants", "Action", "Fonds Monde")
        for column, title in enumerate(titles):
            label = make_label(tr(title), color=theme.slate_500, size=11, bold=True)
            grid.addWidget(label, 0, column, right if column else Qt.AlignmentFlag.AlignLeft)
        for row, idea in enumerate(tracked, start=1):
            fund = "–" if idea.fund_gain is None else percent(idea.fund_gain, signed=True)
            answer, color = self._answer(idea)
            grid.addWidget(_text(f"{_name(idea.name)} ({idea.ticker})", theme.slate_900), row, 0)
            for column, (text, shade) in enumerate(
                (
                    (long_date(idea.found_on), theme.slate_600),
                    (percent(idea.growth, signed=True), theme.slate_900),
                    (answer, color),
                    (gain_text(idea), theme.slate_900),
                    (fund, theme.slate_900),
                ),
                start=1,
            ):
                grid.addWidget(make_label(text, color=shade, size=13), row, column, right)
        return grid

    def _answer(self, idea: TrackedItem) -> tuple[str, str]:
        """Ce que les comptes suivants ont dit de l'idée, et sa couleur."""
        theme = self._theme
        if idea.next_period_end is None:
            return tr("pas encore sortis"), theme.slate_500
        if idea.next_growth is None:
            return tr("pas calculables"), theme.slate_500
        growth = percent(idea.next_growth, signed=True)
        if idea.held:
            return tr("{growth}, tenu").format(growth=growth), theme.green_dark
        return tr("{growth}, raté").format(growth=growth), theme.red

    def _notices(self) -> QWidget:
        """Mentions des fournisseurs, mot pour mot : ils les demandent partout."""
        return _text("\n".join(self._ideas.notices), self._theme.slate_500, size=10)


def gain_text(idea: TrackedItem) -> str:
    """Résultat d'une idée passée, avec ce qui le rend incertain."""
    text = percent(idea.gain, signed=True)
    if idea.is_worst_case:
        text = tr("{gain} au pire").format(gain=text)
    if idea.is_stale:
        text = tr("{gain}, au {day}").format(gain=text, day=long_date(idea.measured_on))
    return text


def record_text(record: RecordItem) -> str:
    """Résume le bilan, sans jamais conclure trop tôt."""
    if not record.issued:
        return tr("Aucune idée n'est encore sortie.")
    found = tr("Idées trouvées depuis le début : {n}.").format(n=record.issued)
    answered = (
        tr("Comptes suivants connus pour {n} : la croissance a tenu {held} fois.").format(
            n=record.answered, held=record.held
        )
        if record.answered
        else tr("Aucune société n'a encore publié ses comptes suivants.")
    )
    if record.lead is None:
        judged = tr("Aucune n'a encore été suivie un an.")
    else:
        judged = tr(
            "Suivies un an : {n}, dont {ahead} qui ont fait mieux que le fonds Monde. Écart moyen "
            "avec lui, en euros : {points} points."
        ).format(
            n=record.judged, ahead=record.ahead, points=_number(record.lead * 100, 1, signed=True)
        )
    uncertain = (
        tr("Résultat incertain pour {n}, compté quand même.").format(n=record.uncertain)
        if record.uncertain
        else ""
    )
    chance = (
        ""
        if record.is_conclusive
        else tr("C'est encore trop peu pour conclure : la chance peut tout expliquer.")
    )
    return " ".join(filter(None, (found, answered, judged, uncertain, chance)))
