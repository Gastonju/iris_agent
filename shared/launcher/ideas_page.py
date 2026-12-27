"""Onglet « Sociétés à étudier » du Portfolio, et ce que celles d'avant sont devenues.

Une société n'est jamais montrée seule : les arguments contre elle, la date des chiffres et leurs
documents sont sur la même carte, sans clic. Aucun classement. Les phrases sont écrites ici, les
faits viennent du module, qui appelle « idée » une société sortie du tri.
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
from shared.launcher.module_screen import build_paused_card, module_tile
from shared.launcher.press_links import make_company_press
from shared.launcher.qml_data_adapter import TileStatus
from shared.launcher.securities_controls import PortfolioControls
from shared.launcher.widgets import (
    Card,
    build_message_card,
    fill_card,
    make_button,
    make_chip,
    make_label,
    make_paragraph,
    make_pill,
    make_rich_text,
    style_frame,
    swap_widget,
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
# Résultat de `python -m scripts.check_ideas`, le 27 décembre 2026. À refaire si le tri change.
PAST_WARNING = (
    "À savoir avant de lire : Iris a refait ce tri sur le passé, mois par mois, de 2012 à 2025. "
    "Sur les 106 sociétés américaines trouvées, 36 seulement ont fait mieux, un an après, qu'un "
    "fonds qui suit les 500 plus grandes. En moyenne, elles ont fait 15 points de moins (marge "
    "d'erreur : de 5 à 26), et une sur cinq a perdu la moitié de sa valeur. Avec les dividendes, "
    "l'écart serait un peu plus grand. Ce sont des sociétés à étudier, pas de bonnes affaires."
)
SHORT_PAST_WARNING = (
    "Refait sur le passé, ce tri a donné en moyenne de moins bons résultats qu'un fonds large. Ce "
    "sont des sociétés à étudier, pas de bonnes affaires."
)
_PAST_LIMITS = (
    "Le tri refait sur le passé n'avait ni les annonces de résultats, ni les sociétés des "
    "autres pays. Les dividendes ne sont comptés ni pour ces sociétés, ni pour le fonds."
)
REGION_LABELS = {
    "united_states": "États-Unis",
    "france": "France",
    "europe": "Reste de l'Europe",
    "asia": "Asie",
    "elsewhere": "Reste du monde",
}
_AT_HOME = "united_states"
_RARE_ELSEWHERE = (
    "Hors des États-Unis, Iris trouve des sociétés, mais presque jamais le document officiel qu'il "
    "exige pour les montrer. Il les suit seulement dans le bilan."
)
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
CURRENCY_LABELS = {
    _EURO: "Euro",
    _DOLLAR: "Dollar américain",
    "GBP": "Livre sterling",
    "CHF": "Franc suisse",
    "JPY": "Yen",
    "CAD": "Dollar canadien",
    "AUD": "Dollar australien",
    "CNY": "Yuan",
}
# Les autres monnaies s'écrivent avec leur code : « $ » désigne déjà le dollar américain.
_SYMBOLS = {_EURO: "€", _DOLLAR: "$", "GBP": "£"}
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
        "Toutes les sociétés du même métier baissent : la moitié ont perdu {fall} ou plus. La "
        "raison ne vient peut-être pas d'elle."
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
    "needs_update": (
        "Il y a un argument de plus contre cette société, que cette version d'Iris ne sait pas "
        "lire. Mets Iris à jour."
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
TRACKED_TITLES = (
    "Société",
    "Trouvée le",
    "Ventes",
    "Comptes suivants",
    "Action depuis",
    "Fonds Monde depuis",
)
COVERAGE_TEXTS = {
    _AMERICAN: (
        "Iris lit les sociétés cotées aux États-Unis qui publient leurs comptes chaque trimestre "
        "et dont l'action s'échange aussi en Europe, et leurs annonces de résultats."
    ),
    _WORLD: (
        "Iris part des actions qui ont un cours en euros, et lit les comptes de celles qui ont "
        "beaucoup baissé, 300 au plus : les moins échangées sont laissées de côté. Ces chiffres "
        "sont relevés par Sparcero dans les rapports, chaque semestre. Iris n'y lit aucune annonce."
    ),
}


def ideas_tile(ideas: IdeasControls) -> TileStatus:
    """Ce qu'affiche la tuile de l'Accueil."""
    tile, count = module_tile(ideas.status), len(ideas.ideas)
    if not count:
        return tile
    label = tr("société à étudier") if count == 1 else tr("sociétés à étudier")
    return replace(tile, metric=str(count), metric_label=label)


def build_new_ideas_card(
    theme: Theme, ideas: IdeasControls, on_open: Callable[[], None]
) -> QWidget | None:
    """Prévient sur l'Accueil qu'il y a du nouveau, `None` si tout a été vu.

    Aucun nom ici : une société n'est montrée qu'avec les arguments contre elle.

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
        tr("Une nouvelle société à étudier")
        if count == 1
        else tr("{n} nouvelles sociétés à étudier").format(n=count)
    )
    texts.addWidget(make_label(title, color=theme.slate_900, size=14, bold=True))
    texts.addWidget(
        make_paragraph(tr("Avec leurs sources et les arguments contre."), theme.slate_500, size=12)
    )
    row.addLayout(texts, 1)
    see = make_button(tr("Voir"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
    see.clicked.connect(lambda: on_open())
    row.addWidget(see)
    return card


def doubt_text(argument: ArgumentItem) -> str:
    """Phrase d'un argument contre une société, avec son chiffre."""
    value = argument.value
    if value is None:
        is_debt = argument.doubt == "heavy_debt"
        return tr(_DEBT_WITHOUT_PROFIT if is_debt else DOUBT_TEXTS[argument.doubt])
    return tr(DOUBT_TEXTS[argument.doubt]).format(
        percent=percent(value, signed=True), fall=percent(abs(value)), years=number(value, 1)
    )


def percent(share: float, *, signed: bool = False, decimals: int = 0) -> str:
    """Part écrite en pourcentage, comme « +25 % ».

    Args:
        share: 0,25 pour 25 %.
        signed: Écrit aussi le signe d'une hausse.
        decimals: Chiffres après la virgule.
    """
    return tr("{n}\u202f%").format(n=number(share * 100, decimals, signed=signed))


def number(value: float, decimals: int, *, signed: bool = False) -> str:
    """Nombre écrit comme dans la langue de la personne.

    Args:
        value: Le nombre.
        decimals: Chiffres après la virgule.
        signed: Écrit aussi le signe d'un nombre positif.
    """
    rounded = round(value, decimals)
    digits = QLocale(translator.language).toString(float(abs(rounded)), "f", decimals)
    sign = "−" if rounded < 0 else "+" if signed and rounded > 0 else ""
    return f"{sign}{digits}"


def money(amount: float, currency: str, decimals: int = 2, *, signed: bool = False) -> str:
    """Somme écrite comme dans la langue de la personne, avec sa devise.

    Args:
        amount: La somme.
        currency: Sa devise, en trois lettres.
        decimals: Chiffres après la virgule.
        signed: Écrit aussi le signe d'un gain.
    """
    rounded, symbol = round(amount, decimals), _SYMBOLS.get(currency, f"{currency} ")
    text = QLocale(translator.language).toCurrencyString(float(abs(rounded)), symbol, decimals)
    sign = "−" if rounded < 0 else "+" if signed and rounded > 0 else ""
    return f"{sign}{text}".strip()


def big_money(amount: float, currency: str) -> str:
    """Grosse somme en milliards ou en millions, comme « 12,3 Md USD ».

    Args:
        amount: La somme.
        currency: Sa devise, en trois lettres.
    """
    if abs(amount) >= _BILLION:
        return tr("{n} Md {currency}").format(n=number(amount / _BILLION, 1), currency=currency)
    # Une petite société vend parfois moins de dix millions : une décimale compte alors.
    decimals = 0 if abs(amount) >= 10 * _MILLION else 1
    return tr("{n} M {currency}").format(n=number(amount / _MILLION, decimals), currency=currency)


def one_line(name: str) -> str:
    """Nom sur une ligne : la SEC y laisse des espaces insécables ou doublés."""
    return " ".join(name.split())


def idea_country(idea: IdeaItem) -> str:
    """Pays d'une société, dans la langue de la personne."""
    return country_name(idea.country) if idea.country else tr("États-Unis")


def why_no_idea(ideas: IdeasControls) -> tuple[str, str] | None:
    """Pourquoi aucune société n'est montrée : un titre et une phrase, `None` s'il y en a une.

    Args:
        ideas: Le module, allumé.
    """
    if ideas.book is None:
        if ideas.status is ModuleStatus.STARTING:
            return tr("Iris va chercher les sociétés à étudier…"), ""
        return tr("Rien à étudier pour l'instant"), tr(
            "Iris n'a rien reçu pour l'instant. Il réessaiera tout seul dans quelques heures, "
            "si ton ordinateur est connecté à Internet."
        )
    if ideas.stopped_on is not None:
        return tr("Iris ne montre plus de sociétés à étudier"), tr(
            "Décidé le {day} : suivies pendant un an, elles n'avaient pas fait mieux qu'un simple "
            "fonds qui achète le monde entier. Leur bilan complet reste affiché dans « Sociétés à "
            "étudier »."
        ).format(day=long_date(ideas.stopped_on))
    if ideas.is_outdated:
        return tr("Des cours trop vieux"), tr(
            "Les derniers cours reçus datent du {day}. Les sociétés à étudier reviendront avec des "
            "cours plus récents."
        ).format(day=long_date(ideas.book.prices_until))
    if ideas.ideas:
        return None
    if ideas.chosen_themes or ideas.chosen_regions:
        text = tr("Aucune société dans tes choix en ce moment. C'est normal.")
        if ideas.chosen_regions and _AT_HOME not in ideas.chosen_regions:
            text += f" {tr(_RARE_ELSEWHERE)}"
    elif ideas.book.ideas:
        text = tr(
            "Des sociétés ont passé le tri, mais il leur manque un document officiel ou un "
            "argument précis contre elles : sans l'un des deux, tu ne pourrais pas juger."
        )
    else:
        text = tr("Aucune société n'a passé le tri. C'est normal : Iris préfère se taire.")
    return tr("Rien à étudier cette semaine"), text


def make_sources(theme: Theme, idea: IdeaItem, currency: str) -> QLabel:
    """Documents officiels d'une société, à un clic, et origine du cours et des chiffres.

    Args:
        theme: Thème actif.
        idea: La société.
        currency: Devise des cours affichés.
    """

    def link(text: str, day: date | None, address: str) -> str:
        if day is None:
            return ""
        shown = escape(tr(text).format(day=long_date(day)))
        return f'<a href="{escape(address)}" style="color: {theme.teal}">{shown}</a>'

    accounts = link("ses comptes du {day}", idea.accounts_day, idea.accounts_source)
    announcement = link("son annonce du {day}", idea.announcement_day, idea.announcement_source)
    if idea.market == _AMERICAN:
        parts = [tr("D'après {accounts} et {announcement}.")]
    else:
        parts = [tr("Chiffres relevés par Sparcero. Document officiel : {accounts}.")]
        if announcement:
            parts.append(tr("À lire aussi, car Iris ne l'a pas lue : {announcement}."))
    parts.append(
        tr("Cours : Sparcero, convertis au taux de la Banque centrale européenne.")
        if currency == _DOLLAR
        else tr("Cours : Sparcero.")
    )
    text = escape(" ".join(parts)).format(accounts=accounts, announcement=announcement)
    return make_rich_text(text, theme.slate_500, size=11)


class IdeasPage(QWidget):
    """Les sociétés à étudier, comment Iris a cherché, et ce que les autres sont devenues."""

    def __init__(
        self, theme: Theme, ideas: PortfolioControls, on_company: Callable[[str], None]
    ) -> None:
        """Construit la page. Elle se met à jour seule quand le module change.

        Args:
            theme: Thème actif.
            ideas: Le module.
            on_company: Appelé avec le code d'une société dont voir la fiche.
        """
        super().__init__()
        self._theme, self._ideas, self._on_company = theme, ideas, on_company
        self._shows_all_tracked = self._shows_choices = False
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._body = QWidget()
        self._layout.addWidget(self._body)
        self._layout.addStretch(1)
        self._show()
        ideas.changed.connect(self._show)
        ideas.companies.changed.connect(self._show)
        if ideas.status is not ModuleStatus.PAUSED:
            ideas.companies.open()

    def _show(self) -> None:
        """Remplace tout ce qui est sous l'en-tête."""
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        book = self._ideas.book
        if self._ideas.status is ModuleStatus.PAUSED:
            text = tr("Iris ne va plus chercher de sociétés à étudier.")
            layout.addWidget(build_paused_card(self._theme, self._ideas, text))
        elif book is None:
            layout.addWidget(
                build_message_card(self._theme, *(why_no_idea(self._ideas) or ("", "")))
            )
        else:
            for widget in self._received(book):
                layout.addWidget(widget)
        self._body = swap_widget(self._layout, self._body, body)

    def _received(self, book: BookItem) -> list[QWidget]:
        record, theme = self._ideas.record, self._theme
        why = why_no_idea(self._ideas)
        shown = (
            [build_message_card(theme, *why)]
            if why
            else [self._idea_card(idea) for idea in self._ideas.ideas]
        )
        self._ideas.mark_seen()
        if self._ideas.stopped_on is not None:
            return [*shown, self._record(book, record), self._notices()]
        top = [self._filter_row()]
        if self._shows_choices:
            top.append(self._choices())
        if self._ideas.currency != self._ideas.chosen_currency:
            missing = tr("Iris cherche en euros et en dollars. Voici la liste en euros.")
            top.append(make_paragraph(missing, theme.amber_dark, bold=True))
        top.append(make_paragraph(tr(PAST_WARNING), theme.amber_dark))
        return [*top, *shown, self._search(book), self._record(book, record), self._notices()]

    # ─── Une société ──────────────────────────────────────────────────────────

    def _idea_card(self, idea: IdeaItem) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card, spacing=14)
        top = QHBoxLayout()
        top.setSpacing(8)
        name = make_label(one_line(idea.name), color=theme.slate_900, size=17, bold=True)
        top.addWidget(name)
        for text in (idea.ticker, idea_country(idea), tr(THEME_LABELS[idea.theme])):
            top.addWidget(make_pill(text, fg=theme.slate_600, bg=theme.slate_100, size=11))
        top.addStretch(1)
        layout.addLayout(top)
        layout.addLayout(self._facts(idea))
        layout.addWidget(self._against(idea))
        layout.addLayout(self._what_next(idea))
        neighbours = self._neighbours(idea)
        if neighbours:
            layout.addWidget(make_paragraph(neighbours, theme.slate_600, size=12))
        layout.addLayout(self._press(idea))
        layout.addWidget(make_sources(theme, idea, self._ideas.currency))
        if self._ideas.companies.knows(idea.company):
            sheet = make_button(
                tr("Voir sa fiche"), bg=theme.bg_card, fg=theme.teal, border=theme.slate_200
            )
            sheet.setAccessibleName(tr("Voir la fiche de {name}").format(name=one_line(idea.name)))
            sheet.clicked.connect(lambda: self._on_company(idea.company))
            layout.addWidget(sheet, 0, Qt.AlignmentFlag.AlignLeft)
        return card

    def _press(self, idea: IdeaItem) -> QVBoxLayout:
        """Ce que la presse dit de la société : la raison de la baisse est peut-être là."""
        theme, news = self._theme, self._ideas.news
        cited = news.companies.get(idea.company, ()) if news else ()
        layout = QVBoxLayout()
        layout.setSpacing(4)
        title = tr("Dans la presse cette semaine") if cited else tr("Dans la presse")
        layout.addWidget(make_label(title, color=theme.slate_500, size=12, bold=True))
        for label in make_company_press(theme, one_line(idea.name), cited):
            layout.addWidget(label)
        return layout

    def _facts(self, idea: IdeaItem) -> QGridLayout:
        facts = [
            (
                tr("Ventes"),
                tr(SALES_TEXTS[idea.market]).format(
                    amount=big_money(idea.revenue, idea.currency),
                    day=long_date(idea.period_end),
                    growth=percent(idea.growth, signed=True),
                    before=percent(idea.growth_before, signed=True),
                ),
            ),
            (
                tr("Action"),
                tr("{price} le {day}, soit {fall} depuis les {high} du {high_day}.").format(
                    price=money(idea.price, self._ideas.currency),
                    day=long_date(idea.price_day),
                    fall=percent(idea.fall),
                    high=money(idea.high, self._ideas.currency),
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
        if idea.traded_a_day is not None:
            traded = tr(
                "Environ {amount} par jour en Europe. Moins il y en a, moins ce cours est sûr."
            )
            amount = money(idea.traded_a_day, self._ideas.currency, 0)
            facts.append((tr("Échanges"), traded.format(amount=amount)))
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
            grid.addWidget(make_paragraph(text, self._theme.slate_900), row, 1)
        return grid

    def _against(self, idea: IdeaItem) -> QWidget:
        """Les arguments contre, aussi visibles que les chiffres qui ont fait sortir la société."""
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
        title = tr("Les arguments contre")
        layout.addWidget(make_label(title, color=theme.amber_dark, size=12, bold=True))
        for index, argument in enumerate(idea.arguments):
            is_strongest = index == 0
            layout.addWidget(
                make_paragraph(doubt_text(argument), theme.slate_900, bold=is_strongest)
            )
        return box

    def _what_next(self, idea: IdeaItem) -> QVBoxLayout:
        theme = self._theme
        layout = QVBoxLayout()
        layout.setSpacing(4)
        title = tr("Ce qui montrerait que sa croissance ne tient pas")
        layout.addWidget(make_label(title, color=theme.slate_500, size=12, bold=True))
        text = tr(PROOF_TEXTS[idea.market]).format(
            growth=percent(idea.least_growth), day=long_date(idea.next_accounts_by)
        )
        layout.addWidget(make_paragraph(text, theme.slate_900))
        return layout

    def _neighbours(self, idea: IdeaItem) -> str:
        """Prévient que plusieurs sociétés de la liste ne sont qu'un seul pari."""
        close = [
            # En Asie, le code en bourse est un nombre, qui ne dit rien à personne.
            one_line(other.name) if other.ticker.isdecimal() else other.ticker
            for other in self._ideas.ideas
            if other.company in idea.moves_with
        ]
        if not close:
            return ""
        names, more = ", ".join(close), len(close) - _MOST_NEIGHBOURS_NAMED
        # Pour une seule de plus, son nom est plus court que « et 1 autre ».
        if more > 1:
            named = ", ".join(close[:_MOST_NEIGHBOURS_NAMED])
            names = tr("{names} et {n} autres").format(names=named, n=more)
        return tr(
            "Même pari que {names} : ces actions bougent en partie ensemble, ou manquent de passé "
            "commun pour le savoir."
        ).format(names=names)

    # ─── Choix et tri ─────────────────────────────────────────────────────────

    def _filter_row(self) -> QWidget:
        """Ce que sont ces sociétés, et le bouton qui ouvre les choix."""
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        text = tr(
            "Leurs ventes montent fort, leur action a beaucoup baissé, et Iris n'a pas trouvé "
            "pourquoi. Dix au plus, par ordre alphabétique : ce n'est pas un classement."
        )
        layout.addWidget(make_paragraph(text, self._theme.slate_500), 1)
        count = len(self._ideas.chosen_regions) + len(self._ideas.chosen_themes)
        label = f"{tr('Filtrer')} ({count})" if count else tr("Filtrer")
        button = make_chip(self._theme, label, self._shows_choices)
        button.clicked.connect(self._toggle_choices)
        layout.addWidget(button)
        return row

    def _toggle_choices(self) -> None:
        self._shows_choices = not self._shows_choices
        self._show()

    def _choices(self) -> QWidget:
        """Parties du monde et thèmes. Aucun de ces choix ne change le tri."""
        theme, ideas = self._theme, self._ideas
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        layout.addWidget(make_label(tr("Tes marchés"), color=theme.slate_900, size=14, bold=True))
        note = tr("Choisis ce qui t'intéresse. Sans choix, Iris montre tout.")
        layout.addWidget(make_paragraph(note, theme.slate_500, size=12))
        layout.addWidget(make_paragraph(tr(_RARE_ELSEWHERE), theme.slate_500, size=12))
        layout.addLayout(
            self._chips(REGION_LABELS, ideas.regions, ideas.chosen_regions, ideas.choose_region)
        )
        layout.addWidget(make_label(tr("Tes thèmes"), color=theme.slate_900, size=14, bold=True))
        layout.addLayout(
            self._chips(THEME_LABELS, ideas.themes, ideas.chosen_themes, ideas.choose_theme)
        )
        return card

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
            chip = make_chip(self._theme, tr(labels[key]), key in chosen)
            chip.toggled.connect(lambda on, key=key: choose(key, on))
            grid.addWidget(chip, index // _CHOICES_PER_ROW, index % _CHOICES_PER_ROW)
        return grid

    def _search(self, book: BookItem) -> QWidget:
        """Le tri, étape par étape : la même règle pour toutes les sociétés d'un marché."""
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        layout.addWidget(
            make_label(tr("Comment Iris a cherché"), color=theme.slate_900, size=14, bold=True)
        )
        note = tr("Tri du {day}, avec les cours jusqu'au {prices}.").format(
            day=long_date(book.searched_on), prices=long_date(book.prices_until)
        )
        layout.addWidget(make_paragraph(note, theme.slate_500, size=12))
        for market in (_AMERICAN, _WORLD):
            title = tr(MARKET_TITLES[market])
            layout.addWidget(make_label(title, color=theme.slate_700, size=13, bold=True))
            if market in book.steps:
                kept = sum(idea.market == market for idea in book.ideas)
                self._add_steps(layout, market, book.steps[market], kept)
            else:
                missing = tr("Des données ont manqué ce jour-là : Iris n'y a rien cherché.")
                layout.addWidget(make_paragraph(missing, theme.slate_700, size=12))
        unproven = sum(not idea.can_be_shown for idea in book.ideas)
        if unproven:
            hidden = tr(
                "Sans raison visible mais pas montrées : {n}. Il leur manque un document officiel, "
                "ou un argument précis contre elles. Elles sont suivies dans le bilan, comme les "
                "autres."
            ).format(n=unproven)
            layout.addWidget(make_paragraph(hidden, theme.slate_700, size=12))
        limits = tr(
            "Iris lit des titres de presse, mais ni les articles, ni les décisions de justice ou "
            "des autorités : la raison d'une baisse peut s'y trouver."
        )
        currencies = tr(
            "Iris cherche une fois dans chaque devise. Le dollar bouge aussi, donc une baisse n'y "
            "a pas la même taille : les deux listes, et leurs bilans, peuvent différer."
        )
        for text in (limits, currencies, tr(_PAST_LIMITS)):
            layout.addWidget(make_paragraph(text, theme.slate_500, size=12))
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
            figure = make_label(number(count, 0), color=theme.slate_900, size=22, bold=True)
            block.addWidget(figure)
            block.addWidget(
                make_paragraph(tr(label), theme.slate_500, size=12), 1, Qt.AlignmentFlag.AlignTop
            )
            row.addLayout(block, 1)
        layout.addLayout(row)
        reasons = sorted(steps.obstacles.items(), key=lambda reason: (-reason[1], reason[0]))
        if reasons:
            title = tr("Ce qui a écarté les autres (parfois plusieurs raisons à la fois) :")
            layout.addWidget(make_paragraph(title, theme.slate_500, size=12))
            listed = " · ".join(f"{tr(OBSTACLE_LABELS[key])} ({count})" for key, count in reasons)
            layout.addWidget(make_paragraph(listed, theme.slate_700, size=12))
        layout.addWidget(make_paragraph(tr(COVERAGE_TEXTS[market]), theme.slate_500, size=12))

    # ─── Bilan ────────────────────────────────────────────────────────────────

    def _record(self, book: BookItem, record: RecordItem) -> QWidget:
        """Ce que toutes les sociétés trouvées sont devenues. Aucune n'est retirée."""
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card)
        title = tr("Ce que les sociétés trouvées sont devenues")
        layout.addWidget(make_label(title, color=theme.slate_900, size=14, bold=True))
        layout.addWidget(make_paragraph(record_text(record), theme.slate_700))
        if not book.tracked:
            return card
        newest = [*reversed(book.tracked)]
        shown = newest if self._shows_all_tracked else newest[:_RECENT_TRACKED]
        layout.addLayout(self._table(shown))
        if len(shown) < len(newest):
            text = tr("Voir les {n} sociétés").format(n=len(newest))
            button = make_button(text, bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200)
            button.clicked.connect(self._show_all_tracked)
            layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        note = tr(
            "Toutes les sociétés du tri sont suivies un an, pas seulement celles affichées. Le "
            "fonds Monde achète plus de mille grandes sociétés. L'action est comptée sans ses "
            "dividendes, alors que le fonds garde les siens : la comparaison est un peu sévère "
            "avec elle."
        )
        notes = [note]
        if any(idea.is_too_early for idea in shown):
            notes.append(
                tr(
                    "« Trop tôt » : aucun cours n'est encore sorti depuis qu'Iris a trouvé cette "
                    "société."
                )
            )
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
        layout.addWidget(make_paragraph("\n".join(notes), theme.slate_500, size=11))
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
        for column, title in enumerate(TRACKED_TITLES):
            label = make_label(tr(title), color=theme.slate_500, size=11, bold=True)
            grid.addWidget(label, 0, column, right if column else Qt.AlignmentFlag.AlignLeft)
        for row, idea in enumerate(tracked, start=1):
            fund = "–" if idea.fund_gain is None else percent(idea.fund_gain, signed=True)
            gain, shade_of_gain = gain_text(idea), theme.slate_900
            if idea.is_too_early:
                gain = fund = tr("trop tôt")
                shade_of_gain = theme.slate_500
            answer, color = self._answer(idea)
            grid.addWidget(
                make_paragraph(f"{one_line(idea.name)} ({idea.ticker})", theme.slate_900), row, 0
            )
            for column, (text, shade) in enumerate(
                (
                    (long_date(idea.found_on), theme.slate_600),
                    (percent(idea.growth, signed=True), theme.slate_900),
                    (answer, color),
                    (gain, shade_of_gain),
                    (fund, shade_of_gain),
                ),
                start=1,
            ):
                grid.addWidget(make_label(text, color=shade, size=13), row, column, right)
        return grid

    def _answer(self, idea: TrackedItem) -> tuple[str, str]:
        """Ce que les comptes suivants ont dit de sa croissance, et la couleur de la réponse."""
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
        return make_paragraph("\n".join(self._ideas.notices), self._theme.slate_500, size=10)


def gain_text(idea: TrackedItem) -> str:
    """Résultat d'une société suivie, avec ce qui le rend incertain."""
    text = percent(idea.gain, signed=True)
    if idea.is_worst_case:
        text = tr("{gain} au pire").format(gain=text)
    if idea.is_stale:
        text = tr("{gain}, au {day}").format(gain=text, day=long_date(idea.measured_on))
    return text


def record_text(record: RecordItem) -> str:
    """Résume le bilan, sans jamais conclure trop tôt."""
    if not record.issued:
        return tr("Aucune société n'a encore été trouvée.")
    found = tr("Sociétés trouvées depuis le début : {n}.").format(n=record.issued)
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
            "avec lui : {points} points."
        ).format(
            n=record.judged, ahead=record.ahead, points=number(record.lead * 100, 1, signed=True)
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
