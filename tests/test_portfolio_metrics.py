"""Tests des indicateurs de rentabilité et de croissance : chaque formule, et chaque refus."""

from __future__ import annotations

import math
import re
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.company_accounts import Figure, FiledAccounts, Filing, Rejection
from modules.portfolio.entities.metric import (
    STATUS_OF_REASON,
    Confidence,
    Growth,
    Metric,
    MetricDefinition,
    QuarterlyGrowth,
    Status,
    Unit,
)
from modules.portfolio.entities.statement import (
    APPROXIMATE,
    Amount,
    Caveat,
    Measure,
    Reason,
    StatementKind,
)
from modules.portfolio.entities.wording import (
    BUSINESS_NAMES,
    CALCULATIONS,
    CAVEATS,
    QUANTITY_NAMES,
    REASONS,
)
from modules.portfolio.use_cases.calculate_metrics import calculate_metric
from modules.portfolio.use_cases.derive_amounts import combine, find_amount
from modules.portfolio.use_cases.metric_catalog import CATALOG, definitions_for
from modules.portfolio.use_cases.prepare_statements import prepare_history
from modules.portfolio.use_cases.value_statement import value_statement
from tests._statements import TODAY, filed_quarters, filed_years, measure, quoted, replay

# Une société simple, dont tous les résultats se vérifient de tête.
_YEAR_2025 = {
    "revenue": 1_000.0,
    "cost_of_revenue": 600.0,
    "gross_profit": 400.0,
    "operating_profit": 200.0,
    "depreciation_amortization": 50.0,
    "pretax_income": 160.0,
    "income_tax": 40.0,
    "net_income_group": 120.0,
    "eps_diluted": 1.2,
    "operating_cash_flow": 180.0,
    "capex_tangible": 60.0,
    "assets": 2_200.0,
    "equity_group": 1_100.0,
    "liabilities": 1_100.0,
    "cash": 100.0,
    "short_term_investments": 50.0,
    "noncurrent_debt": 400.0,
    "current_debt": 100.0,
    "current_assets": 500.0,
    "current_liabilities": 250.0,
    "receivables": 100.0,
    "interest_expense": 40.0,
}
_YEAR_2024 = {
    "revenue": 800.0,
    "operating_profit": 100.0,
    "net_income_group": 60.0,
    "eps_diluted": 0.5,
    "operating_cash_flow": 90.0,
    "capex_tangible": 60.0,
    "assets": 1_800.0,
    "equity_group": 900.0,
    "cash": 60.0,
    "short_term_investments": 40.0,
    "noncurrent_debt": 350.0,
    "current_debt": 50.0,
}

# Chiffres propres à un métier. Réunis, ils ne décrivent personne : ils servent à essayer chaque
# formule.
_OTHER_BUSINESSES = {
    "research_development": 70.0,
    "stock_compensation": 30.0,
    "net_interest_income": 300.0,
    "noninterest_income": 110.0,
    "noninterest_expense": 250.0,
    "loans": 900.0,
    "nonaccrual_loans": 7.0,
    "deposits": 1_300.0,
    "premiums_earned": 600.0,
    "claims": 410.0,
}


def _company(**changes: float | None) -> FiledAccounts:
    """La société simple, avec des chiffres de 2025 changés, ou retirés avec `None`."""
    figures = {**_YEAR_2025, **changes}
    return filed_years({k: v for k, v in figures.items() if v is not None}, _YEAR_2024)


def _check(metric: Metric, status: Status, reason: Reason | None = None) -> None:
    assert (metric.status, metric.reason) == (status, reason)


