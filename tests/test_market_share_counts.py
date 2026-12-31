"""Tests du nombre d'actions que le reste du même rapport contredit."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date
from typing import Any

import pytest

from modules.portfolio.entities.company_accounts import Figure
from scripts.market_data.american_accounts import read_companies
from scripts.market_data.run_report import SourceReport
from scripts.market_data.share_counts import drop_contradicted_counts

_M = 1_000_000
_WRITTEN = "CommonStockSharesOutstanding"
_FIRST_PAGE = "EntityCommonStockSharesOutstanding"
_AVERAGE = "WeightedAverageNumberOfDilutedSharesOutstanding"
_YEAR = ("2025-01-01", "2025-12-31")


def _row(number: float | None, start: str = "", end: str = "2025-12-31", report: str = "a") -> Any:
    row = {"val": number, "end": end, "accn": report, "form": "10-K", "filed": "2026-02-20"}
    return {**row, "start": start} if start else row


def _company(
    written: float = 200 * _M, first_page: float | None = 100 * _M, average: float = 102 * _M
) -> dict[str, Any]:
    """Par défaut, 200 millions d'actions au bilan, dont la moitié rachetées par la société."""

    def tag(*rows: Any, unit: str = "shares") -> dict[str, Any]:
        return {"units": {unit: list(rows)}}

    accounts = {
        _WRITTEN: tag(_row(written), _row(written, end="2024-12-31")),
        _AVERAGE: tag(_row(average, _YEAR[0])),
        "NetIncomeLoss": tag(_row(50 * _M, _YEAR[0]), unit="USD"),
        "Assets": tag(_row(900 * _M), unit="USD"),
    }
    pages = {} if first_page is None else {_FIRST_PAGE: tag(_row(first_page, end="2026-02-10"))}
    return {"entityName": "Company Inc.", "facts": {"us-gaap": accounts, "dei": pages}}


def _kept(company: dict[str, Any]) -> list[Any]:
    drop_contradicted_counts(company)
    return [row["accn"] for row in company["facts"]["us-gaap"][_WRITTEN]["units"]["shares"]]


@pytest.mark.parametrize(
    ("written", "first_page", "average"),
    [
        # Actions rachetées encore comptées, puis actions oubliées.
        (1_900 * _M, 1_708 * _M, 1_759 * _M),
        (57 * _M, 105.5 * _M, 106.8 * _M),
    ],
)
def test_two_numbers_that_agree_win_over_the_balance_sheet(
    written: float, first_page: float, average: float
) -> None:
    assert _kept(_company(written, first_page, average)) == []


@pytest.mark.parametrize(
    ("written", "first_page", "average"),
    [
        (100 * _M, 160 * _M, 101 * _M),  # Fusion après la clôture.
        (160 * _M, 161 * _M, 100 * _M),  # Grosse émission en fin d'année.
        (100 * _M, 99 * _M, 130 * _M),  # Beaucoup d'actions promises, comptées dans la moyenne.
        (104 * _M, 100 * _M, 100 * _M),  # Quelques rachats.
        (100 * _M, 100 * _M, 100_000),  # Moyenne écrite en milliers.
        (120 * _M, 100 * _M, 145 * _M),  # Trois nombres, aucun accord.
        (200 * _M, None, 102 * _M),  # Plusieurs sortes d'actions : pas de première page.
    ],
)
def test_one_number_alone_proves_nothing(
    written: float, first_page: float | None, average: float
) -> None:
    assert _kept(_company(written, first_page, average)) == ["a", "a"]


def test_each_report_is_judged_on_its_own_numbers() -> None:
    company = _company()
    rows = company["facts"]["us-gaap"][_WRITTEN]["units"]["shares"]
    rows.append(_row(100 * _M, end="2023-12-31", report="b"))
    assert _kept(company) == ["b"]


def test_the_latest_and_shortest_average_is_the_one_compared() -> None:
    """Le dernier trimestre, et ni l'année entière ni le trimestre d'il y a un an."""
    company = _company(average=190 * _M)
    average = company["facts"]["us-gaap"][_AVERAGE]["units"]["shares"]
    average.append(_row(102 * _M, "2025-10-01"))
    average.append(_row(190 * _M, "2024-10-01", "2024-12-31"))
    assert _kept(company) == []


def test_the_latest_first_page_is_the_one_compared() -> None:
    """Un rapport corrigé en porte deux : seule la dernière date compte."""
    company = _company()
    company["facts"]["dei"][_FIRST_PAGE]["units"]["shares"].append(_row(200 * _M, end="2026-01-05"))
    assert _kept(company) == []


def test_the_average_has_two_names() -> None:
    company = _company()
    accounts = company["facts"]["us-gaap"]
    accounts["WeightedAverageNumberOfShareOutstandingBasicAndDiluted"] = accounts.pop(_AVERAGE)
    assert _kept(company) == []


def test_an_incomplete_row_never_costs_the_accounts() -> None:
    company = _company()
    company["facts"]["us-gaap"][_WRITTEN]["units"]["shares"].append({"val": 5})
    drop_contradicted_counts(company)
    assert company["facts"]["us-gaap"][_WRITTEN]["units"]["shares"] == [{"val": 5}]
    drop_contradicted_counts({"entityName": "Company Inc."})


@pytest.mark.parametrize("damaged", [None, "12", 0, -1, float("inf"), float("nan")])
def test_a_damaged_number_is_not_read(damaged: Any) -> None:
    company = _company()
    late = _row(damaged, end="2026-03-01")
    undated = {**_row(1.0), "end": None}
    company["facts"]["dei"][_FIRST_PAGE]["units"]["shares"] += [{"val": 5}, late, undated]
    assert _kept(company) == []


@pytest.mark.parametrize(("first_page", "is_kept"), [(100 * _M, False), (199 * _M, True)])
def test_the_night_publishes_the_average_alone(first_page: float, is_kept: bool) -> None:
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as files:
        files.writestr("CIK0000001234.json", json.dumps(_company(first_page=first_page)))
    found = read_companies(archive, {1234: ("CMP",)}, date(2026, 12, 25), SourceReport())
    figures = found.years[0].accounts.periods[0].figures
    assert figures[Figure.DILUTED_SHARES] == 102 * _M
    assert (Figure.SHARES_OUTSTANDING in figures) is is_kept
