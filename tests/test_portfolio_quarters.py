"""Tests des comptes trimestriels : ce qui se calcule, et ce qu'il vaut mieux laisser vide."""

from __future__ import annotations

from datetime import date

import pytest

from modules.portfolio.entities.accounting_standard import US_GAAP_QUARTERS
from modules.portfolio.entities.company_accounts import CompanyAccounts, Figure
from modules.portfolio.use_cases.build_accounts import TaggedAmount
from modules.portfolio.use_cases.build_quarters import DatedAmount, build_quarters

_REVENUE, _CONTRACTS = "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"
_PROFIT = "NetIncomeLoss"
_ENDS = {3: 31, 6: 30, 9: 30, 12: 31}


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
