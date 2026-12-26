"""Tests de la relecture des fichiers communs, et des ventes qui n'en sont qu'une partie."""

from __future__ import annotations

import copy
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from modules.portfolio.adapters.published_accounts import UnreadableAccounts, read_company
from modules.portfolio.entities.accounting_standard import (
    IFRS,
    US_GAAP,
    US_GAAP_QUARTERS,
    is_partial_revenue,
)
from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    Filing,
    FiscalPeriod,
    Origin,
    Rejection,
)
from modules.portfolio.use_cases.build_accounts import TaggedAmount, build_accounts
from modules.portfolio.use_cases.build_quarters import DatedAmount, build_quarters
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.publish import read_json, write_accounts, write_quarters
from scripts.write_metric_catalog import PAGE, catalog_page

_FIRST_NINE_MONTHS = (date(2025, 1, 1), date(2025, 9, 30))
_WHOLE_YEAR = (date(2025, 1, 1), date(2025, 12, 31))
_LATEST = FiscalPeriod(
    date(2025, 1, 1),
    date(2025, 12, 31),
    {Figure.REVENUE: 1_000.5, Figure.NET_INCOME: -20.0, Figure.EPS_BASIC: -0.1},
    {
        Figure.REVENUE: Origin("Revenues"),
        Figure.NET_INCOME: Origin("ProfitLoss", restated=True),
        Figure.EPS_BASIC: Origin("EarningsPerShareBasic"),
    },
    {Figure.ASSETS: Rejection.SELF_CONTRADICTED},
)
_OLDER = FiscalPeriod(
    date(2024, 1, 1),
    date(2024, 12, 31),
    {Figure.REVENUE: 900.0},
    {Figure.REVENUE: Origin("SalesRevenueNet")},
    {},
    Filing(date(2025, 2, 20), "https://www.sec.gov/ancien"),
)
_QUARTER = FiscalPeriod(
    date(2025, 10, 1),
    date(2025, 12, 31),
    {Figure.REVENUE: 300.0, Figure.NET_INCOME: 30.0, Figure.CASH: 5.0},
    {
        Figure.REVENUE: Origin("Revenues", _WHOLE_YEAR, _FIRST_NINE_MONTHS, True),
        Figure.NET_INCOME: Origin("ProfitLoss", _WHOLE_YEAR, _FIRST_NINE_MONTHS, False),
        Figure.CASH: Origin("CashAndCashEquivalentsAtCarryingValue"),
    },
)
_Change = Callable[[dict[str, Any]], object]


def _report(*periods: FiscalPeriod) -> CompanyReport:
    return CompanyReport(
        "320193",
        "Exemple Inc.",
        date(2026, 2, 20),
        "https://www.sec.gov/recent",
        CompanyAccounts("USD", periods, US_GAAP.name),
        ("EXM", "EXM.B"),
    )


def _entry(path: Path) -> dict[str, Any]:
    found: dict[str, Any] = read_json(path)["320193"]
    return found


class TestReadCompany:
    """Ce qui est écrit par la tâche de nuit se relit à l'identique."""

    def test_years_come_back_unchanged(self, tmp_path: Path) -> None:
        report = _report(_LATEST, _OLDER)
        entry = _entry(write_accounts([report], tmp_path / "comptes.json"))
        company = read_company("320193", entry)
        assert company.filed.accounts == report.accounts
        assert company.filed.filing == Filing(report.published, report.source)
        assert (company.company, company.name, company.tickers) == (
            report.company,
            report.name,
            report.tickers,
        )

    def test_subtracted_quarters_come_back_unchanged(self, tmp_path: Path) -> None:
        report = _report(_QUARTER)
        entry = _entry(write_quarters([report], tmp_path / "trimestres.json"))
        assert read_company("320193", entry).filed.accounts == report.accounts

    def test_a_figure_from_a_newer_version_is_ignored(self, tmp_path: Path) -> None:
        entry = _entry(write_accounts([_report(_LATEST)], tmp_path / "comptes.json"))
        entry["periods"][0]["figures"]["carbon_emissions"] = 12.0
        entry["periods"][0]["rejected"]["water_used"] = "self_contradicted"
        assert read_company("320193", entry).filed.accounts.periods == (_LATEST,)

    @pytest.mark.parametrize(
        "damage",
        [
            lambda entry: entry.pop("currency"),
            lambda entry: entry.pop("source"),
            lambda entry: entry.update(published="hier"),
            lambda entry: entry.update(periods=None),
            lambda entry: entry["tags"].pop("revenue"),
            lambda entry: entry["periods"][0].update(end="2025-13-31"),
            lambda entry: entry["periods"][0]["figures"].update(revenue="mille"),
            lambda entry: entry["periods"][0]["figures"].update(revenue=True),
            lambda entry: entry["periods"][0]["figures"].update(revenue=None),
            lambda entry: entry["periods"][0]["figures"].update(revenue=float("nan")),
            lambda entry: entry["periods"][0]["figures"].update(revenue=float("inf")),
            lambda entry: entry["periods"][0]["rejected"].update(assets="parce que"),
        ],
    )
    def test_a_damaged_company_is_refused_as_a_whole(self, damage: _Change, tmp_path: Path) -> None:
        entry = _entry(write_accounts([_report(_LATEST)], tmp_path / "comptes.json"))
        read_company("320193", copy.deepcopy(entry))
        damage(entry)
        with pytest.raises(UnreadableAccounts, match="320193"):
            read_company("320193", entry)


