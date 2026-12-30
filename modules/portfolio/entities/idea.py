"""Une idée à étudier : des ventes en forte hausse, une action en forte chute, et aucune raison vue.

Ce n'est ni un conseil ni une prévision. Chaque idée porte ce qui la contredit et ce qui la rendrait
fausse, et reste au bilan quoi qu'il arrive. La même liste est montrée à tout le monde.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from modules.portfolio.entities.corporate_action import PriceJump
from modules.portfolio.entities.official_filing import OfficialFiling
from modules.portfolio.entities.quote import Quote
from modules.portfolio.entities.statement import StatementHistory


class Market(StrEnum):
    """Où Iris lit les comptes d'une société, donc ce qu'elle a pu vérifier."""

    # Chaque trimestre, dans les documents officiels de la SEC, annonces de résultats comprises.
    AMERICAN = "american"
    # Chaque semestre, dans les chiffres relevés par Sparcero. Aucune annonce n'est lue.
    WORLD = "world"


class Region(StrEnum):
    """Partie du monde d'une société, dans l'ordre où elles sont proposées."""

    UNITED_STATES = "united_states"
    FRANCE = "france"
    EUROPE = "europe"
    ASIA = "asia"
    ELSEWHERE = "elsewhere"


class Theme(StrEnum):
    """Grand thème d'une société, dans l'ordre où ils sont proposés."""

    ELECTRONICS = "electronics"
    SOFTWARE = "software"
    HEALTH = "health"
    ENERGY = "energy"
    INDUSTRY = "industry"
    MATERIALS = "materials"
    CONSUMER = "consumer"
    TRANSPORT = "transport"
    MEDIA = "media"
    OTHER = "other"


class Obstacle(StrEnum):
    """Ce qui écarte une société : une raison visible à sa chute, ou un fait incertain."""

    DILUTION = "dilution"
    CASH_GOES_OUT = "cash_goes_out"
    OPERATING_LOSS = "operating_loss"
    SLOWING_GROWTH = "slowing_growth"
    BOUGHT_GROWTH = "bought_growth"
    FALLING_MARGIN = "falling_margin"
    FALLING_BACKLOG = "falling_backlog"
    LOWERED_GUIDANCE = "lowered_guidance"
    # Les revenus d'une banque, d'un assureur ou d'une foncière ne se lisent pas comme des ventes.
    OTHER_BUSINESS = "other_business"
    UNCLEAR_ACCOUNTS = "unclear_accounts"
    NO_ANNOUNCEMENT = "no_announcement"
    # Une annonce plus récente que les comptes : ils ne disent plus où en est la société.
    NEWER_ANNOUNCEMENT = "newer_announcement"
    # D'après la rubrique d'une déclaration à la SEC, dans l'année écoulée.
    BANKRUPTCY = "bankruptcy"
    LISTING_NOTICE = "listing_notice"
    UNRELIABLE_ACCOUNTS = "unreliable_accounts"
    # Elle a prévenu que ses prochains comptes ne sortiraient pas à temps.
    LATE_ACCOUNTS = "late_accounts"


class Doubt(StrEnum):
    """Argument contre une idée, du plus fort au moins fort."""

    # Son prix suppose, dix ans de suite, une croissance plus forte que celle qu'elle a eue.
    DEMANDING_PRICE = "demanding_price"
    GUIDED_SLOWDOWN = "guided_slowdown"
    # Pendant sa chute, elle a dû déclarer un évènement : `Idea.events` dit lequel.
    DECLARED_EVENT = "declared_event"
    COMMODITY_PRICE = "commodity_price"
    PEAK_MARGIN = "peak_margin"
    # Les ventes ne font que revenir à leur niveau d'il y a deux ans.
    REBOUND = "rebound"
    UNPAID_SALES = "unpaid_sales"
    PILING_STOCKS = "piling_stocks"
    # Les actions qui bougeaient comme la sienne ont chuté aussi.
    NEIGHBOURS_FELL = "neighbours_fell"
    # Remplace le précédent, d'après le code du métier, si ses voisines sont inconnues.
    WHOLE_SECTOR = "whole_sector"
    HEAVY_DEBT = "heavy_debt"
    # Les chiffres reçus ne disent pas si elle a racheté d'autres sociétés.
    MAYBE_BOUGHT = "maybe_bought"
    # Toujours vrai : ne pas avoir trouvé la raison ne veut pas dire qu'il n'y en a pas. Celui-ci et
    # le suivant ont un chiffre si la société a chuté bien plus que ses voisines : ce qu'elle a
    # perdu de plus qu'elles, au moins.
    UNKNOWN_CAUSE = "unknown_cause"
    # Plus fort que le précédent : Iris n'a même pas pu lire ce que la société a annoncé.
    UNREAD_NEWS = "unread_news"
    PAID_IN_SHARES = "paid_in_shares"
    # Sa chute n'a repris qu'une partie de sa hausse.
    STILL_HIGH = "still_high"
    # Un argument ajouté depuis, que cet Iris ne sait pas dire. Jamais publié.
    NEEDS_UPDATE = "needs_update"

    @classmethod
    def _missing_(cls, _value: object) -> Doubt:
        # Le taire ferait paraître la société plus solide qu'elle ne l'est.
        return cls.NEEDS_UPDATE


class EventKind(StrEnum):
    """Évènement qu'une société américaine a déclaré, d'après sa seule rubrique."""

    ENDED_CONTRACT = "ended_contract"
    DEBT_DUE = "debt_due"
    RESTRUCTURING = "restructuring"
    IMPAIRMENT = "impairment"
    NEW_AUDITOR = "new_auditor"
    # Un départ, une arrivée ou une prime : la rubrique ne dit pas lequel. Un simple fait.
    LEADERSHIP = "leadership"


# Ils disent ce qu'Iris ignore, pas ce qui ne va pas : seuls, ils ne contredisent rien.
_VAGUE_DOUBTS = frozenset(
    {Doubt.MAYBE_BOUGHT, Doubt.UNKNOWN_CAUSE, Doubt.UNREAD_NEWS, Doubt.NEEDS_UPDATE}
)


# Sans cette marge, l'arrondi du calcul ferait échouer des ventes tombées juste sur le seuil.
_ROUNDING = 1e-9
# Un quart de moins que ses voisines : leur baisse ne suffit plus à expliquer la sienne.
OWN_FALL = -0.25


@dataclass(frozen=True)
class Argument:
    """Un argument contre une idée, et le chiffre qui le porte. `None` s'il n'en a pas."""

    doubt: Doubt
    value: float | None = None


@dataclass(frozen=True)
class CompanyEvent:
    """Un évènement déclaré à la SEC, le jour de sa déclaration, et l'adresse de celle-ci."""

    kind: EventKind
    day: date
    source: str


