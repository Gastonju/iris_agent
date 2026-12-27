"""Relevé d'une période, et les montants qu'on en tire, chacun avec sa preuve."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum

from modules.portfolio.entities.company_accounts import Figure, Filing, Origin, Rejection


class Measure(StrEnum):
    """Montants que les rapports ne donnent pas tels quels : le moteur les calcule."""

    EBITDA = "ebitda"
    COMMON_INCOME = "common_income"
    TOTAL_INCOME = "total_income"
    AFTER_TAX_OPERATING_PROFIT = "after_tax_operating_profit"
    COMMON_EQUITY = "common_equity"
    TOTAL_EQUITY = "total_equity"
    TOTAL_DEBT = "total_debt"
    LEASE_DEBT = "lease_debt"
    DEBT_WITH_LEASES = "debt_with_leases"
    NET_DEBT = "net_debt"
    NET_DEBT_WITH_LEASES = "net_debt_with_leases"
    INVESTED_CAPITAL = "invested_capital"
    CAPITAL_EXPENDITURE = "capital_expenditure"
    FREE_CASH_FLOW = "free_cash_flow"
    ACCRUALS = "accruals"
    LIQUID_FUNDS = "liquid_funds"
    QUICK_ASSETS = "quick_assets"
    WORKING_CAPITAL = "working_capital"
    CAPITAL = "capital"
    BANKING_INCOME = "banking_income"

    # Ce qui dépend d'un cours.
    PRICE = "price"
    EXCHANGE_RATE = "exchange_rate"
    SPLIT_RATIO = "split_ratio"
    SHARE_COUNT = "share_count"
    MARKET_CAP = "market_cap"
    OTHER_CLAIMS = "other_claims"
    ENTERPRISE_VALUE = "enterprise_value"
    EARNINGS_PER_SHARE = "earnings_per_share"
    DIVIDENDS_PER_SHARE = "dividends_per_share"


# Montants d'un relevé rapproché d'un cours.
MARKET_MEASURES = (
    Measure.PRICE,
    Measure.SHARE_COUNT,
    Measure.MARKET_CAP,
    Measure.OTHER_CLAIMS,
    Measure.ENTERPRISE_VALUE,
    Measure.EARNINGS_PER_SHARE,
    Measure.DIVIDENDS_PER_SHARE,
)

Quantity = Figure | Measure


class Caveat(StrEnum):
    """Réserve attachée à un montant : ce qu'il faut savoir avant de s'en servir."""

    RESTATED = "restated_since_first_published"
    SUBTRACTED = "computed_by_unverified_subtraction"
    OTHER_TAG = "tag_differs_between_periods"
    EXTRA_WEEK = "one_more_week_in_one_period"
    TINY_BASE = "very_small_starting_value"
    CLOSING_ONLY = "opening_balance_missing"
    RENTS_OUTSIDE_SALES = "lease_income_may_be_outside_revenue"
    PROFIT_ABOVE_SALES = "operating_profit_above_revenue"
    GROSS_FROM_COST = "gross_profit_from_cost_of_revenue"
    PARTIAL_DEPRECIATION = "depreciation_outside_production_only"
    IMPAIRMENT_INCLUDED = "depreciation_includes_impairment"
    PREFERRED_DIVIDENDS_UNKNOWN = "preferred_dividends_unknown"
    PREFERRED_NOT_SHOWN = "preferred_equity_may_be_left_in"
    NO_MINORITY_SHOWN = "no_minority_interest_shown"
    MINORITY_LEFT_OUT = "minority_share_left_out"
    SHORT_TERM_DEBT_NOT_SHOWN = "short_term_debt_not_shown"
    LONG_TERM_DEBT_ONLY = "long_term_debt_only"
    SHORT_TERM_DEBT_LEFT_OUT = "some_short_term_debt_left_out"
    CURRENT_PORTION_UNCLEAR = "current_portion_may_be_left_out"
    DEBT_LOOKS_INCOMPLETE = "debt_small_for_its_interest"
    WIDER_INTEREST = "interest_includes_other_finance_costs"
    LEASES_IN_DEBT = "some_leases_counted_in_debt"
    LEASES_NOT_SHOWN = "leases_not_shown"
    INVESTMENTS_NOT_SHOWN = "short_term_investments_not_shown"
    INVESTMENTS_UNTAGGED = "short_term_investments_never_tagged"
    LISTED_SHARES_LEFT_OUT = "listed_shares_left_out"
    INTANGIBLES_NOT_SHOWN = "intangible_purchases_not_shown"
    INTEREST_OUTSIDE_OPERATIONS = "interest_paid_outside_operating_cash_flow"
    RENTS_OUTSIDE_OPERATIONS = "rents_paid_outside_operating_cash_flow"
    DISCONTINUED_INCLUDED = "discontinued_operations_included"
    REFERENCE_PRICE = "price_is_not_an_official_close"
    OLD_PRICE = "price_older_than_a_week"
    OLD_ACCOUNTS = "accounts_older_than_fifteen_months"
    SPLITS_NOT_CHECKED = "share_splits_not_checked"
    AVERAGE_SHARES = "average_share_count"
    SHARES_IN_THOUSANDS = "share_count_written_in_thousands_or_millions"
    SHARES_FROM_EPS = "share_count_from_earnings_per_share"
    NOT_DILUTED = "future_shares_not_counted"
    DIVIDENDS_FROM_CASH = "dividends_from_cash_paid"
    PER_SHARE_NOT_CONFIRMED = "per_share_amount_not_confirmed"


# Avec une de ces réserves, le montant est approché : le vrai peut être nettement différent.
APPROXIMATE = frozenset(
    {
        Caveat.OTHER_TAG,
        Caveat.CLOSING_ONLY,
        Caveat.RENTS_OUTSIDE_SALES,
        Caveat.GROSS_FROM_COST,
        Caveat.PARTIAL_DEPRECIATION,
        Caveat.PREFERRED_DIVIDENDS_UNKNOWN,
        Caveat.PREFERRED_NOT_SHOWN,
        Caveat.MINORITY_LEFT_OUT,
        Caveat.LONG_TERM_DEBT_ONLY,
        Caveat.SHORT_TERM_DEBT_LEFT_OUT,
        Caveat.CURRENT_PORTION_UNCLEAR,
        Caveat.DEBT_LOOKS_INCOMPLETE,
        Caveat.WIDER_INTEREST,
        Caveat.LEASES_NOT_SHOWN,
        Caveat.INVESTMENTS_UNTAGGED,
        Caveat.LISTED_SHARES_LEFT_OUT,
        Caveat.REFERENCE_PRICE,
        Caveat.AVERAGE_SHARES,
        Caveat.SHARES_FROM_EPS,
        Caveat.DIVIDENDS_FROM_CASH,
        Caveat.PER_SHARE_NOT_CONFIRMED,
    }
)


class Reason(StrEnum):
    """Pourquoi un montant ou un indicateur n'existe pas."""

    MISSING_FIGURE = "missing_figure"
    REJECTED_FIGURE = "rejected_figure"
    MIXED_UNITS = "mixed_units"
    PARTS_ABOVE_TOTAL = "parts_above_total"
    TAX_RATE_UNUSABLE = "tax_rate_unusable"
    ZERO_DENOMINATOR = "zero_denominator"
    NEGATIVE_DENOMINATOR = "negative_denominator"
    NEGATIVE_NUMERATOR = "negative_numerator"
    ZERO_BASE = "zero_base"
    LOSS_TO_PROFIT = "loss_to_profit"
    PROFIT_TO_LOSS = "profit_to_loss"
    STILL_LOSS = "still_loss"
    DIFFERENT_LENGTHS = "different_lengths"
    DIFFERENT_CONTENTS = "different_contents"
    IRREGULAR_YEAR = "irregular_year"
    NO_EARLIER_PERIOD = "no_earlier_period"
    OTHER_BUSINESS = "other_business"
    NO_PRICE = "no_price"
    PRICE_BEFORE_ACCOUNTS = "price_before_accounts"
    NO_EXCHANGE_RATE = "no_exchange_rate"
    UNEXPLAINED_PRICE_JUMP = "unexplained_price_jump"
    UNKNOWN_SHARE_RATIO = "unknown_share_ratio"
    UNCONFIRMED_SHARE_COUNT = "unconfirmed_share_count"
    UNCONFIRMED_PER_SHARE = "unconfirmed_per_share_amount"