class TestPartialRevenue:
    """Un loueur ou une banque qui n'étiquette qu'une petite partie de ses ventes."""

    @pytest.mark.parametrize(
        "part", [Figure.LEASE_INCOME, Figure.NET_INTEREST_INCOME, Figure.PREMIUMS_EARNED]
    )
    def test_sales_well_below_one_of_their_parts(self, part: Figure) -> None:
        assert is_partial_revenue({Figure.REVENUE: 40, part: 100})
        assert not is_partial_revenue({Figure.REVENUE: 95, part: 100})
        assert not is_partial_revenue({part: 100})
        assert not is_partial_revenue({Figure.REVENUE: 40})

    def test_a_profit_above_the_sales_proves_nothing(self) -> None:
        assert not is_partial_revenue({Figure.REVENUE: 40, Figure.OPERATING_PROFIT: 100})

    def test_year_is_kept_without_its_sales(self) -> None:
        first, last = _WHOLE_YEAR
        amounts = [
            TaggedAmount("Revenues", "USD", first, last, 10),
            TaggedAmount("OperatingLeaseLeaseIncome", "USD", first, last, 1_500),
            TaggedAmount("NetIncomeLoss", "USD", first, last, 200),
        ]
        accounts = build_accounts(amounts, US_GAAP)
        assert accounts is not None
        (year,) = accounts.periods
        assert year.figures == {Figure.LEASE_INCOME: 1_500, Figure.NET_INCOME_GROUP: 200}
        assert year.rejected == {Figure.REVENUE: Rejection.BELOW_PART}
        assert Figure.REVENUE not in year.origins

    def test_quarter_is_kept_without_its_sales(self) -> None:
        first, last = date(2025, 1, 1), date(2025, 3, 31)
        amounts = [
            DatedAmount(TaggedAmount(tag, "USD", first, last, value), date(2025, 5, 1))
            for tag, value in (("Revenues", 10), ("LeaseIncome", 400), ("NetIncomeLoss", 50))
        ]
        accounts = build_quarters(amounts, US_GAAP_QUARTERS)
        assert accounts is not None
        assert accounts.periods[0].figures == {
            Figure.LEASE_INCOME: 400,
            Figure.NET_INCOME_GROUP: 50,
        }
        assert accounts.periods[0].rejected == {Figure.REVENUE: Rejection.BELOW_PART}

    @pytest.mark.parametrize(("total", "kept"), [(16.0, False), (3_000.0, True)])
    def test_receivables_well_below_a_wider_tag(self, total: float, kept: bool) -> None:
        first, last = _WHOLE_YEAR
        amounts = [
            TaggedAmount("NetIncomeLoss", "USD", first, last, 200),
            TaggedAmount("AccountsReceivableNetCurrent", "USD", None, last, total),
            TaggedAmount("AccountsAndOtherReceivablesNetCurrent", "USD", None, last, 4_214),
        ]
        accounts = build_accounts(amounts, US_GAAP)
        assert accounts is not None
        (year,) = accounts.periods
        assert year.figures.get(Figure.RECEIVABLES) == (total if kept else None)
        assert (Figure.RECEIVABLES in year.rejected) is not kept
        assert not IFRS.is_contradicted(Figure.RECEIVABLES, total, [4_214])

    def test_lease_income_is_an_american_tag_only(self) -> None:
        assert Figure.LEASE_INCOME in US_GAAP.flows
        assert Figure.LEASE_INCOME not in IFRS.flows


def test_the_catalogue_page_says_what_the_code_does() -> None:
    assert PAGE.read_text(encoding="utf-8") == catalog_page(), (
        "Relancer : python -m scripts.write_metric_catalog"
    )
