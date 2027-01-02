"""Onglet « Sociétés à étudier » du Portfolio, et ce que celles d'avant sont devenues.

Une société n'est jamais montrée seule : les arguments contre elle, la date des chiffres et leurs
documents sont sur la même carte, sans clic. Aucun classement. Les phrases sont écrites ici, les
faits viennent du module, qui appelle « idée » une société sortie du tri.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, replace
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
from shared.launcher.charts import Bar
from shared.launcher.country_names import country_name
from shared.launcher.dashboard import (
    RankedBar,
    make_chart_card,
    make_hint,
    make_ranked_bars,
    make_row,
    make_section,
)
from shared.launcher.ideas_controls import (
    ArgumentItem,
    BookItem,
    ForecastItem,
    IdeaItem,
    IdeasControls,
    RangeItem,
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
    make_line,
    make_paragraph,
    make_pill,
    make_rich_text,
    style_frame,
    swap_widget,
)
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import Theme

_CHOICES_PER_ROW = 5
_MOST_ARGUMENTS = 4
# Une ligne sous chaque grand chiffre y tient en entier, sinon les dessins ne seraient plus alignés.
# Sans la place pour quatre questions côte à côte, elles passent deux par deux.
_FACT_PX = 200
_MOST_NEIGHBOURS_NAMED = 4
_RECENT_TRACKED = 8
_REASONS_DRAWN = 5
_BILLION, _MILLION = 1e9, 1e6
# Paris vraiment différents : sous le premier nombre l'orange commence, sous le second le rouge.
BETS = (3.0, 2.0)
_PLURAL_FROM = 2
_PAST_PX = 30

# Textes sources en français, à traduire avec `tr()`.
DISCLAIMER = (
    "Iris n'est pas un conseiller financier. Ces informations sont générales, identiques pour "
    "tous, et ne tiennent pas compte de ta situation. La décision t'appartient."
)
# Résultat de `python -m scripts.check_ideas`, le 31 décembre 2026. À refaire si le tri change.
PAST_WARNING = (
    "À savoir avant de lire : Iris a refait ce tri sur le passé, mois par mois, de 2012 à 2025. "
    "Sur les 104 sociétés américaines trouvées, 48 ont gagné de l'argent en un an, soit 46 %. En "
    "prenant des sociétés au hasard, c'était 55 %, et 53 % aux mêmes dates. Sur les 104, 35 "
    "seulement ont fait mieux qu'un fonds qui suit les 500 plus grandes. En moyenne, elles ont "
    "fait 16 points de moins que lui (marge d'erreur : de 5 à 26), et une sur cinq a perdu la "
    "moitié de sa valeur. Un demi-point de frais est retiré à chaque achat. Avec les dividendes, "
    "l'écart avec le fonds serait un peu plus grand. Ce sont des sociétés à étudier, pas de bonnes "
    "affaires."
)
# Les mêmes chiffres, en grand : `test_ideas_page` vérifie qu'ils ne se contredisent pas. Les deux
# parts gagnantes viennent de `docs/ideas-replay.md`, partie 2.
_PAST_WON, _PAST_AHEAD, _PAST_FOUND = 48, 35, 104
_PAST_WON_AT_RANDOM = 0.55
PAST_FIGURES = (
    ("−16 points", "en moyenne face à ce fonds (marge d'erreur : de 5 à 26)"),
    ("1 sur 5", "a perdu la moitié de sa valeur"),
)
SHORT_PAST_WARNING = (
    "Refait sur le passé, ce tri a donné en moyenne de moins bons résultats qu'un fonds large. Ce "
    "sont des sociétés à étudier, pas de bonnes affaires."
)
LIST_TEXT = (
    "Leurs ventes montent fort, leur action a beaucoup baissé, et Iris n'a pas trouvé pourquoi. "
    "Dix au plus, par ordre alphabétique : ce n'est pas un classement."
)
_PAST_LIMITS = (
    "Le tri refait sur le passé n'avait ni les annonces de résultats, ni les autres déclarations "
    "officielles, ni les sociétés des autres pays. Les dividendes ne sont comptés ni pour ces "
    "sociétés, ni pour le fonds."
)
REGION_LABELS = {
    "united_states": "États-Unis",
    "france": "France",
    "europe": "Reste de l'Europe",
    "asia": "Asie",
    "elsewhere": "Reste du monde",
}
_AT_HOME = "united_states"
_POCKET_MONEY = 10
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
    "bankruptcy": "une faillite déclarée",
    "listing_notice": "un avis de radiation possible, ou de changement de bourse",
    "unreliable_accounts": "des comptes passés auxquels elles disent de ne plus se fier",
    "late_accounts": "des comptes en retard",
}
DOUBT_TEXTS = {
    "demanding_price": (
        "Son prix suppose une croissance de {share} par an pendant dix ans. Ses ventes ont fait "
        "{actual} {period}."
    ),
    "guided_slowdown": "Sa direction prévoit un ralentissement : {forecast}, après {growth}.",
    "declared_event": (
        "Depuis son plus haut, elle a déclaré officiellement : {events}. La raison de la chute est "
        "peut-être là."
    ),
    "commodity_price": (
        "Ses ventes dépendent du prix d'une matière première : elles peuvent retomber avec lui."
    ),
    "peak_margin": (
        "Sa marge opérationnelle sur douze mois vaut {times} fois son niveau habituel : elle peut "
        "redescendre."
    ),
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
    "neighbours_fell": (
        "Les actions qui bougeaient comme la sienne ont chuté aussi : la moitié ont perdu au moins "
        "{fall}."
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
        "Iris n'a pas trouvé la raison de la chute dans ses comptes, ni dans son annonce."
    ),
    "paid_in_shares": (
        "Elle paie une partie des salaires en actions, l'équivalent de {share} de l'argent que "
        "rapporte son activité : la part de chaque actionnaire peut diminuer."
    ),
    "still_high": (
        "Son action vaut encore plus qu'il y a un an ({percent}) : sa chute n'a repris qu'une "
        "partie de sa hausse."
    ),
    "needs_update": (
        "Il y a un argument de plus contre cette société, que cette version d'Iris ne sait pas "
        "lire. Mets Iris à jour."
    ),
}
# Ce que dit le titre d'une déclaration officielle, sans son texte.
EVENT_TEXTS = {
    "ended_contract": "la fin d'un contrat important",
    "debt_due": "une dette à rembourser plus tôt que prévu, ou qui grossit",
    "restructuring": "une restructuration",
    "impairment": "une perte de valeur de ce qu'elle possède",
    "new_auditor": "un changement d'auditeur",
}
# Durée des croissances que donne le module.
PAST_PERIODS = {1: "en un an", 3: "par an sur trois ans", 5: "par an sur cinq ans"}
_NEIGHBOURS_FELL, _UNKNOWN_CAUSE = "neighbours_fell", "unknown_cause"
_OTHERS_FELL = (_NEIGHBOURS_FELL, "whole_sector")
_NO_CAUSE = (_UNKNOWN_CAUSE, "unread_news")
_DECLARED_EVENT, _LEADERSHIP = "declared_event", "leadership"
_NOT_ITS_FAULT = "La raison ne vient peut-être pas d'elle."
_FELL_ALONE = (
    "Elle a chuté bien plus que ses voisines, et finit au moins {share} plus bas : il y a sans "
    "doute une raison qu'Iris n'a pas lue."
)
_DEBT_WITHOUT_PROFIT = "Elle a des dettes, et aucun résultat pour les rembourser."
# Aux États-Unis les comptes sont lus chaque trimestre, dans les documents officiels ; ailleurs,
# chaque semestre, dans les chiffres relevés par Sparcero.
_AMERICAN, _WORLD = "american", "world"
MARKET_TITLES = {_AMERICAN: "Aux États-Unis", _WORLD: "Dans le reste du monde"}
SALES_TEXTS = {
    _AMERICAN: "{amount} au trimestre fini le {day}",
    _WORLD: "{amount} au semestre fini le {day}",
}
# Pour chaque marché : la période d'avant, puis la dernière.
PERIOD_NAMES = {
    _AMERICAN: ("Trimestre d'avant", "Dernier trimestre"),
    _WORLD: ("Semestre d'avant", "Dernier semestre"),
}
PROOF_TEXTS = {
    _AMERICAN: "Des ventes qui montent de moins de {growth} au prochain trimestre.",
    _WORLD: "Des ventes qui montent de moins de {growth} au prochain semestre.",
}
CARD_INFO = (
    "« Combien ça coûte » : pour que l'action rapporte 9 % par an à ce prix, l'argent libre de la "
    "société, ou à défaut ses bénéfices, devrait grandir d'autant chaque année, dix ans de suite. "
    "Sous zéro, elle rapporterait autant même si cet argent baissait. C'est un calcul, pas une "
    "prévision : sa fiche le détaille, et dit si l'année est inhabituelle. La marge opérationnelle "
    "est ce qui reste des ventes avant les intérêts et l'impôt ; l'argent libre, ce que laisse "
    "l'activité une fois ses équipements payés. « Toutes les sociétés » : l'action du milieu, "
    "parmi toutes celles qu'Iris a lues. « Ses voisines » : l'action du milieu, parmi les quinze "
    "qui bougeaient le plus comme la sienne avant sa chute. Ces quinze changent un peu selon la "
    "façon de les chercher, d'où deux chiffres. Des autres déclarations officielles d'une société "
    "américaine, Iris lit au mieux le titre : fin d'un contrat, restructuration, perte de valeur, "
    "changement d'auditeur. Un contrat remplacé par un autre dans la même déclaration n'est pas "
    "compté."
)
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
        "et dont l'action s'échange aussi en Europe, leurs annonces de résultats et le titre de "
        "leurs autres déclarations officielles."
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


def doubt_text(idea: IdeaItem, argument: ArgumentItem) -> str:
    """Phrase d'un argument contre une société, avec ses chiffres.

    Args:
        idea: La société.
        argument: L'un de ses arguments.
    """
    value = argument.value
    if argument.doubt in _NO_CAUSE:
        return _no_cause_text(idea, argument)
    if argument.doubt == _DECLARED_EVENT:
        told = [
            tr("{event} ({day})").format(
                event=tr(EVENT_TEXTS[event.kind]), day=long_date(event.day)
            )
            for event in idea.events or ()
            if event.kind != _LEADERSHIP
        ]
        # Une sorte d'évènement ajoutée depuis a été laissée de côté à la lecture.
        if not told:
            return tr(DOUBT_TEXTS["needs_update"])
        return tr(DOUBT_TEXTS[_DECLARED_EVENT]).format(events=", ".join(told))
    if value is None:
        is_debt = argument.doubt == "heavy_debt"
        return tr(_DEBT_WITHOUT_PROFIT if is_debt else DOUBT_TEXTS[argument.doubt])
    actual, years, forecast = idea.actual_growth, idea.actual_years, idea.forecast
    # « 9 % par an, ses ventes ont fait 9 % » ne dirait plus pourquoi c'est un argument.
    is_same = argument.doubt == "demanding_price" and percent(value) == percent(actual or 0)
    decimals = 1 if is_same or percent(value) == percent(0) else 0
    said = tr(DOUBT_TEXTS[argument.doubt]).format(
        percent=percent(value, signed=True, decimals=decimals),
        share=percent(value, decimals=decimals),
        fall=percent(abs(value)),
        years=number(value, 1),
        times=number(value, 1),
        growth=percent(idea.growth, signed=True),
        actual="" if actual is None else percent(actual, decimals=decimals),
        period="" if years is None else tr(PAST_PERIODS[years]),
        forecast="" if forecast is None else forecast_text(forecast),
    )
    is_shared = argument.doubt == _NEIGHBOURS_FELL and idea.fell_like_neighbours
    return f"{said} {tr(_NOT_ITS_FAULT)}" if is_shared else said


def _no_cause_text(idea: IdeaItem, argument: ArgumentItem) -> str:
    """Dit qu'Iris n'a pas trouvé la raison de la chute, et ce qu'il n'a pas pu vérifier."""
    said = []
    if argument.value is not None:
        said.append(tr(_FELL_ALONE).format(share=percent(abs(argument.value))))
    if argument.doubt != _UNKNOWN_CAUSE:
        said.append(tr(DOUBT_TEXTS[argument.doubt]))
        return " ".join(said)
    # De trop à la suite de la baisse des autres, qui dit déjà d'où la raison peut venir.
    if not said and not any(known.doubt in _OTHERS_FELL for known in idea.arguments):
        said.append(tr(DOUBT_TEXTS[_UNKNOWN_CAUSE]))
    is_read, has_backlog = idea.events is not None, idea.backlog_growth is not None
    if is_read and has_backlog:
        said.append(tr("Iris n'a lu que le titre de ses autres déclarations officielles."))
    elif is_read:
        said.append(
            tr(
                "Iris n'a lu que le titre de ses autres déclarations officielles, et n'a pas "
                "trouvé l'évolution de ses commandes sur un an."
            )
        )
    elif has_backlog:
        said.append(tr("Iris n'a pas lu ses autres déclarations officielles."))
    else:
        said.append(
            tr(
                "Iris n'a pas lu ses autres déclarations officielles, ni trouvé l'évolution de ses "
                "commandes sur un an."
            )
        )
    if idea.neighbours is None:
        said.append(tr("Il n'a pas pu la comparer aux actions qui bougent comme elle."))
    return " ".join(said)


def arguments_against(idea: IdeaItem) -> list[str]:
    """Ses arguments contre, le plus fort en premier : quatre au plus.

    D'autres actions ont chuté aussi, et Iris n'a pas trouvé la raison : c'est la même question,
    donc un seul argument, qui laisse la place à un autre.
    """
    said = {str(argument.doubt): doubt_text(idea, argument) for argument in idea.arguments}
    others = next((doubt for doubt in _OTHERS_FELL if doubt in said), None)
    cause = next((doubt for doubt in _NO_CAUSE if doubt in said), None)
    if others is not None and cause is not None:
        said[others] = f"{said[others]} {said.pop(cause)}"
    return list(said.values())[:_MOST_ARGUMENTS]


def forecast_text(forecast: ForecastItem) -> str:
    """Hausse prévue, comme « +21 à +26 % », ou « +25 % » si ses deux bouts s'arrondissent ainsi."""
    return _range_text(forecast.least_growth, forecast.most_growth)