@dataclass(frozen=True)
class Gap:
    """Ce qui prend la place d'un montant impossible à établir.

    Attributes:
        reason: Pourquoi.
        missing: Chiffres en cause.
    """

    reason: Reason
    missing: tuple[Quantity, ...] = ()


@dataclass(frozen=True)
class Amount:
    """Un montant exact et sa preuve : un chiffre publié, ou un calcul sur d'autres montants.

    Attributes:
        quantity: Ce qui est mesuré.
        value: Sa valeur, en unités entières.
        unit: Devise, nombre d'actions (`shares`), ou devise par action (`EUR/shares`).
        start: Premier jour, `None` pour une situation à une date.
        end: Dernier jour, ou date de la situation.
        origin: Pour un chiffre publié, son étiquette dans le rapport.
        filing: Pour un chiffre publié, le rapport d'où il vient.
        formula: Pour un calcul, l'opération, où `{0}` est le premier des `parts`.
        parts: Pour un calcul, les montants utilisés, dans l'ordre de la formule.
        caveats: Réserves de ce montant et de tous ceux dont il dépend.
    """

    quantity: Quantity
    value: Decimal
    unit: str
    start: date | None
    end: date
    origin: Origin | None = None
    filing: Filing | None = None
    formula: str = ""
    parts: tuple[Amount, ...] = ()
    caveats: frozenset[Caveat] = frozenset()

    @property
    def estimated(self) -> bool:
        """Vrai si une réserve rend ce montant approché."""
        return bool(self.caveats & APPROXIMATE)

    def sources(self) -> Iterator[Amount]:
        """Les chiffres publiés dont ce montant dépend, dans l'ordre des calculs."""
        if not self.parts:
            yield self
        for part in self.parts:
            yield from part.sources()