@dataclass(frozen=True)
class SalesForecast:
    """Ventes que la direction prévoit pour le prochain trimestre, dans la devise des comptes.

    Attributes:
        low: Le bas de sa prévision.
        high: Le haut.
        year_ago: Ventes du même trimestre, un an plus tôt.
    """

    low: float
    high: float
    year_ago: float

    @property
    def least_growth(self) -> float:
        """Hausse sur un an que donnerait le bas de la prévision."""
        return self.low / self.year_ago - 1

    @property
    def most_growth(self) -> float:
        """Hausse sur un an que donnerait le haut."""
        return self.high / self.year_ago - 1


@dataclass(frozen=True)
class ChangeRange:
    """Évolution connue à peu près : entre -0,30 et -0,22, selon la façon de la mesurer."""

    low: float
    high: float

    def compare(self, change: float) -> ChangeRange:
        """Écart d'une autre évolution avec celle-ci : -0,29 si elle finit 29 % plus bas."""
        return ChangeRange((1 + change) / (1 + self.high) - 1, (1 + change) / (1 + self.low) - 1)


@dataclass(frozen=True)
class TradedPrice:
    """Cours de clôture d'un jour, et l'argent échangé ce jour-là, dans la même devise."""

    close: float
    turnover: float


@dataclass(frozen=True)
class Listing:
    """Un titre coté d'une société.

    Attributes:
        ticker: Son code en bourse, dans son pays.
        isin: Son code international.
        prices: Ses cours bruts, par jour de bourse, tous dans la même devise.
        jumps: Ses sauts de prix, expliqués ou non.
    """

    ticker: str
    isin: str
    prices: Mapping[date, TradedPrice]
    jumps: tuple[PriceJump, ...] = ()


@dataclass(frozen=True)
class Announcement:
    """Annonce de résultats d'une société. Le texte est le sien, à son avantage."""

    day: date
    text: str
    source: str


