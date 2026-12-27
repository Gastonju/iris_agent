"""Tests de la liquidité, des dettes et de la trésorerie : formules, étiquettes et refus."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal

import pytest

from modules.portfolio.entities.accounting_standard import FINANCE_COSTS, IFRS, US_GAAP
from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.metric import Confidence, Metric, Status
from modules.portfolio.entities.statement import (
    Amount,
    Caveat,
    Found,
    Gap,
    Measure,
    Quantity,
    Reason,
    StatementKind,
)
from modules.portfolio.use_cases.derive_amounts import find_amount
from modules.portfolio.use_cases.metric_catalog import definitions_for
from modules.portfolio.use_cases.prepare_statements import prepare_history
from tests._statements import TODAY, filed_quarters, filed_years, measure

_BALANCE = {
    "revenue": 1_000.0,
    "operating_profit": 200.0,
    "depreciation_amortization": 50.0,
    "interest_expense": 25.0,
    "net_income": 100.0,
    "operating_cash_flow": 150.0,
    "capex": 60.0,
    "assets": 2_000.0,
    "equity_group": 800.0,
    "cash": 90.0,
    "short_term_investments": 10.0,
    "receivables": 100.0,
    "current_assets": 500.0,
    "current_liabilities": 400.0,
    "debt": 600.0,
}


def _measured(metric: str, without: tuple[str, ...] = (), **changes: float) -> Metric:
    figures = {**_BALANCE, **changes}
    kept = {name: value for name, value in figures.items() if name not in without}
    return measure(metric, filed_years(kept, {"assets": 1_000.0}))


def _amount(
    wanted: Quantity, figures: Mapping[str, float], standard: str = "us-gaap", **tags: str
) -> Found:
    filed = filed_years(figures, standard=standard, tags=tags)
    return find_amount(prepare_history(filed, None, TODAY).years[0], wanted)


def _value(found: Found) -> tuple[Decimal, frozenset[Caveat]]:
    assert isinstance(found, Amount), found
    return found.value, found.caveats


class TestFormulas:
    """Chaque formule, sur des nombres vérifiables de tête."""

    @pytest.mark.parametrize(
        ("metric", "expected"),
        [
            ("current_ratio", "1.25"),
            ("quick_ratio", "0.5"),
            ("cash_ratio", "0.25"),
            ("working_capital", "100"),
            ("debt_to_equity", "0.75"),
            ("debt_to_assets", "0.3"),
            ("debt_to_capital", str(Decimal(600) / Decimal(1_400))),
            ("net_debt", "500"),
            ("net_debt_to_ebitda", "2"),
            ("interest_coverage", "8"),
            ("free_cash_flow", "90"),
            ("free_cash_flow_margin", "0.09"),
            ("cash_conversion", "1.5"),
            ("free_cash_flow_conversion", "0.9"),
            ("capex_intensity", "0.06"),
            ("accruals_ratio", str(Decimal(-50) / Decimal(1_500))),
        ],
    )
    def test_value(self, metric: str, expected: str) -> None:
        found = _measured(metric)
        assert (found.value, found.status) == (Decimal(expected), Status.CALCULATED)

    @pytest.mark.parametrize(
        ("metric", "missing"),
        [
            ("current_ratio", "current_liabilities"),
            ("quick_ratio", "receivables"),
            ("cash_ratio", "cash"),
            ("working_capital", "current_assets"),
            ("debt_to_equity", "debt"),
            ("debt_to_equity", "equity_group"),
            ("net_debt", "cash"),
            ("net_debt_to_ebitda", "depreciation_amortization"),
            ("interest_coverage", "interest_expense"),
            ("free_cash_flow", "operating_cash_flow"),
            ("free_cash_flow", "capex"),
            ("cash_conversion", "net_income"),
            ("accruals_ratio", "assets"),
        ],
    )
    def test_missing_figure_is_never_zero(self, metric: str, missing: str) -> None:
        found = _measured(metric, without=(missing,))
        assert found.value is None
        assert (found.status, found.reason) == (Status.UNAVAILABLE, Reason.MISSING_FIGURE)
        assert found.missing

    @pytest.mark.parametrize(
        ("metric", "changes", "reason"),
        [
            ("debt_to_equity", {"equity_group": -10.0}, Reason.NEGATIVE_DENOMINATOR),
            ("net_debt_to_ebitda", {"operating_profit": -60.0}, Reason.NEGATIVE_DENOMINATOR),
            ("net_debt_to_ebitda", {"operating_profit": -50.0}, Reason.ZERO_DENOMINATOR),
            ("interest_coverage", {"interest_expense": 0.0}, Reason.ZERO_DENOMINATOR),
            ("cash_conversion", {"net_income": -5.0}, Reason.NEGATIVE_DENOMINATOR),
            ("free_cash_flow_conversion", {"net_income": 0.0}, Reason.ZERO_DENOMINATOR),
            ("current_ratio", {"current_liabilities": 0.0}, Reason.ZERO_DENOMINATOR),
            ("debt_to_capital", {"equity_group": -700.0}, Reason.NEGATIVE_DENOMINATOR),
        ],
    )
    def test_result_that_would_mislead(
        self, metric: str, changes: dict[str, float], reason: Reason
    ) -> None:
        found = _measured(metric, **changes)
        assert (found.value, found.status, found.reason) == (None, Status.INVALID, reason)

    @pytest.mark.parametrize(
        ("metric", "changes", "expected"),
        [
            ("net_debt", {"cash": 890.0}, "-300"),
            ("net_debt_to_ebitda", {"cash": 1_090.0}, "-2"),
            ("interest_coverage", {"operating_profit": -50.0}, "-2"),
            ("working_capital", {"current_assets": 300.0}, "-100"),
            ("free_cash_flow", {"operating_cash_flow": -40.0}, "-100"),
            ("cash_conversion", {"operating_cash_flow": -20.0}, "-0.2"),
            ("debt_to_equity", {"debt": 0.0}, "0"),
        ],
    )
    def test_negative_and_zero_results_that_do_mean_something(
        self, metric: str, changes: dict[str, float], expected: str
    ) -> None:
        assert _measured(metric, **changes).value == Decimal(expected)

    def test_annual_profit_is_not_compared_with_the_debt_over_one_quarter(self) -> None:
        names = {definition.id for definition in definitions_for(StatementKind.QUARTER)}
        assert not names & {"net_debt_to_ebitda", "accruals_ratio"}
        assert {"current_ratio", "interest_coverage", "free_cash_flow"} <= names

    def test_quarterly_balance_sheet(self) -> None:
        quarter = filed_quarters({"current_assets": 30.0, "current_liabilities": 20.0})
        assert measure("current_ratio", None, quarter).value == Decimal("1.5")


class TestDebt:
    """La dette d'une société se cache sous une demi-douzaine d'étiquettes."""

    @pytest.mark.parametrize(
        ("figures", "expected", "caveats"),
        [
            ({"debt": 500, "noncurrent_debt": 400, "current_debt": 100}, 500, set()),
            ({"noncurrent_debt": 400, "current_debt": 100, "short_term_debt": 30}, 500, set()),
            (
                {
                    "noncurrent_debt": 400,
                    "current_portion_of_debt": 60,
                    "short_term_debt": 40,
                    "long_term_debt": 460,
                },
                500,
                set(),
            ),
            (
                {"noncurrent_debt": 400, "current_portion_of_debt": 60},
                460,
                {Caveat.SHORT_TERM_DEBT_NOT_SHOWN},
            ),
            ({"long_term_debt": 460, "short_term_debt": 40}, 500, set()),
            ({"long_term_debt": 460}, 460, {Caveat.SHORT_TERM_DEBT_NOT_SHOWN}),
            (
                {"long_term_debt": 460, "other_current_debt": 9},
                460,
                {Caveat.SHORT_TERM_DEBT_LEFT_OUT},
            ),
            (
                {"long_term_debt": 460, "other_current_debt": 0},
                460,
                {Caveat.SHORT_TERM_DEBT_NOT_SHOWN},
            ),
            ({"long_term_debt": 460, "short_term_debt": 4, "other_current_debt": 9}, 464, set()),
            (
                {"long_term_debt": 460, "current_debt": 60, "short_term_debt": 10},
                470,
                {Caveat.CURRENT_PORTION_UNCLEAR},
            ),
            (
                {"long_term_debt": 460, "current_portion_of_debt": 60, "short_term_debt": 10},
                470,
                {Caveat.CURRENT_PORTION_UNCLEAR},
            ),
            (
                {"long_term_debt": 460, "current_portion_of_debt": 1, "short_term_debt": 0},
                460,
                set(),
            ),
            (
                {"noncurrent_debt": 400, "short_term_debt": 40},
                440,
                {Caveat.LONG_TERM_DEBT_ONLY},
            ),
            (
                {"noncurrent_debt": 400},
                400,
                {Caveat.LONG_TERM_DEBT_ONLY, Caveat.SHORT_TERM_DEBT_NOT_SHOWN},
            ),
        ],
    )
    def test_from_the_most_complete_tags(
        self, figures: dict[str, float], expected: int, caveats: set[Caveat]
    ) -> None:
        assert _value(_amount(Measure.TOTAL_DEBT, figures)) == (expected, caveats)

    def test_all_liabilities_are_not_the_debt(self) -> None:
        found = _amount(Measure.TOTAL_DEBT, {"liabilities": 900, "short_term_debt": 10})
        assert found == Gap(Reason.MISSING_FIGURE, (Figure.DEBT,))

    def test_a_part_above_the_total_is_refused(self) -> None:
        found = _amount(Measure.TOTAL_DEBT, {"debt": 100, "noncurrent_debt": 400})
        assert found == Gap(Reason.PARTS_ABOVE_TOTAL, (Figure.DEBT,))

    def test_rounding_between_a_part_and_the_total_is_accepted(self) -> None:
        found = _amount(Measure.TOTAL_DEBT, {"debt": 1_000, "noncurrent_debt": 1_004})
        assert _value(found) == (1_000, set())

    def test_interest_far_too_high_for_the_debt(self) -> None:
        found = _amount(Measure.TOTAL_DEBT, {"debt": 100, "interest_expense": 30})
        assert _value(found) == (100, {Caveat.DEBT_LOOKS_INCOMPLETE})
        assert _measured("debt_to_equity", interest_expense=130.0).status is Status.ESTIMATED

    def test_quarterly_interest_is_compared_over_a_year(self) -> None:
        quarter = filed_quarters({"debt": 100.0, "interest_expense": 6.0})
        statement = prepare_history(None, quarter, TODAY).quarters[0]
        found = find_amount(statement, Measure.TOTAL_DEBT)
        assert _value(found) == (100, {Caveat.DEBT_LOOKS_INCOMPLETE})

    def test_rents_join_the_debt_in_international_accounts_only(self) -> None:
        figures = {"debt": 500, "noncurrent_leases": 70, "current_leases": 30}
        international = _amount(Measure.DEBT_WITH_LEASES, figures, IFRS.name)
        assert _value(international) == (600, set())
        assert _value(_amount(Measure.TOTAL_DEBT, figures, IFRS.name)) == (500, set())
        assert _value(_amount(Measure.DEBT_WITH_LEASES, {"debt": 500})) == (500, set())

    def test_unknown_rents_make_an_estimate(self) -> None:
        for figures in ({"debt": 500}, {"debt": 500, "current_leases": 30}):
            found = _amount(Measure.DEBT_WITH_LEASES, figures, IFRS.name)
            assert _value(found) == (500, {Caveat.LEASES_NOT_SHOWN})


class TestCash:
    """Trésorerie, investissements et intérêts."""

    def test_investments_that_are_not_shown_are_reported(self) -> None:
        found = _measured("cash_ratio", without=("short_term_investments",))
        assert found.value == Decimal("0.225")
        assert found.caveats == {Caveat.INVESTMENTS_NOT_SHOWN}
        assert found.confidence is Confidence.MEDIUM

    def test_untagged_investments_make_an_estimate_in_ifrs_only(self) -> None:
        """LVMH : 11,5 milliards de dette nette calculés, 6,9 publiés par la société."""
        figures = {"debt": 500, "cash": 120}
        american = _amount(Measure.NET_DEBT, figures)
        international = _amount(Measure.NET_DEBT, figures, IFRS.name)
        assert _value(american) == (380, {Caveat.INVESTMENTS_NOT_SHOWN})
        assert _value(international) == (380, {Caveat.INVESTMENTS_UNTAGGED})
        assert isinstance(american, Amount) and not american.estimated
        assert isinstance(international, Amount) and international.estimated
        known = _amount(Measure.NET_DEBT, {**figures, "short_term_investments": 80}, IFRS.name)
        assert _value(known) == (300, set())

    def test_debt_securities_count_and_shares_make_an_estimate(self) -> None:
        """NVIDIA, 25 octobre 2026 : 3,3 milliards de dette nette affichés, −21,1 sans les actions.

        Ses obligations ont leur propre étiquette, et ses 44 milliards d'actions n'en sont pas.
        """
        nvidia = {"debt": 32_400, "cash": 29_089, "short_term_investments": 24_423}
        tag = "DebtSecuritiesCurrent"
        assert tag in US_GAAP.balances[Figure.SHORT_TERM_INVESTMENTS]
        found = _amount(Measure.NET_DEBT, nvidia, short_term_investments=tag)
        assert _value(found) == (-21_112, set())
        found = _amount(
            Measure.NET_DEBT, {**nvidia, "listed_shares": 44_219}, short_term_investments=tag
        )
        assert _value(found) == (-21_112, {Caveat.LISTED_SHARES_LEFT_OUT})
        assert isinstance(found, Amount) and found.estimated

    def test_shares_are_named_only_when_they_matter_and_are_left_out(self) -> None:
        figures = {"cash": 100, "short_term_investments": 60, "listed_shares": 40}
        # Cette étiquette comprend déjà les actions.
        assert _value(_amount(Measure.LIQUID_FUNDS, figures)) == (160, set())
        few = {"cash": 100, "listed_shares": 5}
        assert _value(_amount(Measure.LIQUID_FUNDS, few)) == (100, {Caveat.INVESTMENTS_NOT_SHOWN})
        some = {"cash": 100, "listed_shares": 6}
        assert _value(_amount(Measure.LIQUID_FUNDS, some)) == (
            100,
            {Caveat.INVESTMENTS_NOT_SHOWN, Caveat.LISTED_SHARES_LEFT_OUT},
        )

    def test_cash_and_investments_in_one_figure(self) -> None:
        """Jazz Pharmaceuticals : 2 036 millions en caisse, 2 856 avec ses placements."""
        together = {"cash": 2_036, "cash_and_investments": 2_856}
        assert _value(_amount(Measure.LIQUID_FUNDS, together)) == (2_856, set())
        # Tennessee Valley Authority n'y range qu'une partie de sa trésorerie.
        partial = {"cash": 1_654, "cash_and_investments": 299}
        assert _value(_amount(Measure.LIQUID_FUNDS, partial)) == (
            1_654,
            {Caveat.INVESTMENTS_NOT_SHOWN},
        )
        both = {**together, "short_term_investments": 820}
        assert _value(_amount(Measure.LIQUID_FUNDS, both)) == (2_856, set())

    def test_software_and_patents_join_the_equipment(self) -> None:
        figures = {"capex_tangible": 60, "capex_intangible": 15}
        assert _value(_amount(Measure.CAPITAL_EXPENDITURE, figures)) == (75, set())
        assert _value(_amount(Measure.CAPITAL_EXPENDITURE, {"capex_tangible": 60})) == (
            60,
            {Caveat.INTANGIBLES_NOT_SHOWN},
        )
        with_software = {"capex_tangible": 60, "capex_software": 5}
        assert _value(_amount(Measure.CAPITAL_EXPENDITURE, with_software)) == (65, set())
        all_three = with_software | {"capex_intangible": 15}
        assert _value(_amount(Measure.CAPITAL_EXPENDITURE, all_three)) == (80, set())

    def test_patents_alone_are_not_the_whole_investment(self) -> None:
        found = _amount(Measure.CAPITAL_EXPENDITURE, {"capex_intangible": 15})
        assert found == Gap(Reason.MISSING_FIGURE, (Measure.CAPITAL_EXPENDITURE,))

    def test_international_cash_flow_is_before_rents_and_sometimes_interest(self) -> None:
        figures = {"operating_cash_flow": 100, "capex": 40}
        found = _amount(Measure.FREE_CASH_FLOW, figures, IFRS.name)
        assert _value(found) == (60, {Caveat.RENTS_OUTSIDE_OPERATIONS})
        figures["interest_paid_in_financing"] = 5
        assert (
            Caveat.INTEREST_OUTSIDE_OPERATIONS
            in _value(_amount(Measure.FREE_CASH_FLOW, figures, IFRS.name))[1]
        )

    def test_wide_finance_costs_make_an_estimate(self) -> None:
        figures = {"operating_profit": 100.0, "interest_expense": 20.0}
        wide = filed_years(figures, standard=IFRS.name, tags={"interest_expense": FINANCE_COSTS})
        found = measure("interest_coverage", wide)
        assert (found.value, found.status) == (5, Status.ESTIMATED)
        assert found.caveats == {Caveat.WIDER_INTEREST}
        exact = measure("interest_coverage", filed_years(figures, standard=IFRS.name))
        assert exact.status is Status.CALCULATED