Found = Amount | Gap


class StatementKind(StrEnum):
    """Durée couverte par un relevé."""

    YEAR = "year"
    QUARTER = "quarter"
    HALF_YEAR = "half_year"
    # Les quatre derniers trimestres ou les deux derniers semestres, qui débordent souvent sur
    # deux exercices.
    TRAILING_YEAR = "trailing_year"


@dataclass(frozen=True)
class Statement:
    """Comptes d'une société pour une période : une devise, une norme, le groupe entier.

    Attributes:
        kind: Durée couverte.
        start: Premier jour.
        end: Dernier jour, celui du bilan.
        currency: Devise de tous les montants.
        standard: Norme comptable.
        filing: Rapport le plus récent qui a servi.
        amounts: Chiffres publiés. Un chiffre absent n'est pas ici ; il ne vaut jamais zéro.
        rejected: Chiffres trouvés mais trop douteux, avec la raison.
        opening: Relevé dont le bilan ouvre la période, `None` s'il est inconnu.
        market: Montants qui dépendent d'un cours, vide tant qu'aucun n'en a été rapproché.
    """

    kind: StatementKind
    start: date
    end: date
    currency: str
    standard: str
    filing: Filing
    amounts: Mapping[Figure, Amount]
    rejected: Mapping[Figure, Rejection] = field(default_factory=dict)
    opening: Statement | None = None
    market: Mapping[Measure, Found] = field(default_factory=dict)

    @property
    def days(self) -> int:
        """Nombre de jours couverts, premier et dernier compris."""
        return (self.end - self.start).days + 1


@dataclass(frozen=True)
class StatementHistory:
    """Relevés d'une société, du plus récent au plus ancien, rangés par durée.

    `quarters` contient des semestres quand la société n'est connue que par ceux-là.
    """

    years: tuple[Statement, ...] = ()
    quarters: tuple[Statement, ...] = ()
    trailing_years: tuple[Statement, ...] = ()

    def of_kind(self, kind: StatementKind) -> tuple[Statement, ...]:
        """Relevés de cette durée."""
        match kind:
            case StatementKind.YEAR:
                return self.years
            case StatementKind.QUARTER | StatementKind.HALF_YEAR:
                return self.quarters
            case StatementKind.TRAILING_YEAR:
                return self.trailing_years