@dataclass(frozen=True)
class Abroad:
    """Ce qui remplace le code SIC pour une société dont les comptes ne sont pas à la SEC.

    Attributes:
        region: Sa partie du monde.
        country: Son pays, en anglais, comme l'écrit la source.
        sector: Son métier, pour la comparer à ses voisines. Jamais publié.
        theme: Son grand thème.
    """

    region: Region
    country: str
    sector: str
    theme: Theme


@dataclass(frozen=True)
class Candidate:
    """Ce qu'il faut savoir d'une société pour chercher si elle est une idée.

    Attributes:
        company: Son numéro à la SEC, ou le code ISIN de son action hors des États-Unis.
        name: Son nom.
        sic: Code de son métier à la SEC, vide s'il est inconnu.
        history: Ses comptes, par trimestre, ou par semestre hors des États-Unis.
        listings: Ses titres cotés.
        announcements: Ses annonces de résultats.
        abroad: Ce qu'on sait d'elle si ses comptes ne sont pas à la SEC.
        quote: Le cours qu'emploie sa fiche, quelle que soit la devise de ses titres. `None` si elle
            n'en a pas : ce que suppose son prix est alors inconnu.
        filings: Ses autres déclarations à la SEC de l'année écoulée. `None` si Iris ne les a pas
            lues.
    """

    company: str
    name: str
    sic: str
    history: StatementHistory
    listings: tuple[Listing, ...]
    announcements: tuple[Announcement, ...] = ()
    abroad: Abroad | None = None
    quote: Quote | None = None
    filings: tuple[OfficialFiling, ...] | None = None

    @property
    def market(self) -> Market:
        """Où ses comptes sont lus."""
        return Market.WORLD if self.abroad else Market.AMERICAN