def _range_text(least: float, most: float) -> str:
    low, high = (number(share * 100, 0, signed=True) for share in (least, most))
    if low == high:
        return tr("{n}\u202f%").format(n=low)
    return tr("{low} à {high}\u202f%").format(low=low, high=high)


def bets_text(count: int, bets: float) -> str:
    """Dit à combien de paris vraiment différents une liste de sociétés revient.

    Args:
        count: Nombre de sociétés.
        bets: Nombre de paris, pour un même montant sur chacune.
    """
    written = tr("{n} paris") if bets >= _PLURAL_FROM else tr("{n} pari")
    same = written.format(n=number(bets, 1))
    # Dit seulement si c'est vrai : la liste est plus près d'un seul pari que d'un par société.
    if bets < min(BETS[0], (1 + count) / 2):
        text = tr("{n} sociétés, mais l'équivalent de {bets} : elles montent et baissent ensemble.")
    else:
        text = tr("{n} sociétés, l'équivalent de {bets}.")
    return text.format(n=count, bets=same)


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


def short_money(amount: float, currency: str, *, signed: bool = False) -> str:
    """Somme sans centimes, sauf si elle est si petite qu'eux seuls comptent.

    Args:
        amount: La somme.
        currency: Sa devise, en trois lettres.
        signed: Écrit aussi le signe d'un gain.
    """
    return money(amount, currency, 0 if abs(amount) >= _POCKET_MONEY else 2, signed=signed)


