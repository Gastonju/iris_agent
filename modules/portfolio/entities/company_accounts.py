"""Comptes d'une entreprise, par an ou par trimestre, tels qu'elle les a publiés."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum


class Figure(StrEnum):
    """Chiffres lus dans les comptes, en unités entières (jamais en milliers ou en millions)."""

    REVENUE = "revenue"
    OPERATING_PROFIT = "operating_profit"
    NET_INCOME = "net_income"
    NET_INCOME_GROUP = "net_income_group"
    # Ce qui reste aux actions ordinaires, une fois servis les actionnaires prioritaires.
    NET_INCOME_COMMON = "net_income_common"
    EPS_BASIC = "eps_basic"
    EPS_DILUTED = "eps_diluted"
    # Moyenne de la période, en comptant les actions promises aux salariés et aux créanciers.
    DILUTED_SHARES = "diluted_shares"
    OPERATING_CASH_FLOW = "operating_cash_flow"
    INVESTING_CASH_FLOW = "investing_cash_flow"
    FINANCING_CASH_FLOW = "financing_cash_flow"
    ASSETS = "assets"
    EQUITY_AND_LIABILITIES = "equity_and_liabilities"
    EQUITY = "equity"
    EQUITY_GROUP = "equity_group"
    CASH = "cash"
    # Ventes déjà signées, pas encore livrées.
    ORDER_BACKLOG = "order_backlog"
    # Prix payé pour des sociétés rachetées : s'il bondit, la croissance a été achetée.
    GOODWILL = "goodwill"


class Rejection(StrEnum):
    """Pourquoi un chiffre trouvé dans les comptes n'est pas montré."""

    SELF_CONTRADICTED = "report_contradicts_itself"
    BELOW_PART = "total_below_one_of_its_parts"
    YEAR_MISMATCH = "quarter_contradicts_the_year"
    SCOPE_CHANGED = "scope_changed_between_reports"
    PARTS_MISMATCH = "quarters_do_not_add_up"
    UNLIKELY_SIZE = "unlikely_size"
    NEGATIVE_SALES = "negative_sales"


Period = tuple[date, date]


@dataclass(frozen=True, slots=True)
class Origin:
    """D'où vient un chiffre : publié tel quel, ou calculé par soustraction de deux cumuls.

    Attributes:
        tag: Étiquette officielle sous laquelle la société l'a rangé.
        whole: Pour un chiffre calculé, la période entière (le plus souvent l'exercice).
        part: Pour un chiffre calculé, le début de cette période, qui en a été ôté.
        verified: Calcul confirmé : les trimestres publiés redonnent bien le cumul ôté.
        restated: La société a corrigé ce chiffre depuis sa première publication.
    """

    tag: str
    whole: Period | None = None
    part: Period | None = None
    verified: bool = False
    restated: bool = False

    @property
    def derived(self) -> bool:
        """Vrai pour un chiffre calculé, faux pour un chiffre publié tel quel."""
        return self.whole is not None


@dataclass(frozen=True)
class FiscalPeriod:
    """Un exercice ou un trimestre.

    Attributes:
        start: Premier jour.
        end: Dernier jour.
        figures: Chiffres retenus. Un chiffre absent des comptes est absent d'ici, jamais zéro.
        origins: D'où vient chacun d'eux.
        rejected: Chiffres trouvés, mais trop douteux pour être montrés.
    """

    start: date
    end: date
    figures: Mapping[Figure, float]
    origins: Mapping[Figure, Origin] = field(default_factory=dict)
    rejected: Mapping[Figure, Rejection] = field(default_factory=dict)


@dataclass(frozen=True)
class CompanyAccounts:
    """Exercices ou trimestres, jamais mélangés, du plus récent au plus ancien.

    Toujours les comptes du groupe entier. `standard` est la norme des étiquettes.
    """

    currency: str
    periods: tuple[FiscalPeriod, ...]
    standard: str = ""