class TestCatalog:
    """Chaque indicateur est défini en entier, une seule fois."""

    def test_identifiers_are_unique_and_stable(self) -> None:
        identifiers = [definition.id for definition in CATALOG]
        assert len(set(identifiers)) == len(identifiers)
        assert all(re.fullmatch(r"[a-z][a-z0-9_]*", name) for name in identifiers)

    @pytest.mark.parametrize("definition", CATALOG, ids=lambda definition: definition.id)
    def test_definition_is_complete(self, definition: object) -> None:
        for field in ("name", "formula", "meaning", "limits"):
            text = getattr(definition, field)
            assert text.strip() == text
            assert text
        assert getattr(definition, "kinds")

    def test_every_code_has_a_sentence(self) -> None:
        assert QUANTITY_NAMES.keys() == {*Figure, *Measure}
        assert REASONS.keys() == set(Reason) == STATUS_OF_REASON.keys()
        assert CAVEATS.keys() == set(Caveat)
        assert BUSINESS_NAMES.keys() == set(BusinessType)
        assert CALCULATIONS.keys() >= set(Measure)
        assert set(Caveat) >= APPROXIMATE

    def test_a_quarter_is_never_compared_with_a_whole_balance_sheet(self) -> None:
        names = {definition.id for definition in definitions_for(StatementKind.QUARTER)}
        assert not names & {"return_on_equity", "return_on_assets", "asset_turnover"}
        assert "operating_margin" in names


class TestBusiness:
    """Un indicateur sans objet pour un métier le dit, au lieu de donner un nombre."""

    def test_no_ebitda_for_a_bank(self) -> None:
        statements = prepare_history(_company(), None, TODAY).years
        found = {
            definition.id: calculate_metric(
                definition, statements[0], statements, BusinessType.BANK
            )
            for definition in CATALOG
        }
        _check(found["ebitda_margin"], Status.NOT_APPLICABLE, Reason.OTHER_BUSINESS)
        assert found["ebitda_margin"].value is None
        assert found["return_on_equity"].value == Decimal("0.12")

    def test_an_unknown_business_leaves_every_general_metric(self) -> None:
        assert all(BusinessType.UNKNOWN in definition.businesses for definition in CATALOG)