@dataclass(frozen=True)
class Idea:
    """Une société qui passe le tri, telle qu'elle est ce jour-là.

    Attributes:
        company: Numéro de la société à la SEC, ou code ISIN de son action hors des États-Unis.
        name: Son nom.
        ticker: Son code en bourse.
        isin: Code du titre dont vient le cours.
        market: Où ses comptes ont été lus.
        region: Sa partie du monde.
        country: Son pays, en anglais, vide si ses comptes sont à la SEC.
        theme: Son grand thème.
        period_end: Dernier jour de la période comparée à la même, un an plus tôt : un trimestre,
            ou un semestre hors des États-Unis.
        accounts_day: Jour où ses comptes sont sortis, `None` s'il est inconnu.
        accounts_source: Page officielle de ces comptes, vide s'il n'y en a pas de publique.
        announcement_day: Jour de sa dernière annonce, `None` si Iris n'en connaît aucune.
        announcement_source: Page officielle de cette annonce, vide si Iris n'en connaît aucune.
        currency: Devise des ventes.
        revenue: Ventes de la période.
        growth: Leur hausse sur un an.
        growth_before: La même, une période plus tôt.
        margin: Marge opérationnelle de la période : le résultat avant intérêts et impôt. Hors des
            États-Unis, gains exceptionnels compris.
        margin_before: La même, un an plus tôt.
        backlog_growth: Variation sur un an des commandes à livrer, d'après ses comptes, sinon
            d'après son annonce. `None` si elle est inconnue.
        guidance_raised: Vrai si la direction dit relever ses prévisions.
        price_day: Jour du dernier cours.
        price: Ce cours, dans la devise de la liste.
        high_day: Jour du plus haut des six derniers mois.
        high: Ce plus haut, dans la même devise, corrigé des divisions d'actions.
        arguments: Ce qui contredit l'idée, le plus fort en premier. Jamais vide.
        next_accounts_by: Jour où ses prochains comptes doivent être sortis, d'après la loi.
        moves_with: Autres idées du jour dont l'action bouge comme la sienne : un seul pari.
        traded_a_day: Argent échangé un jour ordinaire du dernier mois, là où vient le cours, dans
            la devise de la liste. `None` dans un fichier d'avant cette mesure.
        year_change: Variation de l'action sur un an, sans les dividendes. `None` si elle n'est pas
            cotée depuis un an, si son prix a sauté sans explication, ou dans un fichier d'avant.
        next_accounts_expected: Jour vers lequel ces comptes devraient sortir, d'après le délai de
            ses derniers comptes de même sorte, annuels ou trimestriels. `None` si ce délai est
            inconnu, si ce jour est passé ou n'est pas avant `next_accounts_by`, ou dans un fichier
            d'avant.
        net_margin: Marge nette de la période. Comme les suivants, `None` si elle est inconnue, ou
            dans un fichier d'avant.
        free_cash_flow: Argent resté sur douze mois une fois payés les équipements, dans la devise
            des ventes.
        cash_yield: Ce même argent, en part de ce que vaut la société en bourse.
        twelve_months_end: Dernier jour des douze mois d'où viennent ces deux chiffres et
            `needed_growth`. Bien avant `period_end` s'il manque un trimestre : c'est alors le
            dernier exercice.
        needed_growth: Croissance annuelle que son prix suppose, dix ans de suite, pour gagner
            9 % par an : la même que dans sa fiche (voir `Expectation.needed`).
        is_from_profit: Vrai si cette croissance part de ses bénéfices, faute d'argent libre connu.
        unusual_cash: Part de ses ventes devenue de l'argent libre, comparée à son habitude : 2 si
            elle est deux fois plus haute. `None` aussi si l'année est ordinaire.
        actual_growth: Croissance annuelle de ses ventes, sur `actual_years` ans.
        actual_years: Nombre d'années de cette croissance.
        forecast: Ventes que sa direction prévoit pour le prochain trimestre.
        market_change: Ce que l'action du milieu, parmi toutes les sociétés lues, a fait depuis
            `high_day`.
        neighbours: Ce qu'a fait depuis `high_day` l'action du milieu, parmi les quinze qui
            bougeaient le plus comme la sienne avant ce jour.
        events: Évènements déclarés à la SEC depuis `high_day`, le dernier de chaque sorte. `None`
            si ces déclarations n'ont pas été lues.
    """

    company: str
    name: str
    ticker: str
    isin: str
    market: Market
    region: Region
    country: str
    theme: Theme
    period_end: date
    accounts_day: date | None
    accounts_source: str
    announcement_day: date | None
    announcement_source: str
    currency: str
    revenue: float
    growth: float
    growth_before: float
    margin: float
    margin_before: float
    backlog_growth: float | None
    guidance_raised: bool
    price_day: date
    price: float
    high_day: date
    high: float
    arguments: tuple[Argument, ...]
    next_accounts_by: date
    moves_with: tuple[str, ...] = ()
    traded_a_day: float | None = None
    year_change: float | None = None
    next_accounts_expected: date | None = None
    net_margin: float | None = None
    free_cash_flow: float | None = None
    cash_yield: float | None = None
    twelve_months_end: date | None = None
    needed_growth: float | None = None
    is_from_profit: bool = False
    unusual_cash: float | None = None
    actual_growth: float | None = None
    actual_years: int | None = None
    forecast: SalesForecast | None = None
    market_change: float | None = None
    neighbours: ChangeRange | None = None
    events: tuple[CompanyEvent, ...] | None = None

    @property
    def can_be_shown(self) -> bool:
        """A-t-elle un document officiel daté, et un argument précis contre elle ?

        Sans l'un des deux, la personne n'aurait rien pour juger. Elle reste suivie au bilan.
        """
        is_argued = any(argument.doubt not in _VAGUE_DOUBTS for argument in self.arguments)
        return is_argued and bool(self.accounts_source) and self.accounts_day is not None

    @property
    def fall(self) -> float:
        """Écart entre le dernier cours et le plus haut : -0,4 pour une chute de 40 %."""
        return self.price / self.high - 1

    @property
    def fell_like_neighbours(self) -> bool:
        """La baisse de ses voisines suffit-elle à expliquer la sienne, dans tous les cas ?"""
        return self.neighbours is not None and self.neighbours.compare(self.fall).low >= OWN_FALL

    @property
    def least_growth(self) -> float:
        """Hausse des ventes sous laquelle, à la prochaine période, l'idée est fausse.

        Le bas de ce que la direction prévoit elle-même, sinon la moitié de la dernière hausse.
        """
        return self.growth / 2 if self.forecast is None else self.forecast.least_growth


@dataclass(frozen=True)
class SearchSteps:
    """Sociétés restantes après chaque étape du tri, pour un marché.

    Aux États-Unis, la croissance est cherchée avant la chute. Ailleurs c'est l'inverse : seuls les
    comptes des sociétés dont l'action a chuté sont demandés.

    Attributes:
        examined: Celles dont les comptes et le cours sont récents et lisibles. Hors des
            États-Unis, le cours suffit.
        growing: Aux États-Unis, celles dont les ventes montent fort ; ailleurs, celles dont
            l'action a en plus beaucoup baissé.
        fallen: Aux États-Unis, celles dont l'action a en plus beaucoup baissé ; ailleurs, toutes
            celles dont l'action a beaucoup baissé et dont les comptes sont récents et lisibles.
        obstacles: Ce qui a écarté les autres. Une même société peut avoir plusieurs obstacles.
    """

    examined: int = 0
    growing: int = 0
    fallen: int = 0
    obstacles: Mapping[Obstacle, int] = field(default_factory=dict)


