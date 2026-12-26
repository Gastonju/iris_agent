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
from modules.portfolio.entities.statement import StatementHistory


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


class Doubt(StrEnum):
    """Argument contre une idée, du plus fort au moins fort."""

    # Les ventes ne font que revenir à leur niveau d'il y a deux ans.
    REBOUND = "rebound"
    UNPAID_SALES = "unpaid_sales"
    PILING_STOCKS = "piling_stocks"
    WHOLE_SECTOR = "whole_sector"
    HEAVY_DEBT = "heavy_debt"
    # Toujours vrai : ne pas avoir trouvé la raison ne veut pas dire qu'il n'y en a pas.
    UNKNOWN_CAUSE = "unknown_cause"


@dataclass(frozen=True)
class Argument:
    """Un argument contre une idée, et le chiffre qui le porte. `None` s'il n'en a pas."""

    doubt: Doubt
    value: float | None = None


@dataclass(frozen=True)
class TradedPrice:
    """Cours de clôture d'un jour, et l'argent échangé ce jour-là, dans la même devise."""

    close: float
    turnover: float


@dataclass(frozen=True)
class Listing:
    """Un titre coté d'une société.

    Attributes:
        ticker: Son code en bourse aux États-Unis.
        isin: Son code international.
        prices: Ses cours bruts en euros, par jour de bourse.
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
class Candidate:
    """Ce qu'il faut savoir d'une société pour chercher si elle est une idée."""

    company: str
    name: str
    sic: str
    history: StatementHistory
    listings: tuple[Listing, ...]
    announcements: tuple[Announcement, ...] = ()


@dataclass(frozen=True)
class Idea:
    """Une société qui passe le tri, telle qu'elle est ce jour-là.

    Attributes:
        company: Numéro de la société à la SEC.
        name: Son nom.
        ticker: Son code en bourse.
        isin: Code du titre dont vient le cours.
        sic: Code de son métier, vide s'il est inconnu.
        quarter_end: Dernier jour du trimestre comparé au même, un an plus tôt.
        accounts_day: Jour où ses comptes sont sortis.
        accounts_source: Page officielle de ces comptes.
        announcement_day: Jour de l'annonce de résultats.
        announcement_source: Page officielle de cette annonce.
        currency: Devise des ventes.
        revenue: Ventes du trimestre.
        growth: Leur hausse sur un an.
        growth_before: La même, un trimestre plus tôt.
        margin: Marge opérationnelle du trimestre.
        margin_before: La même, un an plus tôt.
        backlog_growth: Variation sur un an des commandes à livrer, `None` si elle n'en publie pas.
        guidance_raised: Vrai si la direction dit relever ses prévisions.
        price_day: Jour du dernier cours.
        price: Ce cours, en euros.
        high_day: Jour du plus haut des six derniers mois.
        high: Ce plus haut, en euros, corrigé des divisions d'actions.
        arguments: Ce qui contredit l'idée, le plus fort en premier. Jamais vide.
        next_accounts_by: Jour où ses prochains comptes doivent être sortis, d'après la loi.
        moves_with: Autres idées du jour dont l'action bouge comme la sienne : un seul pari.
    """

    company: str
    name: str
    ticker: str
    isin: str
    sic: str
    quarter_end: date
    accounts_day: date
    accounts_source: str
    announcement_day: date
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

    @property
    def fall(self) -> float:
        """Écart entre le dernier cours et le plus haut : -0,4 pour une chute de 40 %."""
        return self.price / self.high - 1

    @property
    def least_growth(self) -> float:
        """Hausse des ventes sous laquelle, au prochain trimestre, l'idée est fausse."""
        return self.growth / 2


@dataclass(frozen=True)
class SearchSteps:
    """Sociétés restantes après chaque étape du tri.

    Attributes:
        examined: Celles dont les comptes et le cours sont récents et lisibles.
        growing: Parmi elles, celles dont les ventes montent fort.
        fallen: Parmi elles, celles dont l'action a beaucoup baissé.
        obstacles: Ce qui a écarté les autres. Une même société peut avoir plusieurs obstacles.
    """

    examined: int = 0
    growing: int = 0
    fallen: int = 0
    obstacles: Mapping[Obstacle, int] = field(default_factory=dict)


@dataclass(frozen=True)
class IdeaSearch:
    """Résultat d'un tri : les idées du jour, la plus appuyée en premier, et leur compte."""

    ideas: tuple[Idea, ...]
    steps: SearchSteps


@dataclass(frozen=True)
class TrackedIdea:
    """Une idée figée le jour de sa sortie, et ce qu'elle est devenue. Jamais effacée.

    Attributes:
        company: Numéro de la société à la SEC.
        name: Son nom.
        ticker: Son code en bourse.
        isin: Code du titre suivi.
        found_on: Jour où l'idée est sortie.
        quarter_end: Trimestre qui l'a fait sortir.
        growth: Hausse des ventes ce trimestre-là.
        among_first: Vrai si elle faisait partie des trois affichées d'office ce jour-là.
        price_day: Jour du cours de départ.
        price: Cours de départ, en euros.
        measured_on: Jour du dernier cours qui a servi à la mesurer.
        gain: Variation de l'action entre ces deux jours, sans les dividendes.
        fund_gain: Variation du fonds Monde entre les mêmes jours, `None` s'il est inconnu.
        next_quarter_end: Trimestre qui a donné la réponse, `None` tant qu'elle n'est pas connue.
        next_growth: Hausse des ventes à ce trimestre, `None` si elle n'est pas calculable.
        is_worst_case: Vrai si l'action a sauté sans explication : `gain` est alors le moins
            favorable des résultats possibles.
        is_stale: Vrai si plus aucun cours n'est arrivé depuis `measured_on`.
    """

    company: str
    name: str
    ticker: str
    isin: str
    found_on: date
    quarter_end: date
    growth: float
    among_first: bool
    price_day: date
    price: float
    measured_on: date
    gain: float = 0.0
    fund_gain: float | None = None
    next_quarter_end: date | None = None
    next_growth: float | None = None
    is_worst_case: bool = False
    is_stale: bool = False

    @property
    def held(self) -> bool | None:
        """La croissance a-t-elle gardé la moitié de sa force ? `None` sans réponse."""
        return None if self.next_growth is None else self.next_growth >= self.growth / 2

    @property
    def lead(self) -> float | None:
        """Avance de l'action sur le fonds Monde, `None` si l'un des deux est inconnu."""
        return None if self.fund_gain is None else self.gain - self.fund_gain


@dataclass(frozen=True)
class IdeaBook:
    """Tout ce qui est publié sur les idées.

    Attributes:
        searched_on: Jour du dernier tri.
        prices_until: Dernier jour de cours connu.
        steps: Compte des étapes de ce tri.
        ideas: Idées du jour, la plus appuyée en premier.
        tracked: Toutes les idées sorties depuis le début, de la plus ancienne à la plus récente.
    """

    searched_on: date
    prices_until: date
    steps: SearchSteps
    ideas: tuple[Idea, ...] = ()
    tracked: tuple[TrackedIdea, ...] = ()
