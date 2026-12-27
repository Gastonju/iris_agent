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

    GROSS_PROFIT = "gross_profit"
    COST_OF_REVENUE = "cost_of_revenue"
    RESEARCH_DEVELOPMENT = "research_development"
    DEPRECIATION_AMORTIZATION = "depreciation_amortization"
    INTEREST_EXPENSE = "interest_expense"
    PRETAX_INCOME = "pretax_income"
    # Positif quand la société paie, négatif quand elle reçoit un crédit d'impôt.
    INCOME_TAX = "income_tax"
    # Bénéfice des activités vendues ou fermées, qui ne se répétera pas.
    DISCONTINUED_INCOME = "discontinued_income"

    # Les sorties d'argent sont écrites en positif, comme dans les rapports.
    CAPEX = "capex"
    CAPEX_TANGIBLE = "capex_tangible"
    CAPEX_INTANGIBLE = "capex_intangible"
    # Logiciels développés en interne ou achetés, que des sociétés américaines montrent à part.
    CAPEX_SOFTWARE = "capex_software"
    # Intérêts rangés hors de la trésorerie d'exploitation, ce que permet la norme IFRS.
    INTEREST_PAID_IN_FINANCING = "interest_paid_in_financing"
    STOCK_COMPENSATION = "stock_compensation"
    # Argent dépensé pour racheter d'autres sociétés.
    ACQUISITIONS = "acquisitions"
    DIVIDENDS_PAID = "dividends_paid"
    DIVIDEND_PER_SHARE = "dividend_per_share"

    CURRENT_ASSETS = "current_assets"
    CURRENT_LIABILITIES = "current_liabilities"
    LIABILITIES = "liabilities"
    SHORT_TERM_INVESTMENTS = "short_term_investments"
    CASH_AND_INVESTMENTS = "cash_and_investments"  # Les deux ensemble, en un seul chiffre.
    LISTED_SHARES = "listed_shares"  # Actions d'autres sociétés, à leur cours du jour.
    RECEIVABLES = "receivables"
    INVENTORY = "inventory"
    # Ce que valent les actions servies avant les ordinaires.
    PREFERRED_EQUITY = "preferred_equity"
    SHARES_OUTSTANDING = "shares_outstanding"

    # La dette n'a pas une étiquette mais six : chaque société en choisit quelques-unes.
    DEBT = "debt"
    LONG_TERM_DEBT = "long_term_debt"  # Part remboursée dans l'année comprise.
    NONCURRENT_DEBT = "noncurrent_debt"
    CURRENT_DEBT = "current_debt"  # Tout ce qui se rembourse dans l'année.
    CURRENT_PORTION_OF_DEBT = "current_portion_of_debt"
    SHORT_TERM_DEBT = "short_term_debt"  # Emprunté dès le départ pour moins d'un an.
    OTHER_CURRENT_DEBT = "other_current_debt"  # Sous une étiquette au sens flou.
    LEASES = "leases"
    NONCURRENT_LEASES = "noncurrent_leases"
    CURRENT_LEASES = "current_leases"

    # Intérêts reçus par ceux dont c'est le métier : c'est à cela qu'on reconnaît une banque.
    INTEREST_REVENUE = "interest_revenue"
    NET_INTEREST_INCOME = "net_interest_income"
    NONINTEREST_INCOME = "noninterest_income"
    NONINTEREST_EXPENSE = "noninterest_expense"
    LOANS = "loans"
    # Prêts dont la banque ne compte plus les intérêts, faute d'espérer les toucher.
    NONACCRUAL_LOANS = "nonaccrual_loans"
    DEPOSITS = "deposits"
    LEASE_INCOME = "lease_income"
    PREMIUMS_EARNED = "premiums_earned"
    CLAIMS = "claims"


# Unité d'un nombre de titres, à la place d'une devise.
SHARES = "shares"
COUNTED_IN_SHARES = frozenset({Figure.DILUTED_SHARES, Figure.SHARES_OUTSTANDING})

# Montants pour une seule action. Ils ne s'additionnent pas d'un trimestre à l'autre : une division
# d'actions ou une moyenne différente fausserait la somme.
PER_SHARE = frozenset({Figure.EPS_BASIC, Figure.EPS_DILUTED, Figure.DIVIDEND_PER_SHARE})

# Une moyenne ne s'obtient pas par soustraction de deux cumuls.
AVERAGES = frozenset({Figure.DILUTED_SHARES})