class TestProfitability:
    """Marges et rentabilités, sur des nombres vérifiables de tête."""

    @pytest.mark.parametrize(
        ("metric", "expected"),
        [
            ("gross_margin", "0.4"),
            ("operating_margin", "0.2"),
            ("ebitda", "250"),
            ("ebitda_margin", "0.25"),
            ("net_margin", "0.12"),
            ("return_on_assets", "0.06"),  # 120 / moyenne de 1 800 et 2 200.
            ("return_on_equity", "0.12"),  # 120 / moyenne de 900 et 1 100.
            # 200 × (1 − 40/160) / moyenne de 900+400−100 et 1 100+500−150.
            ("return_on_invested_capital", str(Decimal(150) / Decimal(1_325))),
            ("asset_turnover", "0.5"),
            ("equity_multiplier", "2"),
            ("tax_burden", "0.75"),
            ("interest_burden", "0.8"),
        ],
    )
    def test_value(self, metric: str, expected: str) -> None:
        found = measure(metric, _company())
        assert found.value == Decimal(expected)
        _check(found, Status.CALCULATED)
        assert found.currency == ("USD" if found.definition.unit is Unit.MONEY else "")
        assert (found.start, found.end) == (date(2025, 1, 1), date(2025, 12, 31))

    @pytest.mark.parametrize(
        ("metric", "missing"),
        [
            ("gross_margin", "revenue"),
            ("operating_margin", "operating_profit"),
            ("ebitda", "depreciation_amortization"),
            ("net_margin", "net_income_group"),
            ("return_on_assets", "assets"),
            ("return_on_equity", "equity_group"),
            ("return_on_invested_capital", "income_tax"),
            ("return_on_invested_capital", "cash"),
            ("tax_burden", "pretax_income"),
        ],
    )
    def test_missing_figure_is_named_and_never_zero(self, metric: str, missing: str) -> None:
        found = measure(metric, _company(**{missing: None}))
        _check(found, Status.UNAVAILABLE, Reason.MISSING_FIGURE)
        assert found.value is None
        assert missing in found.missing

    @pytest.mark.parametrize("figure", ["revenue", "operating_profit"])
    def test_refused_figure_is_not_a_missing_one(self, figure: str) -> None:
        figures = {name: value for name, value in _YEAR_2025.items() if name != figure}
        found = measure("operating_margin", filed_years(figures, rejected=[figure]))
        _check(found, Status.UNAVAILABLE, Reason.REJECTED_FIGURE)

    @pytest.mark.parametrize("value", [math.inf, -math.inf, math.nan])
    def test_a_number_that_is_not_one_is_a_missing_figure(self, value: float) -> None:
        _check(
            measure("net_margin", _company(revenue=value)),
            Status.UNAVAILABLE,
            Reason.MISSING_FIGURE,
        )

    @pytest.mark.parametrize("scale", [1e-6, 1e12])
    def test_size_changes_nothing(self, scale: float) -> None:
        filed = _company(revenue=1_000.0 * scale, net_income_group=125.0 * scale)
        assert measure("net_margin", filed).value == Decimal("0.125")

    def test_a_loss_gives_a_negative_margin(self) -> None:
        found = measure("net_margin", _company(net_income_group=-50.0))
        assert found.value == Decimal("-0.05")
        _check(found, Status.CALCULATED)

    @pytest.mark.parametrize(
        ("metric", "changes", "reason"),
        [
            ("net_margin", {"revenue": 0.0}, Reason.ZERO_DENOMINATOR),
            ("operating_margin", {"revenue": -5.0}, Reason.NEGATIVE_DENOMINATOR),
            ("return_on_equity", {"equity_group": -10.0}, Reason.NEGATIVE_DENOMINATOR),
            ("return_on_equity", {"equity_group": 0.0}, Reason.ZERO_DENOMINATOR),
            ("equity_multiplier", {"equity_group": -10.0}, Reason.NEGATIVE_DENOMINATOR),
            ("tax_burden", {"pretax_income": -3.0}, Reason.NEGATIVE_DENOMINATOR),
            ("interest_burden", {"operating_profit": 0.0}, Reason.ZERO_DENOMINATOR),
            # Plus de trésorerie que de dette et de capitaux : il n'y a pas de capital investi.
            ("return_on_invested_capital", {"cash": 9_000.0}, Reason.NEGATIVE_DENOMINATOR),
        ],
    )
    def test_denominator_that_would_mislead(
        self, metric: str, changes: dict[str, float | None], reason: Reason
    ) -> None:
        found = measure(metric, _company(**changes))
        _check(found, Status.INVALID, reason)
        assert found.value is None
        assert len(found.inputs) == 2

    def test_average_across_negative_equity_is_refused(self) -> None:
        # AbbVie, 2025 : la moyenne de +3,3 et −3,2 milliards donnait un ROE de 15 000 %.
        found = measure("return_on_equity", _company(equity_group=-899.0))
        _check(found, Status.INVALID, Reason.NEGATIVE_DENOMINATOR)

    def test_without_an_opening_balance_the_closing_one_is_an_estimate(self) -> None:
        found = measure("return_on_equity", filed_years(_YEAR_2025))
        assert found.value == Decimal(120) / Decimal(1_100)
        _check(found, Status.ESTIMATED)
        assert found.caveats == {Caveat.CLOSING_ONLY}
        assert found.confidence is Confidence.LOW

    def test_a_short_year_is_not_compared_with_a_balance_sheet(self) -> None:
        accounts = _company()
        (latest, before) = accounts.accounts.periods
        short = replace(latest, start=date(2025, 7, 1))
        filed = replace(accounts, accounts=replace(accounts.accounts, periods=(short, before)))
        _check(measure("return_on_equity", filed), Status.INVALID, Reason.IRREGULAR_YEAR)
        # Une marge compare deux montants de la même période : sa durée ne change rien.
        assert measure("operating_margin", filed).value == Decimal("0.2")

    def test_gross_margin_from_the_cost_of_sales_is_an_estimate(self) -> None:
        found = measure("gross_margin", _company(gross_profit=None))
        assert found.value == Decimal("0.4")
        _check(found, Status.ESTIMATED)
        assert found.caveats == {Caveat.GROSS_FROM_COST}

    def test_cost_of_goods_alone_does_not_give_a_gross_margin(self) -> None:
        # U-Haul n'y range que ses cartons : la marge « calculée » serait de 96 %.
        figures = {name: value for name, value in _YEAR_2025.items() if name != "gross_profit"}
        filed = filed_years(figures, tags={"cost_of_revenue": "CostOfGoodsAndServicesSold"})
        _check(measure("gross_margin", filed), Status.UNAVAILABLE, Reason.MISSING_FIGURE)

    def test_common_shares_are_served_after_the_preferred_ones(self) -> None:
        filed = _company(net_income_common=100.0, preferred_equity=100.0)
        found = measure("return_on_equity", filed)
        # Le capital préférentiel de 2024 est inconnu : il n'est pas supposé nul en silence.
        assert found.value == Decimal(100) / ((Decimal(1_000) + Decimal(900)) / 2)
        _check(found, Status.ESTIMATED)
        assert found.caveats == {Caveat.OTHER_TAG}

    @pytest.mark.parametrize(
        ("group", "preferred", "hidden"),
        [
            (120.0, None, True),
            # Des actions préférentielles montrées à leur valeur nominale, presque nulle.
            (120.0, 0.001, True),
            (120.0, 400.0, False),
            # Quelques actions de salariés, servies à part : rien à signaler.
            (100.5, None, False),
        ],
    )
    def test_preferred_shares_missing_from_the_balance_sheet(
        self, group: float, preferred: float | None, hidden: bool
    ) -> None:
        filed = _company(
            net_income_group=group, net_income_common=100.0, preferred_equity=preferred
        )
        found = measure("equity_multiplier", filed)
        assert found.value is not None
        assert (Caveat.PREFERRED_NOT_SHOWN in found.caveats) is hidden
        assert not hidden or found.status is Status.ESTIMATED

    def test_unknown_preferred_dividends_make_an_estimate(self) -> None:
        found = measure("net_margin", _company(preferred_equity=100.0))
        _check(found, Status.ESTIMATED)
        assert Caveat.PREFERRED_DIVIDENDS_UNKNOWN in found.caveats

    def test_total_income_stands_for_the_group_only_if_no_minority_is_shown(self) -> None:
        alone = {**_YEAR_2025, "net_income": 120.0}
        del alone["net_income_group"]
        found = measure("net_margin", filed_years(alone))
        assert found.value == Decimal("0.12")
        assert found.caveats == {Caveat.NO_MINORITY_SHOWN}
        refused = measure("net_margin", filed_years(alone, rejected=["net_income_group"]))
        _check(refused, Status.UNAVAILABLE, Reason.REJECTED_FIGURE)

    def test_return_on_assets_counts_the_minorities(self) -> None:
        found = measure("return_on_assets", _company(net_income=140.0))
        assert found.value == Decimal("0.07")
        unknown = measure("return_on_assets", _company(equity=1_300.0))
        _check(unknown, Status.ESTIMATED)
        assert Caveat.MINORITY_LEFT_OUT in unknown.caveats

    @pytest.mark.parametrize("tax", [-10.0, 170.0])
    def test_unusable_tax_rate_gives_no_return_on_capital(self, tax: float) -> None:
        found = measure("return_on_invested_capital", _company(income_tax=tax))
        _check(found, Status.UNAVAILABLE, Reason.TAX_RATE_UNUSABLE)

    def test_an_operating_loss_pays_no_tax(self) -> None:
        found = measure(
            "return_on_invested_capital", _company(operating_profit=-132.5, pretax_income=-150.0)
        )
        assert found.value == Decimal("-0.1")

    def test_sold_activity_and_huge_gain_are_reported(self) -> None:
        found = measure("net_margin", _company(discontinued_income=30.0))
        assert found.caveats == {Caveat.DISCONTINUED_INCLUDED}
        _check(found, Status.CALCULATED)
        assert found.confidence is Confidence.MEDIUM
        gain = measure("operating_margin", _company(operating_profit=1_200.0))
        assert gain.caveats == {Caveat.PROFIT_ABOVE_SALES}
        gain = measure("ebitda_margin", _company(depreciation_amortization=900.0))
        assert gain.caveats == {Caveat.PROFIT_ABOVE_SALES}

    def test_partial_depreciation_makes_an_estimate(self) -> None:
        tags = {"depreciation_amortization": "DepreciationAndAmortization"}
        found = measure("ebitda", filed_years(_YEAR_2025, tags=tags))
        _check(found, Status.ESTIMATED)
        assert found.caveats == {Caveat.PARTIAL_DEPRECIATION}

    def test_rents_that_may_be_outside_the_sales_are_reported(self) -> None:
        tags = {"revenue": "RevenueFromContractWithCustomerExcludingAssessedTax"}
        rented = {**_YEAR_2025, "lease_income": 100.0}
        _check(measure("operating_margin", filed_years(rented, tags=tags)), Status.ESTIMATED)
        # Des ventes totales comprennent les loyers ; quelques loyers ne changent rien.
        _check(measure("operating_margin", filed_years(rented)), Status.CALCULATED)
        few = {**_YEAR_2025, "lease_income": 10.0}
        _check(measure("operating_margin", filed_years(few, tags=tags)), Status.CALCULATED)