def big_money(amount: float, currency: str, *, is_precise: bool = False) -> str:
    """Grosse somme en milliards ou en millions, comme « 12,3 Md USD ».

    Args:
        amount: La somme.
        currency: Sa devise, en trois lettres.
        is_precise: Vrai pour une somme à comparer à une autre toute proche : « 1,45 Md USD ».
    """
    if abs(amount) >= _BILLION:
        decimals = 2 if is_precise and abs(amount) < 10 * _BILLION else 1
        billions = number(amount / _BILLION, decimals)
        return tr("{n} Md {currency}").format(n=billions, currency=currency)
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
    # Une même déclaration peut porter deux évènements.
    days = {event.source: event.day for event in idea.events or ()}
    filings = ", ".join(link("{day}", day, address) for address, day in days.items())
    if idea.market == _AMERICAN:
        parts = [tr("D'après {accounts} et {announcement}.")]
        if filings:
            parts.append(tr("Ses autres déclarations : {filings}."))
    else:
        parts = [tr("Chiffres relevés par Sparcero. Document officiel : {accounts}.")]
        if announcement:
            parts.append(tr("À lire aussi, car Iris ne l'a pas lue : {announcement}."))
    parts.append(
        tr("Cours : Sparcero, convertis au taux de la Banque centrale européenne.")
        if currency == _DOLLAR
        else tr("Cours : Sparcero.")
    )
    text = escape(" ".join(parts)).format(
        accounts=accounts, announcement=announcement, filings=filings
    )
    return make_rich_text(text, theme.slate_500, size=11)