# Une valeur négative y trahit une erreur de signe dans le rapport. Les salaires en actions et les
# sinistres n'y sont pas : une reprise les rend parfois négatifs pour de bon.
NEVER_NEGATIVE = COUNTED_IN_SHARES | {
    Figure.ASSETS,
    Figure.GOODWILL,
    Figure.ORDER_BACKLOG,
    Figure.COST_OF_REVENUE,
    Figure.RESEARCH_DEVELOPMENT,
    Figure.DEPRECIATION_AMORTIZATION,
    Figure.INTEREST_EXPENSE,
    Figure.CAPEX,
    Figure.CAPEX_TANGIBLE,
    Figure.CAPEX_INTANGIBLE,
    Figure.CAPEX_SOFTWARE,
    Figure.INTEREST_PAID_IN_FINANCING,
    Figure.DIVIDENDS_PAID,
    Figure.DIVIDEND_PER_SHARE,
    Figure.CURRENT_ASSETS,
    Figure.CURRENT_LIABILITIES,
    Figure.LIABILITIES,
    Figure.SHORT_TERM_INVESTMENTS,
    Figure.CASH_AND_INVESTMENTS,
    Figure.LISTED_SHARES,
    Figure.RECEIVABLES,
    Figure.INVENTORY,
    Figure.PREFERRED_EQUITY,
    Figure.DEBT,
    Figure.LONG_TERM_DEBT,
    Figure.NONCURRENT_DEBT,
    Figure.CURRENT_DEBT,
    Figure.CURRENT_PORTION_OF_DEBT,
    Figure.SHORT_TERM_DEBT,
    Figure.OTHER_CURRENT_DEBT,
    Figure.LEASES,
    Figure.NONCURRENT_LEASES,
    Figure.CURRENT_LEASES,
    Figure.NONINTEREST_EXPENSE,
    Figure.LOANS,
    Figure.NONACCRUAL_LOANS,
    Figure.DEPOSITS,
    Figure.LEASE_INCOME,
    Figure.PREMIUMS_EARNED,
}


class Rejection(StrEnum):
    """Pourquoi un chiffre trouvé dans les comptes n'est pas montré."""

    SELF_CONTRADICTED = "report_contradicts_itself"
    BELOW_PART = "total_below_one_of_its_parts"
    YEAR_MISMATCH = "quarter_contradicts_the_year"
    SCOPE_CHANGED = "scope_changed_between_reports"
    PARTS_MISMATCH = "quarters_do_not_add_up"
    UNLIKELY_SIZE = "unlikely_size"
    NEGATIVE_SALES = "negative_sales"
    UNEXPECTED_SIGN = "unexpected_sign"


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


@dataclass(frozen=True, slots=True)
class Filing:
    """Rapport d'où vient une période, quand ce n'est pas le plus récent de la société."""

    published: date
    source: str


@dataclass(frozen=True)
class FiscalPeriod:
    """Un exercice ou un trimestre.

    Attributes:
        start: Premier jour.
        end: Dernier jour.
        figures: Chiffres retenus. Un chiffre absent des comptes est absent d'ici, jamais zéro.
        origins: D'où vient chacun d'eux.
        rejected: Chiffres trouvés, mais trop douteux pour être montrés.
        filing: Rapport plus ancien d'où vient cette période, `None` pour le rapport courant.
    """

    start: date
    end: date
    figures: Mapping[Figure, float]
    origins: Mapping[Figure, Origin] = field(default_factory=dict)
    rejected: Mapping[Figure, Rejection] = field(default_factory=dict)
    filing: Filing | None = None


@dataclass(frozen=True)
class CompanyAccounts:
    """Exercices ou trimestres, jamais mélangés, du plus récent au plus ancien.

    Toujours les comptes du groupe entier.

    Attributes:
        currency: Leur devise, en trois lettres.
        periods: Ces exercices ou ces trimestres.
        standard: Norme des étiquettes.
        issuer: Code LEI de la société, tel qu'un rapport européen l'écrit. Vide ailleurs.
    """

    currency: str
    periods: tuple[FiscalPeriod, ...]
    standard: str = ""
    issuer: str = ""


@dataclass(frozen=True)
class FiledAccounts:
    """Comptes d'un rapport, avec sa date de sortie et son adresse."""

    accounts: CompanyAccounts
    filing: Filing