class TestDuPont:
    """La décomposition redonne exactement le ROE d'Iris."""

    @pytest.mark.parametrize(
        "factors",
        [
            ("net_margin", "asset_turnover", "equity_multiplier"),
            (
                "tax_burden",
                "interest_burden",
                "operating_margin",
                "asset_turnover",
                "equity_multiplier",
            ),
        ],
        ids=["trois facteurs", "cinq facteurs"],
    )
    @pytest.mark.parametrize("years", [_company(), filed_years(_YEAR_2025)])
    def test_product_is_the_return_on_equity(
        self, factors: tuple[str, ...], years: FiledAccounts
    ) -> None:
        product = Decimal(1)
        for factor in factors:
            value = measure(factor, years).value
            assert value is not None
            product *= value
        whole = measure("return_on_equity", years).value
        assert whole is not None
        assert abs(product - whole) < Decimal("1e-20")


def _sales(*values: float, **others: float) -> FiledAccounts:
    return filed_years(*({"revenue": value, "net_income_group": 1.0, **others} for value in values))


class TestGrowth:
    """Une variation n'est donnée que si elle se lit dans le bon sens."""

    @pytest.mark.parametrize(
        ("metric", "expected"),
        [
            ("revenue_growth", "0.25"),
            ("operating_profit_growth", "1"),
            ("net_income_growth", "1"),
            ("eps_growth", "1.4"),
            ("operating_cash_flow_growth", "1"),
            ("free_cash_flow_growth", "3"),  # De 30 à 120.
        ],
    )
    def test_over_one_year(self, metric: str, expected: str) -> None:
        found = measure(metric, _company())
        assert found.value == Decimal(expected)
        _check(found, Status.CALCULATED)

    @pytest.mark.parametrize(
        ("now", "before", "reason"),
        [
            (50.0, -10.0, Reason.LOSS_TO_PROFIT),
            (-50.0, 10.0, Reason.PROFIT_TO_LOSS),
            (-5.0, -10.0, Reason.STILL_LOSS),
            (-10.0, -5.0, Reason.STILL_LOSS),
            (0.0, -5.0, Reason.STILL_LOSS),
            (50.0, 0.0, Reason.ZERO_BASE),
            (0.0, 0.0, Reason.ZERO_BASE),
        ],
    )
    def test_no_percentage_through_a_loss(self, now: float, before: float, reason: Reason) -> None:
        years = filed_years({"net_income_group": now}, {"net_income_group": before})
        found = measure("net_income_growth", years)
        _check(found, Status.INVALID, reason)
        assert found.value is None
        # Les deux montants restent visibles : c'est là que se lit l'histoire.
        assert [amount.value for amount in found.inputs] == [Decimal(now), Decimal(before)]

    def test_down_to_zero_is_minus_one_hundred_percent(self) -> None:
        years = filed_years({"net_income_group": 0.0}, {"net_income_group": 5.0})
        assert measure("net_income_growth", years).value == -1

    def test_huge_growth_from_almost_nothing_is_reported(self) -> None:
        found = measure("revenue_growth", _sales(1_200, 100))
        assert found.value == 11
        assert found.caveats == {Caveat.TINY_BASE}
        assert not measure("revenue_growth", _sales(1_100, 100)).caveats

    def test_average_growth_over_several_years(self) -> None:
        years = _sales(1_610.51, 1_464.1, 1_331, 1_210, 1_100, 1_000)
        for metric in ("revenue_growth_3y", "revenue_growth_5y"):
            value = measure(metric, years).value
            assert value is not None
            assert abs(value - Decimal("0.1")) < Decimal("1e-20")

    @pytest.mark.parametrize(
        ("metric", "years"),
        [("revenue_growth", 1), ("revenue_growth_3y", 3), ("revenue_growth_5y", 5)],
    )
    def test_history_that_is_too_short(self, metric: str, years: int) -> None:
        found = measure(metric, _sales(*[100.0] * years))
        _check(found, Status.INSUFFICIENT_HISTORY, Reason.NO_EARLIER_PERIOD)
        assert measure(metric, _sales(*[100.0] * (years + 1))).value == 0

    def test_missing_figure_comes_before_missing_history(self) -> None:
        found = measure("revenue_growth_5y", filed_years({"net_income_group": 1.0}))
        _check(found, Status.UNAVAILABLE, Reason.MISSING_FIGURE)

    def test_missing_starting_value(self) -> None:
        years = filed_years({"revenue": 5.0}, {"net_income_group": 1.0})
        _check(measure("revenue_growth", years), Status.UNAVAILABLE, Reason.MISSING_FIGURE)

    def test_a_year_missing_in_between_does_not_shift_the_comparison(self) -> None:
        years = _sales(130, 120, 110, 100)
        latest, _, *older = years.accounts.periods
        filed = replace(years, accounts=replace(years.accounts, periods=(latest, *older)))
        _check(
            measure("revenue_growth", filed),
            Status.INSUFFICIENT_HISTORY,
            Reason.NO_EARLIER_PERIOD,
        )
        assert measure("revenue_growth_3y", filed).value is not None

    def test_years_of_different_lengths_are_not_compared(self) -> None:
        years = _sales(130, 60)
        latest, before = years.accounts.periods
        periods = (latest, replace(before, start=date(2024, 7, 1)))
        filed = replace(years, accounts=replace(years.accounts, periods=periods))
        _check(measure("revenue_growth", filed), Status.INVALID, Reason.DIFFERENT_LENGTHS)

    def test_one_more_week_is_reported(self) -> None:
        years = _sales(130, 100)
        latest, before = years.accounts.periods
        periods = (replace(latest, start=date(2024, 12, 25)), before)
        filed = replace(years, accounts=replace(years.accounts, periods=periods))
        found = measure("revenue_growth", filed)
        assert found.value == Decimal("0.3")
        assert found.caveats == {Caveat.EXTRA_WEEK}

    def test_other_tag_makes_an_estimate(self) -> None:
        years = _sales(130, 100)
        latest, before = years.accounts.periods
        other = replace(before.origins[Figure.REVENUE], tag="RevenuesNetOfInterestExpense")
        periods = (latest, replace(before, origins={**before.origins, Figure.REVENUE: other}))
        filed = replace(years, accounts=replace(years.accounts, periods=periods))
        found = measure("revenue_growth", filed)
        _check(found, Status.ESTIMATED)
        assert found.caveats == {Caveat.OTHER_TAG}

    def test_amounts_made_of_different_figures_are_not_compared(self) -> None:
        # Des achats de logiciels publiés une année sur deux : la baisse serait fausse.
        found = measure("free_cash_flow_growth", _company(capex_intangible=20.0))
        _check(found, Status.INVALID, Reason.DIFFERENT_CONTENTS)

    def test_acceleration_is_a_difference_of_growths(self) -> None:
        found = measure("revenue_growth_acceleration", _sales(150, 120, 100))
        assert found.value == Decimal("0.05")
        assert len(found.inputs) == 4
        short = measure("revenue_growth_acceleration", _sales(150, 120))
        _check(short, Status.INSUFFICIENT_HISTORY, Reason.NO_EARLIER_PERIOD)


