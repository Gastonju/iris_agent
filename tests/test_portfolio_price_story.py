"""Tests de ce qu'un prix raconte : pourquoi il a bougé, et ce qu'il suppose de la suite."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest

from modules.portfolio.adapters.market_export import export_market
from modules.portfolio.adapters.profile_export import export_profile
from modules.portfolio.entities.business import BusinessType
from modules.portfolio.entities.company_accounts import Filing
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.price_story import (
    Base,
    Cause,
    MarketView,
    Method,
    MultipleRange,
    NoExpectation,
    PriceMove,
)
from modules.portfolio.entities.profile import CompanyRecord, FinancialProfile
from modules.portfolio.use_cases.build_financial_profile import build_financial_profile
from modules.portfolio.use_cases.expect_growth import (
    LATER_GROWTH,
    WANTED,
    expect_growth,
    price_of_cash,
)
from modules.portfolio.use_cases.explain_price import explain_price, next_report
from modules.portfolio.use_cases.prepare_statements import prepare_history
from tests._holdings import UNTIL, price_book, rate_book
from tests._statements import TODAY, filed_quarters, filed_years, quoted

SHARE = "US0000000001"
# Cent actions à 20 : 2 000 en bourse, 20 fois le bénéfice, 5 % d'argent libre par an.
_YEAR = {
    "revenue": 1_000.0,
    "operating_profit": 200.0,
    "net_income_group": 100.0,
    "eps_diluted": 1.0,
    "operating_cash_flow": 150.0,
    "capex": 50.0,
    "assets": 2_000.0,
    "liabilities": 1_100.0,
    "equity": 900.0,
    "equity_group": 900.0,
    "shares_outstanding": 100.0,
    "diluted_shares": 100.0,
}
# Les comptes de 2024 sont sortis vers le 20 février 2025, ceux de 2025 le 20 février 2026.
_NEW_ACCOUNTS = date(2026, 2, 20)


def _profile(
    *changes: Mapping[str, float], sic: str = "", without: Sequence[str] = (), **quote: Any
) -> FinancialProfile:
    """Une société, un exercice par dictionnaire de changements, du plus récent au plus ancien."""
    years = [
        {name: value for name, value in {**_YEAR, **change}.items() if name not in without}
        for change in changes or ({}, {})
    ]
    history = prepare_history(filed_years(*years), None, TODAY)
    known = quoted(**{"day": UNTIL, **quote})
    profile = build_financial_profile(CompanyRecord("1", "Une société", history, sic, known), TODAY)
    assert profile is not None
    return profile


def _explained(
    profile: FinancialProfile,
    closes: Sequence[float | None],
    reader: Currency = Currency.DOLLAR,
    **rates: Any,
) -> tuple[tuple[PriceMove, ...], MultipleRange | None]:
    metrics = {metric.definition.id: metric for metric in profile.metrics}
    book = price_book({SHARE: closes})
    known = rate_book(**rates)
    return explain_price(metrics, profile.history, profile.quote, SHARE, book, known, reader)


# ─── Pourquoi le cours a bougé ────────────────────────────────────────────────


class TestMoves:
    def test_a_fall_without_worse_results_is_a_change_of_mind(self) -> None:
        closes = [20.0] * 30 + [40.0] + [20.0] * 33
        moves, usual = _explained(_profile(), closes)
        peak, year = moves
        assert peak.is_from_peak and not year.is_from_peak
        assert peak.change == pytest.approx(-0.5)
        assert peak.results_change == pytest.approx(0.0)
        assert (peak.multiple_before, peak.multiple_now) == pytest.approx((40.0, 20.0))
        assert peak.cause is Cause.MULTIPLE
        assert year.cause is Cause.NONE
        assert usual is not None
        assert (usual.low, usual.middle, usual.high, usual.now) == pytest.approx((20, 20, 40, 20))

    def test_a_high_a_year_ago_is_told_once(self) -> None:
        moves, _ = _explained(_profile(), [40.0] * 15 + [20.0] * 49)
        assert [move.is_from_peak for move in moves] == [True]

    def test_a_fall_with_worse_results_follows_them(self) -> None:
        profile = _profile({}, {"net_income_group": 200.0, "eps_diluted": 2.0})
        moves, _ = _explained(profile, [38.0] * 17 + [20.0] * 47)
        assert moves[-1].results_change == pytest.approx(-0.5)
        assert moves[-1].cause is Cause.RESULTS

    @pytest.mark.parametrize("before", [12.0, 19.0, 33.0])
    @pytest.mark.parametrize("income", [60.0, 100.0, 240.0])
    @pytest.mark.parametrize("dollar", [0.9, 1.0, 1.3])
    def test_the_parts_always_give_the_whole(
        self, before: float, income: float, dollar: float
    ) -> None:
        profile = _profile({}, {"net_income_group": income, "eps_diluted": income / 100})
        moves, _ = _explained(
            profile,
            [before] * 40 + [20.0] * 24,
            Currency.EURO,
            USD=lambda day: 1.0 if day >= UNTIL else dollar,
        )
        year = moves[-1]
        parts = (1 + year.results_change) * (1 + year.multiple_change)
        assert 1 + year.change == pytest.approx(parts)
        # Les cours sont en euros : le mouvement total est celui que voit une personne en euros.
        assert year.total_change == pytest.approx(20.0 / before - 1)

    def test_only_accounts_already_out_count(self) -> None:
        profile = _profile({}, {"net_income_group": 50.0, "eps_diluted": 0.5})
        _, usual = _explained(profile, [20.0] * 64)
        assert usual is not None
        # Avant la sortie des comptes de 2025, 20 dollars payaient 0,50 de bénéfice.
        assert (usual.low, usual.high) == pytest.approx((20.0, 40.0))
        weeks_before = sum(day < _NEW_ACCOUNTS for day in price_book({SHARE: [1.0] * 53}).weeks)
        assert 0 < weeks_before < usual.weeks / 2 and usual.middle == pytest.approx(20.0)

    def test_a_loss_is_compared_with_sales(self) -> None:
        profile = _profile({"net_income_group": -10.0, "eps_diluted": -0.1}, {})
        moves, usual = _explained(profile, [30.0] * 30 + [20.0] * 34)
        assert {move.base for move in moves} == {Base.SALES}
        assert usual is not None and usual.now == pytest.approx(2.0)

    def test_many_new_shares_forbid_the_comparison(self) -> None:
        profile = _profile({}, {"diluted_shares": 80.0})
        assert profile.share_growth == pytest.approx(0.25)
        assert _explained(profile, [30.0] * 30 + [20.0] * 34) == ((), None)

    def test_too_few_weeks_say_nothing(self) -> None:
        assert _explained(_profile(), [20.0] * 10) == ((), None)

    def test_a_price_of_another_day_says_nothing(self) -> None:
        profile = _profile(day=date(2026, 11, 20))
        assert _explained(profile, [20.0] * 64) == ((), None)

    def test_an_unknown_share_or_no_price_says_nothing(self) -> None:
        profile = _profile()
        metrics = {metric.definition.id: metric for metric in profile.metrics}
        book, rates = price_book({"autre": [20.0] * 64}), rate_book()
        args = (metrics, profile.history)
        for quote in (profile.quote, None):
            found = explain_price(*args, quote, SHARE, book, rates, Currency.EURO)
            assert found == ((), None)

    def test_an_unknown_currency_says_nothing(self) -> None:
        assert _explained(_profile(), [20.0] * 64, USD=lambda _day: None) == ((), None)


# ─── Ce que le prix suppose ───────────────────────────────────────────────────


class TestExpectation:
    def test_steady_growth_gives_the_textbook_price(self) -> None:
        # Croissance constante : le prix est celui de Gordon, sans calcul par année.
        for wanted in WANTED:
            known = (1 + LATER_GROWTH) / (wanted - LATER_GROWTH)
            assert price_of_cash(LATER_GROWTH, wanted) == pytest.approx(known)

    @pytest.mark.parametrize("growth", [-0.1, 0.0, 0.05, 0.2])
    def test_the_growth_it_finds_gives_back_the_price(self, growth: float) -> None:
        # Une action vaut 20 et la société en compte cent.
        cash = 2_000.0 / price_of_cash(growth, 0.09)
        found = _profile({"operating_cash_flow": 50.0 + cash}, {}).expectation
        assert found is not None and found.method is Method.CASH and found.reason is None
        needed = {case.wanted: case.needed for case in found.cases}
        assert needed[0.09] == pytest.approx(growth, abs=1e-6)
        assert needed[0.07] < needed[0.09] < needed[0.11]

    def test_it_comes_with_what_the_company_really_did(self) -> None:
        found = _profile({}, {"revenue": 800.0}).expectation
        assert found is not None
        assert (found.actual, found.actual_years) == (pytest.approx(0.25), 1)

    def test_spending_more_than_it_earns_gives_no_number(self) -> None:
        found = _profile({"capex": 400.0}, {}).expectation
        assert found is not None
        assert (found.cases, found.reason) == ((), NoExpectation.SPENDS_MORE)

    def test_a_price_without_any_link_to_cash_gives_no_number(self) -> None:
        found = _profile({"operating_cash_flow": 50.5}, {}).expectation
        assert found is not None and found.reason is NoExpectation.OUT_OF_RANGE

    def test_without_cash_figures_it_starts_from_profit(self) -> None:
        found = _profile(without=("operating_cash_flow", "capex")).expectation
        assert found is not None and found.method is Method.PROFIT
        assert found.cases[0].needed > 0

    def test_without_any_profit_it_says_so(self) -> None:
        loss = {"net_income_group": -10.0, "eps_diluted": -0.1}
        found = _profile(loss, {}, without=("operating_cash_flow", "capex")).expectation
        assert found is not None and found.reason is NoExpectation.NOT_ENOUGH

    def test_a_bank_is_read_through_its_capital(self) -> None:
        metrics = {m.definition.id: m for m in _profile().metrics}
        at_book = replace(metrics["price_to_book"], value=Decimal(1))
        found = expect_growth({**metrics, "price_to_book": at_book}, (), BusinessType.BANK)
        assert found.method is Method.CAPITAL
        # Payée juste son capital, une banque doit gagner dessus ce que veut l'acheteur.
        assert [case.needed for case in found.cases] == pytest.approx(list(WANTED))
        nothing = expect_growth({}, (), BusinessType.INSURER)
        assert nothing.reason is NoExpectation.NOT_ENOUGH

    def test_each_business_has_its_own_trap(self) -> None:
        metrics = {m.definition.id: m for m in _profile().metrics}
        property_owner = expect_growth(metrics, (), BusinessType.REAL_ESTATE)
        assert property_owner.reason is NoExpectation.PROPERTY
        assert expect_growth(metrics, (), BusinessType.ENERGY).is_cyclical
        assert not expect_growth(metrics, (), BusinessType.RETAIL).is_cyclical

    def test_an_unusual_year_is_flagged(self) -> None:
        usual = _profile({}, {}, {}, {}).expectation
        assert usual is not None and usual.unusual is None
        rich = _profile({"operating_cash_flow": 350.0}, {}, {}, {}).expectation
        assert rich is not None and rich.unusual == pytest.approx(3.0)


# ─── La suite ─────────────────────────────────────────────────────────────────


class TestOutlook:
    def test_next_accounts_follow_the_usual_pace(self) -> None:
        # Exercice 2025 sorti 51 jours après sa fin : le suivant vers le 20 février 2027.
        assert _profile().next_report == date(2027, 2, 20)

    def test_quarters_come_faster(self) -> None:
        quarters = filed_quarters(*[{"revenue": 10.0, "net_income_group": 1.0}] * 5)
        history = prepare_history(None, quarters, TODAY)
        profile = build_financial_profile(CompanyRecord("1", "Une société", history), TODAY)
        assert profile is not None
        assert profile.next_report == date(2027, 2, 4)
        assert next_report(history, TODAY, is_sure=True) is None

    def test_yearly_accounts_take_longer_than_quarterly_ones(self) -> None:
        """Le trimestre est sorti en 36 jours, la dernière année en 51 : c'est elle qui compte."""
        quarters = filed_quarters(*[{"revenue": 10.0, "net_income_group": 1.0}] * 5)
        history = prepare_history(filed_years({"revenue": 40.0}), quarters, TODAY)
        assert next_report(history, TODAY) == date(2027, 2, 19)
        assert next_report(history, TODAY, is_sure=True) == date(2027, 2, 19)

    @pytest.mark.parametrize(
        ("year_end", "wait", "expected"),
        [
            # Un rapport annuel très en retard ne dit rien de l'habitude : deux mois, à peu près.
            (date(2025, 12, 31), 126, date(2027, 2, 28)),
            # Après les comptes de l'année, le délai d'un trimestre n'est pas connu.
            (date(2026, 9, 30), 51, date(2027, 2, 19)),
        ],
        ids=["late", "after the yearly ones"],
    )
    def test_a_delay_that_is_not_the_usual_one_is_only_a_guess(
        self, year_end: date, wait: int, expected: date
    ) -> None:
        quarters = filed_quarters(*[{"revenue": 10.0, "net_income_group": 1.0}] * 5)
        known = prepare_history(filed_years({"revenue": 40.0}), quarters, TODAY)
        out = Filing(year_end + timedelta(wait), "")
        history = replace(known, years=(replace(known.years[0], end=year_end, filing=out),))
        assert next_report(history, TODAY) == expected
        assert next_report(history, TODAY, is_sure=True) is None

    def test_the_share_count_needs_a_single_report(self) -> None:
        profile = _profile({}, {"diluted_shares": 102.0})
        assert profile.share_growth == pytest.approx(-2 / 102)
        assert _profile({}).share_growth is None


def test_everything_can_be_written_down() -> None:
    profile = _profile()
    moves, usual = _explained(profile, [30.0] * 30 + [20.0] * 34, Currency.EURO)
    outlook = export_profile(profile)["outlook"]
    assert [case["wanted"] for case in outlook["expectation"]["cases"]] == ["0.07", "0.09", "0.11"]
    row = export_market(MarketView(None, moves, usual, Currency.EURO))
    assert json.loads(json.dumps(row)) == row
    assert row["behaviour"] is None and row["moves"][0]["cause"] == "multiple"
    assert row["usual_multiple"]["now"] == "20"
