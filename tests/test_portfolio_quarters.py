"""Tests des comptes trimestriels : ce qui se calcule, et ce qu'il vaut mieux laisser vide."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from modules.portfolio.entities.accounting_standard import US_GAAP_QUARTERS
from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    FiscalPeriod,
    Rejection,
)
from modules.portfolio.use_cases.build_accounts import TaggedAmount
from modules.portfolio.use_cases.build_quarters import DatedAmount, build_quarters

_REVENUE, _CONTRACTS = "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"
_PROFIT = "NetIncomeLoss"
_ENDS = {3: 31, 4: 30, 6: 30, 7: 31, 9: 30, 12: 31}


def _amount(
    value: float,
    first_month: int,
    last_month: int,
    tag: str = _PROFIT,
    *,
    year: int = 2025,
    published: str = "",
    unit: str = "USD",
) -> DatedAmount:
    """Chiffre d'une période de mois entiers, publié le mois suivant sauf mention contraire."""
    end = date(year, last_month, _ENDS[last_month])
    day = (
        date.fromisoformat(published)
        if published
        else date(year + last_month // 12, last_month % 12 + 2, 1)
    )
    return DatedAmount(TaggedAmount(tag, unit, date(year, first_month, 1), end, value), day)


def _year(tag: str = _PROFIT, *, year: int = 2025, last: float = 40) -> list[DatedAmount]:
    """Une année normale : trois trimestres publiés seuls, neuf mois, puis l'année entière."""
    return [
        _amount(10, 1, 3, tag, year=year),
        _amount(20, 4, 6, tag, year=year),
        _amount(30, 7, 9, tag, year=year),
        _amount(60, 1, 9, tag, year=year),
        _amount(60 + last, 1, 12, tag, year=year),
    ]


def _values(accounts: CompanyAccounts | None, figure: Figure) -> dict[str, float | None]:
    assert accounts is not None
    return {f"{p.end:%Y-%m}": p.figures.get(figure) for p in accounts.periods}


def _profits(*amounts: DatedAmount) -> dict[str, float | None]:
    return _values(build_quarters(amounts, US_GAAP_QUARTERS), Figure.NET_INCOME_GROUP)


class TestLastQuarter:
    """Le dernier trimestre n'est presque jamais publié seul."""

    def test_it_is_the_year_minus_nine_months(self) -> None:
        accounts = build_quarters(_year(), US_GAAP_QUARTERS)
        assert accounts is not None
        assert accounts.currency == "USD"
        assert accounts.periods[0].start == date(2025, 10, 1)
        assert _values(accounts, Figure.NET_INCOME_GROUP) == {
            "2025-12": 40,
            "2025-09": 30,
            "2025-06": 20,
            "2025-03": 10,
        }

    def test_activity_sold_in_between_leaves_it_empty(self) -> None:
        # Le rapport annuel 2025 redonne 2024 sans l'activité vendue : 100 devient 70.
        restated = _amount(70, 1, 12, year=2024, published="2026-02-01")
        found = _profits(*_year(year=2024), *_year(last=10), restated)
        assert "2025-12" not in found
        assert found["2025-09"] == 30

    def test_nine_months_that_do_not_match_their_quarters_leave_it_empty(self) -> None:
        amounts = [a for a in _year() if a.amount.amount != 60]
        assert "2025-12" not in _profits(*amounts, _amount(75, 1, 9))

    def test_nine_months_corrected_later_do_not_change_it(self) -> None:
        later = _amount(45, 1, 9, published="2026-11-01")
        assert _profits(*_year(), later)["2025-12"] == 40

    @pytest.mark.parametrize("total", [30, 5_000], ids=["négatif", "faute de frappe"])
    def test_unlikely_sales_are_left_empty(self, total: float) -> None:
        sales = [a for a in _year(_REVENUE) if a.amount.amount != 100]
        amounts = [*_year(), *sales, _amount(total, 1, 12, _REVENUE)]
        found = _values(build_quarters(amounts, US_GAAP_QUARTERS), Figure.REVENUE)
        assert found["2025-12"] is None
        assert found["2025-09"] == 30


class TestOverlap:
    """Les mêmes jours ne comptent jamais dans deux trimestres."""

    def test_quarters_of_a_bought_company_do_not_displace_the_others(self) -> None:
        # Un rapport cite aussi une période de quatre mois, et des trimestres décalés d'un mois.
        others = (_amount(99, 6, 9), _amount(88, 5, 7), _amount(77, 2, 4))
        found = _profits(*_year(), *others)
        assert found == {"2025-12": 40, "2025-09": 30, "2025-06": 20, "2025-03": 10}

    def test_quarters_counted_in_weeks_may_touch(self) -> None:
        def quarter(value: float, start: date, end: date) -> DatedAmount:
            return DatedAmount(TaggedAmount(_PROFIT, "USD", start, end, value), end + timedelta(30))

        accounts = build_quarters(
            [
                quarter(1, date(2025, 1, 1), date(2025, 4, 1)),
                quarter(2, date(2025, 3, 30), date(2025, 6, 28)),
            ],
            US_GAAP_QUARTERS,
        )
        assert _values(accounts, Figure.NET_INCOME_GROUP) == {"2025-06": 2, "2025-04": 1}


class TestPublishedQuarters:
    """Les chiffres donnés tels quels par la société."""

    def test_whole_year_written_as_a_quarter_is_refused(self) -> None:
        wrong = _amount(100, 10, 12, published="2026-02-01")
        assert "2025-12" not in _profits(*_year(), wrong)

    def test_published_last_quarter_wins_over_the_computed_one(self) -> None:
        assert _profits(*_year(), _amount(41, 10, 12))["2025-12"] == 41

    def test_latest_version_of_a_quarter_is_kept(self) -> None:
        assert _profits(*_year(), _amount(12, 1, 3, published="2026-05-01"))["2025-03"] == 12

    def test_cash_is_only_published_since_the_start_of_the_year(self) -> None:
        cash = "NetCashProvidedByUsedInOperatingActivities"
        amounts = [
            *_year(),
            _amount(5, 1, 3, cash),
            _amount(12, 1, 6, cash),
            _amount(9, 1, 9, cash),
        ]
        found = _values(build_quarters(amounts, US_GAAP_QUARTERS), Figure.OPERATING_CASH_FLOW)
        assert found == {"2025-12": None, "2025-09": -3, "2025-06": 7, "2025-03": 5}

    def test_average_number_of_shares_is_never_subtracted(self) -> None:
        shares = "WeightedAverageNumberOfDilutedSharesOutstanding"
        amounts = [*_year(), *(_amount(100, *m, shares, unit="shares") for m in ((7, 9), (1, 12)))]
        found = _values(build_quarters(amounts, US_GAAP_QUARTERS), Figure.DILUTED_SHARES)
        assert found == {"2025-12": None, "2025-09": 100, "2025-06": None, "2025-03": None}

    def test_two_labels_are_never_mixed(self) -> None:
        amounts = [
            *_year(),
            _amount(500, 1, 3, _REVENUE),
            _amount(80, 7, 9, _CONTRACTS),
            _amount(70, 4, 6, _CONTRACTS),
        ]
        found = _values(build_quarters(amounts, US_GAAP_QUARTERS), Figure.REVENUE)
        assert found == {"2025-12": None, "2025-09": 80, "2025-06": 70, "2025-03": None}

    def test_sales_of_a_bank_are_not_its_whole_revenue(self) -> None:
        fees, total = (
            _amount(5, 7, 9, _CONTRACTS),
            _amount(90, 7, 9, "RevenuesNetOfInterestExpense"),
        )
        interest = _amount(80, 7, 9, "InterestAndDividendIncomeOperating")
        for amounts, revenue in (
            ([fees], 5),
            ([fees, interest], None),
            ([fees, interest, total], 90),
        ):
            accounts = build_quarters([*_year(), *amounts], US_GAAP_QUARTERS)
            assert _values(accounts, Figure.REVENUE)["2025-09"] == revenue

    @pytest.mark.parametrize(
        ("total", "customers", "revenue"),
        [
            (0, 80, None),  # Une ligne annexe vide, rangée sous « total ».
            (90, 90_000, None),  # Une partie écrite mille fois trop grande.
            (60, 80, 60),  # Pertes de couverture : le total est bien plus bas que les ventes.
            (90, 80, 90),
        ],
    )
    def test_total_far_below_one_of_its_parts_is_left_out(
        self, total: float, customers: float, revenue: float | None
    ) -> None:
        amounts = [_amount(total, 7, 9, _REVENUE), _amount(customers, 7, 9, _CONTRACTS)]
        accounts = build_quarters([*_year(), *amounts], US_GAAP_QUARTERS)
        assert _values(accounts, Figure.REVENUE)["2025-09"] == revenue

    def test_total_before_interest_paid_comes_first(self) -> None:
        amounts = [
            _amount(90, 7, 9, _REVENUE),
            _amount(50, 7, 9, "RevenuesNetOfInterestExpense"),
        ]
        accounts = build_quarters([*_year(), *amounts], US_GAAP_QUARTERS)
        assert _values(accounts, Figure.REVENUE)["2025-09"] == 90

    def test_order_backlog_is_read_at_the_end_of_the_quarter(self) -> None:
        backlog = TaggedAmount(
            "RevenueRemainingPerformanceObligation", "USD", None, date(2025, 9, 30), 900
        )
        amounts = [*_year(), DatedAmount(backlog, date(2025, 11, 1))]
        found = _values(build_quarters(amounts, US_GAAP_QUARTERS), Figure.ORDER_BACKLOG)
        assert found["2025-09"] == 900
        assert found["2025-06"] is None

    def test_only_three_years_and_a_quarter_are_kept(self) -> None:
        amounts = [amount for year in range(2020, 2026) for amount in _year(year=year)]
        assert len(_profits(*amounts)) == 13

    def test_company_without_quarters_is_skipped(self) -> None:
        assert build_quarters([_amount(100, 1, 12)], US_GAAP_QUARTERS) is None
        assert build_quarters([], US_GAAP_QUARTERS) is None


def _periods(*amounts: DatedAmount) -> dict[str, FiscalPeriod]:
    accounts = build_quarters(amounts, US_GAAP_QUARTERS)
    assert accounts is not None
    return {f"{period.end:%Y-%m}": period for period in accounts.periods}


def _dated(value: float, start: str, end: str, published: str) -> DatedAmount:
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    return DatedAmount(
        TaggedAmount(_PROFIT, "USD", first, last, value), date.fromisoformat(published)
    )


class TestOrigin:
    """Chaque chiffre dit s'il a été publié, calculé, corrigé ou refusé."""

    def test_last_quarter_keeps_the_two_periods_it_comes_from(self) -> None:
        found = _periods(*_year())
        last = found["2025-12"].origins[Figure.NET_INCOME_GROUP]
        assert last.derived
        assert last.whole == (date(2025, 1, 1), date(2025, 12, 31))
        assert last.part == (date(2025, 1, 1), date(2025, 9, 30))
        assert last.verified  # 10 + 20 + 30 font bien les 60 des neuf mois.
        assert last.tag == _PROFIT
        summer = found["2025-09"].origins[Figure.NET_INCOME_GROUP]
        assert (summer.derived, summer.whole, summer.restated) == (False, None, False)

    def test_calculation_without_all_the_quarters_is_not_verified(self) -> None:
        without_spring = [_year()[0], *_year()[2:]]
        found = _periods(*without_spring)
        assert found["2025-12"].figures[Figure.NET_INCOME_GROUP] == 40
        assert not found["2025-12"].origins[Figure.NET_INCOME_GROUP].verified

    @pytest.mark.parametrize("missing", [0, 1, 2], ids=["T1", "T2", "T3"])
    def test_a_missing_quarter_is_never_invented(self, missing: int) -> None:
        amounts = _year()
        gone = amounts.pop(missing).amount.end
        found = _periods(*amounts)
        assert found["2025-12"].figures[Figure.NET_INCOME_GROUP] == 40
        # Seul le cumul des neuf mois finit le même jour que l'été : il ne le remplace pas.
        assert f"{gone:%Y-%m}" not in found

    def test_without_nine_months_the_last_quarter_stays_missing(self) -> None:
        amounts = [item for item in _year() if item.amount.amount != 60]
        assert "2025-12" not in _periods(*amounts)

    def test_corrected_figure_is_the_latest_and_says_so(self) -> None:
        fixed = _amount(33, 7, 9, published="2026-03-01")
        origin = _periods(*_year(), fixed)["2025-09"]
        assert origin.figures[Figure.NET_INCOME_GROUP] == 33
        assert origin.origins[Figure.NET_INCOME_GROUP].restated

    def test_other_rounding_is_not_a_correction(self) -> None:
        same = _amount(30.01, 7, 9, published="2026-03-01")
        origin = _periods(*_year(), same)["2025-09"].origins[Figure.NET_INCOME_GROUP]
        assert not origin.restated

    def test_refused_figure_says_why(self) -> None:
        revenue = [
            _amount(100, 1, 3, _REVENUE),
            _amount(100, 4, 6, _REVENUE),
            _amount(100, 7, 9, _REVENUE),
            _amount(300, 1, 9, _REVENUE),
            _amount(250, 1, 12, _REVENUE),
        ]
        last = _periods(*_year(), *revenue)["2025-12"]
        assert Figure.REVENUE not in last.figures
        assert last.rejected == {Figure.REVENUE: Rejection.NEGATIVE_SALES}

    def test_scope_change_says_why(self) -> None:
        both = [
            *_year(_REVENUE, year=2024),
            *_year(_REVENUE, last=10),
            _amount(70, 1, 12, _REVENUE, year=2024, published="2026-02-01"),
        ]
        last = _periods(*_year(year=2024), *_year(), *both)["2025-12"]
        assert last.rejected[Figure.REVENUE] == Rejection.SCOPE_CHANGED


class TestOtherCalendars:
    """Un exercice ne finit pas toujours en décembre, et ne fait pas toujours douze mois ronds."""

    def test_year_that_ends_in_january(self) -> None:
        found = _periods(
            _dated(10, "2025-02-02", "2025-05-03", "2025-06-01"),
            _dated(20, "2025-05-04", "2025-08-02", "2025-09-01"),
            _dated(30, "2025-08-03", "2025-11-01", "2025-12-01"),
            _dated(60, "2025-02-02", "2025-11-01", "2025-12-01"),
            _dated(100, "2025-02-02", "2026-01-31", "2026-03-20"),
        )
        last = found["2026-01"]
        assert (last.start, last.end) == (date(2025, 11, 2), date(2026, 1, 31))
        assert last.figures[Figure.NET_INCOME_GROUP] == 40
        assert last.origins[Figure.NET_INCOME_GROUP].verified

    def test_year_of_fifty_three_weeks(self) -> None:
        # Quatorze semaines au dernier trimestre : 371 jours en tout.
        found = _periods(
            _dated(10, "2024-12-29", "2025-03-29", "2025-05-01"),
            _dated(20, "2025-03-30", "2025-06-28", "2025-08-01"),
            _dated(30, "2025-06-29", "2025-09-27", "2025-11-01"),
            _dated(60, "2024-12-29", "2025-09-27", "2025-11-01"),
            _dated(104, "2024-12-29", "2026-01-03", "2026-02-20"),
        )
        last = found["2026-01"]
        assert (last.end - last.start).days + 1 == 98
        assert last.figures[Figure.NET_INCOME_GROUP] == 44

    def test_periods_that_do_not_start_together_are_never_subtracted(self) -> None:
        # Changement de date de clôture : les neuf mois ne sont pas le début de cette année-là.
        found = _periods(
            _dated(30, "2025-07-01", "2025-09-30", "2025-11-01"),
            _dated(60, "2025-02-01", "2025-09-30", "2025-11-01"),
            _dated(100, "2025-01-01", "2025-12-31", "2026-02-20"),
        )
        assert list(found) == ["2025-09"]
