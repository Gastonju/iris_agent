"""Comptes et annonces vraisemblables, tels que la tâche de nuit des cours les lit et les publie."""

from __future__ import annotations

import gzip
from datetime import date
from typing import Any

from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    FiscalPeriod,
    Origin,
)
from scripts.market_data.american_results import EarningsRelease, ReleaseDay
from scripts.market_data.announcement import Announcement
from scripts.market_data.company_report import CompanyReport
from scripts.market_data.french_accounts import FILE_HOST
from scripts.market_data.sec import Deposit

TODAY = date(2026, 12, 26)
CIK, ISIN = "1234", "FR0000120271"
# Un en-tête juste, puis un contenu qui ne se déplie pas.
DAMAGED_GZIP = gzip.compress(b"[]")[:10] + b"\xff" * 20
FRENCH_FILE = f"https://{FILE_HOST}/a/rapport-2025.zip"
_PUBLISHED = date(2026, 2, 20)
_SPRING, _SUMMER = date(2026, 4, 1), date(2026, 7, 1)


def filing(company: str = CIK, number: int = 1, year: int = 26) -> str:
    """Page d'un dépôt de cette société, écrite comme la SEC l'écrit."""
    return Deposit(int(company), "", f"{int(company):010d}-{year}-{number:06d}", _PUBLISHED).page


def _years(tags: dict[Figure, str], profit: float) -> tuple[FiscalPeriod, ...]:
    figures = {
        Figure.REVENUE: 9 * profit,
        Figure.NET_INCOME_GROUP: profit,
        Figure.EPS_BASIC: 1.5,
        Figure.ASSETS: 50 * profit,
    }
    origins = {figure: Origin(tags[figure]) for figure in figures}
    return tuple(
        FiscalPeriod(date(year, 1, 1), date(year, 12, 31), figures, origins)
        for year in (2025, 2024)
    )


def american_years(company: str = CIK, profit: float = 1e6) -> CompanyReport:
    """Rapport annuel américain, avec l'exercice d'avant."""
    tags = {
        Figure.REVENUE: "Revenues",
        Figure.NET_INCOME_GROUP: "NetIncomeLoss",
        Figure.EPS_BASIC: "EarningsPerShareBasic",
        Figure.ASSETS: "Assets",
    }
    accounts = CompanyAccounts("USD", _years(tags, profit), "us-gaap")
    return CompanyReport(
        company, "Company Inc.", _PUBLISHED, filing(company), accounts, ("CMP", "CMP-B")
    )


def french_years(isin: str = ISIN, profit: float = 1e6) -> CompanyReport:
    """Rapport annuel français, avec l'exercice d'avant."""
    tags = {
        Figure.REVENUE: "Revenue",
        Figure.NET_INCOME_GROUP: "ProfitLossAttributableToOwnersOfParent",
        Figure.EPS_BASIC: "BasicEarningsLossPerShare",
        Figure.ASSETS: "Assets",
    }
    accounts = CompanyAccounts("EUR", _years(tags, profit), "ifrs-full")
    return CompanyReport(isin, "Société", date(2026, 4, 1), FRENCH_FILE, accounts)


def american_quarters(company: str = CIK, profit: float = 1e6) -> CompanyReport:
    """Deux trimestres américains : un calculé par soustraction, et un publié tel quel."""
    half, quarter = (date(2026, 1, 1), date(2026, 6, 30)), (date(2026, 1, 1), date(2026, 3, 31))
    computed = Origin("NetIncomeLoss", half, quarter, verified=True)
    summer = FiscalPeriod(
        _SUMMER,
        date(2026, 9, 30),
        {Figure.NET_INCOME_GROUP: profit, Figure.DILUTED_SHARES: 5e6},
        {
            Figure.NET_INCOME_GROUP: Origin("NetIncomeLoss"),
            Figure.DILUTED_SHARES: Origin("WeightedAverageNumberOfDilutedSharesOutstanding"),
        },
    )
    spring = FiscalPeriod(
        _SPRING, half[1], {Figure.NET_INCOME_GROUP: profit}, {Figure.NET_INCOME_GROUP: computed}
    )
    accounts = CompanyAccounts("USD", (summer, spring), "us-gaap")
    return CompanyReport(
        company, "Company Inc.", date(2026, 11, 5), filing(company, 2), accounts, ("CMP",)
    )


def release_day(day: date, *numbers: int, missed: tuple[int, ...] = ()) -> ReleaseDay:
    """Annonces d'un jour : ces dépôts-là lus, ces autres restés illisibles."""

    def deposit(number: int) -> Deposit:
        return Deposit(int(CIK), "COMPANY INC", f"{int(CIK):010d}-26-{number:06d}", day)

    text = Announcement("Company Reports Third Quarter Results", "Revenue increased 25%", "")
    accepted = f"{day:%Y%m%d}160512"
    releases = tuple(
        EarningsRelease(deposit(number), ("CMP",), accepted, "3674", text) for number in numbers
    )
    return ReleaseDay(day, releases, tuple(deposit(number).number for number in missed))


def release_row(day: date, number: int = 1) -> dict[str, Any]:
    """Une annonce telle qu'elle est publiée."""
    return {
        "company": CIK,
        "name": "COMPANY INC",
        "tickers": ["CMP"],
        "accepted": f"{day:%Y%m%d}160512",
        "sector": "3674",
        "source": filing(number=number),
        "headline": "Company Reports Third Quarter Results",
        "highlights": "Revenue increased 25%",
        "outlook": "",
    }