class TestQuarters:
    """Trimestres, et douze derniers mois."""

    _QUARTERS = tuple({"revenue": value, "net_income_group": 1.0} for value in range(200, 70, -10))

    def test_quarter_is_compared_with_the_same_one_a_year_before(self) -> None:
        found = measure("revenue_growth", quarters=filed_quarters(*self._QUARTERS))
        assert found.value == Decimal(200) / Decimal(160) - 1
        before = measure("revenue_growth_quarterly", quarters=filed_quarters(*self._QUARTERS))
        assert before.value == Decimal(200) / Decimal(190) - 1

    def test_acceleration_looks_at_the_previous_quarter(self) -> None:
        found = measure("revenue_growth_acceleration", quarters=filed_quarters(*self._QUARTERS))
        assert found.value == Decimal(200) / 160 - Decimal(190) / 150

    def test_quarters_of_twelve_and_sixteen_weeks_are_not_compared(self) -> None:
        # Costco : le dernier trimestre de l'exercice dure quatre semaines de plus.
        quarters = filed_quarters(*self._QUARTERS, days=(112, 84, 84, 84, 112, 84, 84, 84))
        found = measure("revenue_growth_quarterly", quarters=quarters)
        _check(found, Status.INVALID, Reason.DIFFERENT_LENGTHS)
        assert measure("revenue_growth", quarters=quarters).value is not None

    def test_last_twelve_months_are_the_sum_of_four_quarters(self) -> None:
        rows = [
            {"revenue": 100.0 + rank, "net_income_group": 10.0, "assets": 1_000.0 - 100 * rank}
            for rank in range(6)
        ]
        kind = StatementKind.TRAILING_YEAR
        margin = measure("net_margin", quarters=filed_quarters(*rows), kind=kind)
        assert margin.value == Decimal(40) / Decimal(406)
        # L'actif d'ouverture est celui d'il y a quatre trimestres, et rien d'autre.
        turnover = measure("asset_turnover", quarters=filed_quarters(*rows), kind=kind)
        assert turnover.value == Decimal(406) / ((Decimal(1_000) + Decimal(600)) / 2)

    def test_a_missing_quarter_is_never_filled(self) -> None:
        rows = [{"net_income_group": 1.0, "revenue": 5.0} for _ in range(4)]
        del rows[2]["revenue"]
        found = measure(
            "net_margin", quarters=filed_quarters(*rows), kind=StatementKind.TRAILING_YEAR
        )
        _check(found, Status.UNAVAILABLE, Reason.MISSING_FIGURE)
        history = prepare_history(None, filed_quarters(*rows[:3]), TODAY)
        assert history.trailing_years == ()

    def test_average_number_of_shares_is_not_added_up(self) -> None:
        rows = [{"net_income_group": 1.0, "diluted_shares": 5.0 + n} for n in range(4)]
        history = prepare_history(None, filed_quarters(*rows), TODAY)
        (year,) = history.trailing_years
        assert year.amounts.keys() == {Figure.NET_INCOME_GROUP, Figure.DILUTED_SHARES}
        # Celle du dernier trimestre, avec les dates de ce trimestre.
        assert (
            year.amounts[Figure.DILUTED_SHARES]
            == (history.quarters[0].amounts[Figure.DILUTED_SHARES])
        )

    @pytest.mark.parametrize(
        ("published", "tag", "kept"),
        [
            (100.0, None, True),
            (100.9, None, True),
            (130.0, None, False),
            (-100.0, None, False),
            # Une autre étiquette peut désigner autre chose : rien ne prouve une erreur.
            (130.0, "RevenuesNetOfInterestExpense", True),
        ],
    )
    def test_four_quarters_must_add_up_to_the_published_year(
        self, published: float, tag: str | None, kept: bool
    ) -> None:
        years = filed_years(
            {"revenue": published, "net_income_group": 8.0}, tags={"revenue": tag} if tag else None
        )
        quarters = filed_quarters(*[{"revenue": 25.0, "net_income_group": 2.0}] * 7)
        history = prepare_history(years, quarters, TODAY)
        closing = history.quarters[3]
        assert closing.end == years.accounts.periods[0].end
        # Le trimestre qui ferme l'exercice, et tous les douze mois qui le contiennent.
        for statement in (closing, *history.trailing_years):
            assert (Figure.REVENUE in statement.amounts) is kept
            assert (statement.rejected == {Figure.REVENUE: Rejection.YEAR_MISMATCH}) is not kept
            assert Figure.NET_INCOME_GROUP in statement.amounts
        assert all(Figure.REVENUE in quarter.amounts for quarter in history.quarters[:3])

    @pytest.mark.parametrize(
        ("quarter", "published", "kept"), [(0.25, 1.3, False), (250e6, 1_000_000_003.0, True)]
    )
    def test_the_accepted_gap_follows_the_size_of_the_amount(
        self, quarter: float, published: float, kept: bool
    ) -> None:
        # Trois unités sont un arrondi sur un milliard ; trois dixièmes, une erreur sur un.
        quarters = filed_quarters(*[{"revenue": quarter}] * 7)
        history = prepare_history(filed_years({"revenue": published}), quarters, TODAY)
        assert (Figure.REVENUE in history.quarters[3].amounts) is kept