@dataclass(frozen=True)
class _Fact:
    """Une question sur une société : un grand chiffre, ce qu'il mesure, un dessin, des détails."""

    question: str
    figure: str
    unit: str
    bars: tuple[RankedBar, ...]
    details: tuple[str, ...]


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
        self._shows_list = self._shows_all_tracked = self._shows_choices = False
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
        is_closed = why is None and not self._shows_list
        if not is_closed:
            self._ideas.mark_seen()
        if why and self._ideas.stopped_on is not None:
            return [build_message_card(theme, *why), self._record(book, record), self._notices()]
        shown = [self._past()]
        if self._ideas.currency != self._ideas.chosen_currency:
            missing = tr("Iris cherche en euros et en dollars. Voici la liste en euros.")
            shown.append(make_paragraph(missing, theme.amber_dark, bold=True))
        if is_closed:
            shown.append(self._closed_list())
        else:
            shown += self._open_list(why)
        return [
            *shown,
            make_section(theme, "grid", tr("Comment Iris a cherché")),
            *self._search(book),
            self._record(book, record),
            self._notices(),
        ]

    def _closed_list(self) -> QWidget:
        """Combien de sociétés il y a, sans les montrer : le passé du tri se lit d'abord."""
        theme, count = self._theme, len(self._ideas.ideas)
        button = make_button(tr("Voir la liste"), bg=theme.teal, fg=theme.white)
        button.clicked.connect(self.show_list)
        what = tr("sociétés à étudier") if count >= _PLURAL_FROM else tr("société à étudier")
        title = f"{number(count, 0)} {what}"
        card, layout = make_chart_card(theme, title, action=button)
        layout.addWidget(make_paragraph(tr(LIST_TEXT), theme.slate_500))
        if self._ideas.chosen_regions or self._ideas.chosen_themes:
            hidden = tr("Ton filtre est actif : il peut en cacher d'autres.")
            layout.addWidget(make_paragraph(hidden, theme.slate_700, bold=True))
        return card

    def show_list(self) -> None:
        """Ouvre la liste des sociétés."""
        self._shows_list = True
        self._show()

    def _open_list(self, why: tuple[str, str] | None) -> list[QWidget]:
        """Les choix, puis les sociétés, ou pourquoi il n'y en a aucune."""
        widgets = [self._filter_row()]
        if self._shows_choices:
            widgets.append(self._choices())
        if why is not None:
            return [*widgets, build_message_card(self._theme, *why)]
        return [*widgets, self._whole_list(), *map(self._idea_card, self._ideas.ideas)]

    def _whole_list(self) -> QWidget:
        """Ce qui est vrai de toutes ces sociétés, et si elles font vraiment plusieurs paris."""
        theme, count, bets = self._theme, len(self._ideas.ideas), self._ideas.bets
        block = QWidget()
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        text = (
            tr(
                "Toutes vendent plus sans marge en nette baisse. Ce qui a chuté, c'est le prix que "
                "les acheteurs acceptent de payer."
            )
            if count > 1
            else tr(
                "Elle vend plus sans marge en nette baisse. Ce qui a chuté, c'est le prix que les "
                "acheteurs acceptent de payer."
            )
        )
        layout.addWidget(make_paragraph(text, theme.slate_700))
        if bets is not None:
            few, too_few = BETS
            color = theme.amber_dark if bets < few else theme.green_dark
            if bets < too_few:
                color = theme.red
            layout.addWidget(make_paragraph(bets_text(count, bets), color, size=14, bold=True))
        return block

    def _past(self) -> QWidget:
        """Ce que ce tri a donné sur le passé : la première chose à lire."""
        theme = self._theme
        title = tr("À savoir avant de lire : ce même tri, refait de 2012 à 2025")
        card, layout = make_chart_card(theme, title, info=tr(PAST_WARNING))
        won = tr("des sociétés trouvées par ce tri ont gagné de l'argent en un an")
        at_random = tr("des sociétés prises au hasard en ont gagné")
        compared = QHBoxLayout()
        compared.setSpacing(24)
        for share, note, ink, color in (
            (_PAST_WON / _PAST_FOUND, won, theme.amber_dark, theme.chart[3]),
            (_PAST_WON_AT_RANDOM, at_random, theme.slate_900, theme.chart[0]),
        ):
            block = self._past_block(percent(share), note, ink, size=_PAST_PX)
            block.insertWidget(1, Bar(theme, share, 1.0, color))
            compared.addLayout(block, 1)
        layout.addLayout(compared)
        doubt = tr(
            "Une partie de cet écart vient des dates d'achat, et la chance peut expliquer le "
            "reste. Elle explique mal leur retard sur un fonds qui suit les 500 plus grandes "
            "sociétés américaines :"
        )
        layout.addWidget(make_paragraph(doubt, theme.slate_700, size=12))
        ahead = (f"{_PAST_AHEAD} / {_PAST_FOUND}", tr("ont fait mieux que ce fonds en un an"))
        against_fund = QHBoxLayout()
        against_fund.setSpacing(18)
        for figure, note in (ahead, *((tr(a), tr(b)) for a, b in PAST_FIGURES)):
            against_fund.addLayout(self._past_block(figure, note, theme.slate_900, size=18), 1)
        layout.addLayout(against_fund)
        end = tr("Ce sont des sociétés à étudier, pas de bonnes affaires.")
        layout.addWidget(make_paragraph(end, theme.amber_dark, bold=True))
        return card

    def _past_block(self, figure: str, note: str, color: str, *, size: int) -> QVBoxLayout:
        block = QVBoxLayout()
        block.setSpacing(4)
        block.addWidget(make_label(figure, color=color, size=size, bold=True))
        block.addWidget(make_paragraph(note, self._theme.slate_700, size=12))
        block.addStretch(1)
        return block

    # ─── Une société ──────────────────────────────────────────────────────────

    def _idea_card(self, idea: IdeaItem) -> QWidget:
        theme = self._theme
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        layout = fill_card(card, spacing=12)
        top = QHBoxLayout()
        top.setSpacing(8)
        name = make_paragraph(one_line(idea.name), theme.slate_900, size=16, bold=True)
        top.addWidget(name, 1)
        if self._ideas.companies.knows(idea.company):
            sheet = make_button(
                tr("Voir sa fiche"), bg=theme.bg_card, fg=theme.teal, border=theme.slate_200
            )
            sheet.setAccessibleName(tr("Voir la fiche de {name}").format(name=one_line(idea.name)))
            sheet.clicked.connect(lambda: self._on_company(idea.company))
            top.addWidget(sheet)
        button, info = make_hint(theme, tr(CARD_INFO), theme.slate_600)
        top.addWidget(button)
        layout.addLayout(top)
        layout.addWidget(info)
        kinds = QHBoxLayout()
        kinds.setSpacing(8)
        for text in (idea.ticker, idea_country(idea), tr(THEME_LABELS[idea.theme])):
            kinds.addWidget(make_pill(text, fg=theme.slate_600, bg=theme.slate_100, size=11))
        kinds.addStretch(1)
        layout.addLayout(kinds)
        facts = (self._sales(idea), self._profit(idea), self._cost(idea), self._share(idea))
        layout.addWidget(make_row(*map(self._fact, facts)))
        layout.addWidget(make_row(self._against(idea), self._what_next(idea), stretches=(3, 2)))
        if more := " ".join(filter(None, (self._more_facts(idea), self._neighbours(idea)))):
            layout.addWidget(make_paragraph(more, theme.slate_600, size=12))
        self._add_press(layout, idea)
        return card

    def _add_press(self, layout: QVBoxLayout, idea: IdeaItem) -> None:
        """Ce que la presse dit de la société, où est peut-être la raison, puis les sources."""
        theme, news = self._theme, self._ideas.news
        cited = news.companies.get(idea.company, ()) if news else ()
        *headlines, search = make_company_press(theme, one_line(idea.name), cited)
        if headlines:
            title = tr("Dans la presse cette semaine")
            layout.addWidget(make_label(title, color=theme.slate_500, size=12, bold=True))
        for headline in headlines:
            layout.addWidget(headline)
        last = QHBoxLayout()
        last.setSpacing(16)
        last.addWidget(make_sources(theme, idea, self._ideas.currency), 3)
        search.setAlignment(Qt.AlignmentFlag.AlignRight)
        last.addWidget(search, 2)
        layout.addLayout(last)

    def _sales(self, idea: IdeaItem) -> _Fact:
        before, now = (tr(name) for name in PERIOD_NAMES[idea.market])
        forecast, theme = idea.forecast, self._theme
        amount = big_money(idea.revenue, idea.currency, is_precise=True)
        return _Fact(
            tr("Est-ce que ça vend ?"),
            percent(idea.growth, signed=True),
            tr("de ventes sur un an"),
            (
                _bar(before, idea.growth_before, theme.slate_400, signed=True),
                _bar(now, idea.growth, theme.chart[0], signed=True),
                # Le dessin va jusqu'au haut de la prévision, avec une coupure à son bas.
                _bar(tr("Sa prévision"), None, theme.chart[1])
                if forecast is None
                else RankedBar(
                    tr("Sa prévision"),
                    forecast.most_growth,
                    forecast_text(forecast),
                    color=theme.chart[1],
                    first=forecast.least_growth,
                ),
            ),
            (tr(SALES_TEXTS[idea.market]).format(amount=amount, day=long_date(idea.period_end)),),
        )

    def _profit(self, idea: IdeaItem) -> _Fact:
        now, theme = tr(PERIOD_NAMES[idea.market][1]), self._theme
        net = idea.net_margin
        return _Fact(
            tr("Est-ce que ça rapporte ?"),
            percent(idea.margin, decimals=1),
            tr("de marge opérationnelle"),
            (
                _bar(tr("Un an plus tôt"), idea.margin_before, theme.slate_400, decimals=1),
                _bar(now, idea.margin, theme.chart[0], decimals=1),
            ),
            (
                tr("Marge nette : inconnue")
                if net is None
                else tr("Marge nette : {share}").format(share=percent(net, decimals=1)),
                _cash_text(idea),
                *([] if idea.market == _AMERICAN else [tr("Gains exceptionnels compris.")]),
            ),
        )

    def _cost(self, idea: IdeaItem) -> _Fact:
        theme, needed, actual, years = (
            self._theme,
            idea.needed_growth,
            idea.actual_growth,
            idea.actual_years,
        )
        done = "" if years is None else tr(PAST_PERIODS[years])
        details = [] if idea.cash_yield is None else [self._cash_for_price(idea.cash_yield)]
        if needed is None and actual is None:
            unknown = tr("Iris n'a pas de quoi faire ce calcul avec certitude.")
            details.insert(0, unknown)
        elif needed is not None and idea.is_from_profit:
            details.append(tr("Calculé sur ses bénéfices, faute d'argent libre connu."))
        elif idea.cash_yield is None:
            details.append(tr("Argent libre face au prix : inconnu"))
        if needed is not None and idea.unusual_cash is not None:
            unusual = tr(
                "Attention : sa part d'argent libre vaut {n} fois son habitude cette année. Avec "
                "une année ordinaire, le résultat serait très différent."
            )
            details.insert(0, unusual.format(n=number(idea.unusual_cash, 1)))
        elif needed is not None and round(needed * 100) < 0:
            falling = tr(
                "Son prix suppose que ce qu'elle gagne va baisser : l'année écoulée est peut-être "
                "exceptionnelle."
            )
            details.insert(0, falling)
        if details and (day := _older_year(idea)):
            dated = tr("D'après ses comptes au {day}, les derniers d'une année entière.")
            details.append(dated.format(day=day))
        return _Fact(
            tr("Combien ça coûte ?"),
            tr("inconnu") if needed is None else tr("{share} par an").format(share=percent(needed)),
            tr("de croissance supposée pendant dix ans"),
            ()
            if needed is None and actual is None
            else (
                _bar(tr("Supposé par son prix"), needed, theme.chart[1]),
                _bar(tr("Réalisé {period}").format(period=done).strip(), actual, theme.chart[0]),
            ),
            tuple(details),
        )

    def _cash_for_price(self, cash_yield: float) -> str:
        """Ce que rapporte l'action en argent libre, à côté de ce que rapporte un prêt sûr."""
        rate, share = self._state_rate(), percent(cash_yield, decimals=1)
        if rate is None:
            return tr("Argent libre : {share} du prix").format(share=share)
        return tr(
            "Argent libre : {share} du prix. Prêter dix ans à l'État américain rapporte {rate}."
        ).format(share=share, rate=percent(rate, decimals=1))

    def _state_rate(self) -> float | None:
        """Ce que rapporte par an un prêt de dix ans à l'État américain, s'il est connu."""
        economy = self._ideas.economy
        rates = economy.rates if economy else ()
        return next((r.ten_years.value for r in rates if r.zone == _AT_HOME), None)

    def _share(self, idea: IdeaItem) -> _Fact:
        theme, year, currency = self._theme, idea.year_change, self._ideas.currency
        change = tr("inconnu") if year is None else percent(year, signed=True)
        return _Fact(
            tr("Qu'a fait l'action ?"),
            percent(idea.fall),
            tr("depuis le {day}").format(day=long_date(idea.high_day)),
            (
                _bar(tr("Cette action"), idea.fall, theme.chart[3]),
                _range_bar(tr("Ses voisines"), idea.neighbours, theme.chart[1]),
                _bar(tr("Toutes les sociétés"), idea.market_change, theme.slate_400, signed=True),
            ),
            (
                tr("L'action sur un an : {change}").format(change=change),
                tr("De {high} à {price}, le {day}").format(
                    high=money(idea.high, currency),
                    price=money(idea.price, currency),
                    day=long_date(idea.price_day),
                ),
            ),
        )

    def _fact(self, fact: _Fact) -> QWidget:
        theme = self._theme
        block = QWidget()
        block.setMinimumWidth(_FACT_PX)
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(make_label(fact.question, color=theme.slate_600, size=12, bold=True))
        layout.addWidget(make_label(fact.figure, color=theme.slate_900, size=22, bold=True))
        layout.addWidget(make_paragraph(fact.unit, theme.slate_500, size=11))
        is_signed = any(bar.value < 0 for bar in fact.bars)
        layout.addWidget(make_ranked_bars(theme, fact.bars, is_signed=is_signed))
        layout.addSpacing(4)
        for detail in fact.details:
            layout.addWidget(make_paragraph(detail, theme.slate_700, size=12))
        layout.addStretch(1)
        return block

    def _more_facts(self, idea: IdeaItem) -> str:
        """Ce qui n'est pas connu pour toutes les sociétés, sur une ligne."""
        facts = []
        if idea.backlog_growth is not None:
            backlog = tr("Commandes à livrer : {growth} sur un an.")
            facts.append(backlog.format(growth=percent(idea.backlog_growth, signed=True)))
        if idea.guidance_raised:
            facts.append(tr("Sa direction dit avoir relevé ses prévisions."))
        for event in idea.events or ():
            if event.kind == _LEADERSHIP:
                leaders = tr(
                    "Un départ, une arrivée ou une prime parmi ses dirigeants (déclaration du "
                    "{day})."
                )
                facts.append(leaders.format(day=long_date(event.day)))
        if idea.traded_a_day is not None:
            traded = tr(
                "Environ {amount} échangés par jour en Europe : moins il y en a, moins ce cours "
                "est sûr."
            )
            amount = money(idea.traded_a_day, self._ideas.currency, 0)
            facts.append(traded.format(amount=amount))
        return " ".join(facts)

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
        arguments = arguments_against(idea)
        for rank, said in enumerate(arguments, 1):
            text = f"{rank}. {said}" if len(arguments) > 1 else said
            layout.addWidget(make_paragraph(text, theme.slate_900, size=12, bold=rank == 1))
        layout.addStretch(1)
        return box

    def _what_next(self, idea: IdeaItem) -> QWidget:
        theme = self._theme
        box = QWidget()
        style_frame(
            box,
            "ui-idea-next",
            f"background-color: {theme.slate_100}; border: none; border-radius: 10px;",
        )
        layout = QVBoxLayout(box)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        title = tr("Ce qui montrerait que sa croissance ne tient pas")
        layout.addWidget(make_paragraph(title, theme.slate_600, size=12, bold=True))
        proof = tr(PROOF_TEXTS[idea.market]).format(growth=percent(idea.least_growth))
        if idea.forecast is not None:
            proof = tr(
                "Des ventes sous {amount} ({growth}) au prochain trimestre, le bas de sa propre "
                "prévision."
            ).format(
                amount=big_money(idea.forecast.low, idea.currency, is_precise=True),
                growth=percent(idea.least_growth, signed=True),
            )
        deadline, expected = long_date(idea.next_accounts_by), idea.next_accounts_expected
        if expected is None:
            when = tr("Ces comptes-là doivent sortir avant le {day} environ.").format(day=deadline)
        else:
            when = tr("Comptes attendus vers le {expected}, au plus tard le {day} environ.").format(
                expected=long_date(expected), day=deadline
            )
        layout.addWidget(make_paragraph(f"{proof} {when}", theme.slate_900, size=12))
        layout.addStretch(1)
        return box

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
        layout.addWidget(make_paragraph(tr(LIST_TEXT), self._theme.slate_500), 1)
        count = len(self._ideas.chosen_regions) + len(self._ideas.chosen_themes)
        label = f"{tr('Filtrer')} ({count})" if count else tr("Filtrer")
        button = make_chip(self._theme, label, self._shows_choices)
        button.clicked.connect(self._toggle_choices)
        layout.addWidget(button)
        return row

    def _toggle_choices(self) -> None:
        self._shows_choices = not self._shows_choices
        # Changer un choix qui ne laissait rien ne doit pas refermer la liste qu'il remplit.
        self._shows_list = True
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

    def _search(self, book: BookItem) -> list[QWidget]:
        """Le tri, étape par étape : la même règle pour toutes les sociétés d'un marché."""
        theme = self._theme
        note = tr("Tri du {day}, avec les cours jusqu'au {prices}.").format(
            day=long_date(book.searched_on), prices=long_date(book.prices_until)
        )
        texts = [note]
        unproven = sum(not idea.can_be_shown for idea in book.ideas)
        if unproven:
            texts.append(
                tr(
                    "Sans raison visible mais pas montrées : {n}. Il leur manque un document "
                    "officiel, ou un argument précis contre elles. Elles sont suivies dans le "
                    "bilan, comme les autres."
                ).format(n=unproven)
            )
        limits, layout = make_chart_card(
            theme,
            tr("Les limites de ce tri"),
            info=tr(
                "Iris cherche une fois dans chaque devise. Le dollar bouge aussi, donc une baisse "
                "n'y a pas la même taille : les deux listes, et leurs bilans, peuvent différer."
            ),
        )
        texts.append(tr(_PAST_LIMITS))
        texts.append(
            tr(
                "Iris lit des titres de presse, mais ni les articles, ni les décisions de justice "
                "ou des autorités : la raison d'une baisse peut s'y trouver."
            )
        )
        for text in texts:
            layout.addWidget(make_paragraph(text, theme.slate_700, size=12))
        markets = make_row(*(self._market(market, book) for market in (_AMERICAN, _WORLD)))
        return [markets, limits]

    def _market(self, market: str, book: BookItem) -> QWidget:
        """Un marché : combien de sociétés passent chaque étape, et ce qui écarte les autres."""
        theme = self._theme
        card, layout = make_chart_card(
            theme, tr(MARKET_TITLES[market]), info=tr(COVERAGE_TEXTS[market])
        )
        if market in book.steps:
            kept = sum(idea.market == market for idea in book.ideas)
            self._add_steps(layout, market, book.steps[market], kept)
        else:
            missing = tr("Des données ont manqué ce jour-là : Iris n'y a rien cherché.")
            layout.addWidget(make_paragraph(missing, theme.slate_700, size=12))
        layout.addStretch(1)
        return card

    def _add_steps(self, layout: QVBoxLayout, market: str, steps: StepsItem, kept: int) -> None:
        theme = self._theme
        # Hors des États-Unis, la chute est cherchée avant la croissance.
        both = (
            (steps.growing, steps.fallen) if market == _AMERICAN else (steps.fallen, steps.growing)
        )
        labels = (*STEP_LABELS[market], "sans raison visible")
        counts = zip((steps.examined, *both, kept), labels, strict=True)
        bars = [RankedBar(tr(label), count, number(count, 0)) for count, label in counts]
        layout.addWidget(make_ranked_bars(theme, bars))
        reasons = sorted(steps.obstacles.items(), key=lambda reason: (-reason[1], reason[0]))
        if not reasons:
            return
        title = tr("Ce qui a écarté les autres (parfois plusieurs raisons à la fois)")
        layout.addWidget(make_line(theme))
        layout.addWidget(make_paragraph(title, theme.slate_600, size=12, bold=True))
        first, others = reasons[:_REASONS_DRAWN], reasons[_REASONS_DRAWN:]
        drawn = [
            RankedBar(tr(OBSTACLE_LABELS[key]), count, number(count, 0), color=theme.chart[1])
            for key, count in first
        ]
        layout.addWidget(make_ranked_bars(theme, drawn))
        if others:
            listed = " · ".join(f"{tr(OBSTACLE_LABELS[key])} ({count})" for key, count in others)
            layout.addWidget(make_paragraph(listed, theme.slate_500, size=11))

    # ─── Bilan ────────────────────────────────────────────────────────────────

    def _record(self, book: BookItem, record: RecordItem) -> QWidget:
        """Ce que toutes les sociétés trouvées sont devenues. Aucune n'est retirée."""
        theme = self._theme
        card, layout = make_chart_card(
            theme,
            tr("Ce que les sociétés trouvées sont devenues"),
            info=tr(
                "Toutes les sociétés du tri sont suivies un an, pas seulement celles affichées. Le "
                "fonds Monde achète plus de mille grandes sociétés. L'action est comptée sans ses "
                "dividendes, alors que le fonds garde les siens : la comparaison est un peu sévère "
                "avec elle."
            ),
        )
        if record.issued:
            layout.addLayout(self._record_figures(record))
        if said := record_text(record):
            layout.addWidget(make_paragraph(said, theme.slate_700, size=12))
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
        notes = []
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
        if notes:
            layout.addWidget(make_paragraph("\n".join(notes), theme.slate_500, size=11))
        return card

    def _record_figures(self, record: RecordItem) -> QHBoxLayout:
        theme = self._theme
        lead = "–"
        if record.lead is not None:
            lead = tr("{n} points").format(n=number(record.lead * 100, 1, signed=True))
        row = QHBoxLayout()
        row.setSpacing(18)
        for figure, note in (
            (number(record.issued, 0), tr("trouvées depuis le début")),
            (
                f"{record.held} / {record.answered}" if record.answered else "–",
                tr("ont gardé leur croissance, une fois leurs comptes suivants sortis"),
            ),
            (
                f"{record.ahead} / {record.judged}" if record.judged else "–",
                tr("ont fait mieux que le fonds Monde, une fois suivies un an"),
            ),
            (lead, tr("d'écart moyen avec ce fonds")),
        ):
            block = QVBoxLayout()
            block.setSpacing(2)
            block.addWidget(make_label(figure, color=theme.slate_900, size=20, bold=True))
            block.addWidget(make_paragraph(note, theme.slate_600, size=12))
            block.addStretch(1)
            row.addLayout(block, 1)
        return row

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
        notices = [*self._ideas.notices]
        if self._state_rate() is not None:
            notices += (said for said in self._ideas.economy_notices if said not in notices)
        return make_paragraph("\n".join(notices), self._theme.slate_500, size=10)