@dataclass(frozen=True)
class IdeaSearch:
    """Résultat d'un tri : les idées du jour, par ordre alphabétique, et leur compte.

    Un marché dont les données manquent ce jour-là n'est pas dans `steps`. Pour `bets`, voir
    `IdeaBook`.
    """

    ideas: tuple[Idea, ...]
    steps: Mapping[Market, SearchSteps]
    bets: float | None = None


@dataclass(frozen=True)
class TrackedIdea:
    """Une idée figée le jour de sa sortie, et ce qu'elle est devenue. Jamais effacée.

    Attributes:
        company: Numéro de la société à la SEC, ou code ISIN de son action hors des États-Unis.
        name: Son nom.
        ticker: Son code en bourse.
        isin: Code du titre suivi.
        found_on: Jour où l'idée est sortie.
        period_end: Trimestre ou semestre qui l'a fait sortir.
        growth: Hausse des ventes cette période-là.
        among_first: Vrai si elle pouvait être affichée ce jour-là, sans choix de la personne.
        price_day: Jour du cours de départ.
        price: Cours de départ, dans la devise de la liste.
        measured_on: Jour du dernier cours qui a servi à la mesurer.
        gain: Variation de l'action entre ces deux jours, sans les dividendes.
        fund_gain: Variation du fonds Monde entre les mêmes jours, `None` s'il est inconnu.
        next_period_end: Période qui a donné la réponse, `None` tant qu'elle n'est pas connue.
        next_growth: Hausse des ventes de cette période, `None` si elle n'est pas calculable.
        is_worst_case: Vrai si l'action a sauté sans explication : `gain` est alors le moins
            favorable des résultats possibles.
        is_stale: Vrai si plus aucun cours n'est arrivé depuis `measured_on`.
        least_growth: Hausse sous laquelle la croissance n'a pas tenu, fixée ce jour-là. `None` pour
            une idée sortie avant ce champ : c'est alors la moitié de `growth`.
    """

    company: str
    name: str
    ticker: str
    isin: str
    found_on: date
    period_end: date
    growth: float
    among_first: bool
    price_day: date
    price: float
    measured_on: date
    gain: float = 0.0
    fund_gain: float | None = None
    next_period_end: date | None = None
    next_growth: float | None = None
    is_worst_case: bool = False
    is_stale: bool = False
    least_growth: float | None = None

    @property
    def held(self) -> bool | None:
        """La croissance a-t-elle tenu ? `None` sans réponse."""
        if self.next_growth is None:
            return None
        least = self.growth / 2 if self.least_growth is None else self.least_growth
        return self.next_growth >= least - _ROUNDING

    @property
    def is_too_early(self) -> bool:
        """Aucun cours n'est sorti depuis le cours de départ : `gain` ne dit encore rien."""
        return self.measured_on <= self.price_day and not self.is_stale

    @property
    def lead(self) -> float | None:
        """Avance de l'action sur le fonds Monde, `None` si l'un des deux est inconnu."""
        return None if self.fund_gain is None else self.gain - self.fund_gain


@dataclass(frozen=True)
class IdeaBook:
    """Tout ce qui est publié sur les idées cherchées dans une devise.

    Tous ses cours et tous ses gains sont dans cette devise.

    Attributes:
        searched_on: Jour du dernier tri.
        prices_until: Dernier jour de cours connu.
        steps: Compte des étapes de ce tri, pour chaque marché cherché ce jour-là.
        ideas: Idées du jour, par ordre alphabétique.
        tracked: Toutes les idées sorties depuis le début, de la plus ancienne à la plus récente.
        bets: Paris vraiment différents que font les idées montrées sans choix de la personne, à
            montants égaux : 1 si elles bougent toujours ensemble. `None` s'il y en a moins de
            deux, si leurs cours ne se comparent pas, ou dans un fichier d'avant cette mesure.
    """

    searched_on: date
    prices_until: date
    steps: Mapping[Market, SearchSteps]
    ideas: tuple[Idea, ...] = ()
    tracked: tuple[TrackedIdea, ...] = ()
    bets: float | None = None