class TestTime:
    """Un calcul rejoué dans le passé ne connaît pas l'avenir."""

    def test_a_report_published_later_does_not_exist_yet(self) -> None:
        years, quarters = _company(), filed_quarters({"revenue": 1.0})
        the_day_before = date(2026, 2, 19)
        assert prepare_history(years, quarters, the_day_before).years == ()
        on_the_day = prepare_history(years, quarters, date(2026, 2, 20))
        assert len(on_the_day.years) == 2
        assert on_the_day.quarters == ()

    def test_older_reports_stay_usable(self) -> None:
        years = _company()
        latest, before = years.accounts.periods
        older = replace(before, filing=Filing(date(2025, 2, 20), "https://example.com/2024"))
        filed = replace(years, accounts=replace(years.accounts, periods=(latest, older)))
        history = prepare_history(filed, None, date(2025, 6, 1))
        assert [statement.end for statement in history.years] == [date(2024, 12, 31)]
        assert history.years[0].filing.source == "https://example.com/2024"


class TestProof:
    """Chaque résultat se refait à partir de sa preuve."""

    @pytest.mark.parametrize(
        "definition", definitions_for(StatementKind.YEAR), ids=lambda definition: definition.id
    )
    def test_the_written_formula_gives_the_result(self, definition: MetricDefinition) -> None:
        years = filed_years(
            {
                **_YEAR_2025,
                "capex_intangible": 5.0,
                "shares_outstanding": 100.0,
                "dividend_per_share": 0.4,
                "goodwill": 300.0,
                "inventory": 90.0,
                **_OTHER_BUSINESSES,
            },
            {
                **_YEAR_2024,
                "capex_intangible": 4.0,
                "depreciation_amortization": 40.0,
                "receivables": 80.0,
                "goodwill": 200.0,
                "inventory": 60.0,
            },
            *({"revenue": 700.0 - 50 * n, "net_income_group": 50.0 - n} for n in range(4)),
        )
        history = prepare_history(years, None, TODAY)
        first = value_statement(history.years[0], quoted(), TODAY)
        metric = calculate_metric(definition, first, history.years)
        assert metric.value is not None, metric.reason
        assert abs(replay(metric.formula, metric.inputs) - metric.value) < Decimal("1e-20")

    def test_every_published_figure_cites_its_report(self) -> None:
        metric = measure("return_on_invested_capital", _company())
        sources = [source for amount in metric.inputs for source in amount.sources()]
        assert {source.quantity for source in sources} >= {
            Figure.OPERATING_PROFIT,
            Figure.INCOME_TAX,
            Figure.EQUITY_GROUP,
            Figure.CASH,
        }
        for source in sources:
            assert source.origin is not None
            assert source.origin.tag
            assert source.filing is not None
            assert source.filing.source.startswith("https://")

    def test_two_currencies_are_never_added(self) -> None:
        def amount(unit: str) -> Amount:
            return Amount(Figure.CASH, Decimal(5), unit, None, date(2025, 12, 31))

        mixed = combine(Measure.NET_DEBT, [amount("USD")], [amount("EUR")])
        assert getattr(mixed, "reason") is Reason.MIXED_UNITS
        (statement, *_) = prepare_history(_company(), None, TODAY).years
        euros = replace(statement, amounts={**statement.amounts, Figure.REVENUE: amount("EUR")})
        margin = next(definition for definition in CATALOG if definition.id == "net_margin")
        _check(calculate_metric(margin, euros), Status.UNAVAILABLE, Reason.MIXED_UNITS)

    def test_rules_of_growth_only_use_known_quantities(self) -> None:
        (statement, *_) = prepare_history(_company(), None, TODAY).years
        for definition in CATALOG:
            if isinstance(definition.rule, Growth | QuarterlyGrowth):
                assert find_amount(statement, definition.rule.quantity)