def _bar(
    name: str, share: float | None, color: str, *, signed: bool = False, decimals: int = 0
) -> RankedBar:
    """Une part et sa barre. Une part inconnue n'a pas de barre, et le dit."""
    if share is None:
        return RankedBar(name, 0.0, tr("inconnu"), color=color)
    return RankedBar(name, share, percent(share, signed=signed, decimals=decimals), color=color)


def _range_bar(name: str, known: RangeItem | None, color: str) -> RankedBar:
    """Une part connue à peu près : ses deux bouts écrits, et une barre jusqu'à leur milieu."""
    if known is None:
        return _bar(name, None, color)
    middle, text = (known.low + known.high) / 2, _range_text(known.low, known.high)
    return RankedBar(name, middle, text, color=color)


def _older_year(idea: IdeaItem) -> str:
    """Jour où s'arrêtent ses douze derniers mois connus, vide s'ils sont à jour."""
    end = idea.twelve_months_end
    return long_date(end) if end is not None and end < idea.period_end else ""


def _cash_text(idea: IdeaItem) -> str:
    if idea.free_cash_flow is None:
        return tr("Argent libre : inconnu")
    amount = big_money(idea.free_cash_flow, idea.currency)
    if day := _older_year(idea):
        return tr("Argent libre : {amount} par an, au {day}").format(amount=amount, day=day)
    return tr("Argent libre : {amount} par an").format(amount=amount)


def gain_text(idea: TrackedItem) -> str:
    """Résultat d'une société suivie, avec ce qui le rend incertain."""
    text = percent(idea.gain, signed=True)
    if idea.is_worst_case:
        text = tr("{gain} au pire").format(gain=text)
    if idea.is_stale:
        text = tr("{gain}, au {day}").format(gain=text, day=long_date(idea.measured_on))
    return text


def record_text(record: RecordItem) -> str:
    """Dit ce qui rend le bilan fragile, vide si rien : ses chiffres sont écrits à côté."""
    if not record.issued:
        return tr("Aucune société n'a encore été trouvée.")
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
    return " ".join(filter(None, (uncertain, chance)))
