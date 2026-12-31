"""Société inventée qui passe le tri des idées, à abîmer point par point dans les tests."""

from __future__ import annotations

import math
import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from modules.portfolio.adapters.published_contents import write_contents
from modules.portfolio.adapters.published_economy import write_economy
from modules.portfolio.adapters.published_histories import write_histories
from modules.portfolio.adapters.published_ideas import write_books
from modules.portfolio.adapters.published_index_funds import write_index_funds
from modules.portfolio.adapters.published_news import write_news
from modules.portfolio.adapters.published_rates import write_rates
from modules.portfolio.adapters.published_trends import write_trends
from modules.portfolio.adapters.published_young import write_young
from modules.portfolio.entities.company_accounts import (
    CompanyAccounts,
    Figure,
    FiledAccounts,
    Filing,
    FiscalPeriod,
    Origin,
)
from modules.portfolio.entities.corporate_action import PriceJump
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.economy import EconomyBook
from modules.portfolio.entities.fund_contents import ContentsBook
from modules.portfolio.entities.idea import (
    Abroad,
    Announcement,
    Argument,
    Candidate,
    Doubt,
    Idea,
    IdeaBook,
    Listing,
    Market,
    Region,
    SearchSteps,
    Theme,
    TrackedIdea,
    TradedPrice,
)
from modules.portfolio.entities.index_fund import IndexFundBook
from modules.portfolio.entities.listed_company import ListedCompany
from modules.portfolio.entities.news import NewsBook
from modules.portfolio.entities.official_filing import OfficialFiling
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.statement import StatementHistory, StatementKind
from modules.portfolio.entities.trend import TrendBook
from modules.portfolio.entities.young_company import YoungBook
from modules.portfolio.use_cases.prepare_statements import prepare_history
from scripts.market_data.datasets import (
    ECONOMY,
    EXCHANGE_RATES,
    FUND_CONTENTS,
    HISTORIES,
    IDEAS,
    INDEX_FUNDS,
    NEWS,
    TRENDS,
    YOUNG_COMPANIES,
)
from scripts.market_data.manifest import stage, write_manifest
from scripts.market_data.publish import write_json
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sources import SOURCES
from tests._companies import write_companies
from tests._statements import TODAY, filed_quarters

LAST_DAY = date(2026, 12, 24)
FILING = "https://www.sec.gov/Archives/edgar/data/1/000000000126000001-index.htm"
APPLE, MICROSOFT, NVIDIA = "US0378331005", "US5949181045", "US67066G1040"
FRENCH_DOCUMENT = "https://fr.ftp.opendatasoft.com/datadila/INFOFI/rapport-2026.pdf"
_MILLION = 1e6
# Ce que les idées des éditions d'avant ne disaient pas, avec la valeur lue à la place.
NEW_FIELDS: dict[str, Any] = {"is_from_profit": False} | dict.fromkeys(
    (
        "traded_a_day",
        "year_change",
        "next_accounts_expected",
        "net_margin",
        "free_cash_flow",
        "cash_yield",
        "twelve_months_end",
        "needed_growth",
        "unusual_cash",
        "actual_growth",
        "actual_years",
        "forecast",
        "market_change",
        "neighbours",
        "events",
    )
)
# Ventes des neuf derniers trimestres, en millions : +60 % sur un an, contre +50 % juste avant.
_SALES = (160, 150, 140, 130, 100, 100, 100, 100, 80)
_STEADY = {
    "operating_cash_flow": 20 * _MILLION,
    "diluted_shares": 10 * _MILLION,
    "assets": 1_000 * _MILLION,
    "goodwill": 50 * _MILLION,
}
_HALF_ENDS = (
    date(2026, 6, 30),
    date(2025, 12, 31),
    date(2025, 6, 30),
    date(2024, 12, 31),
    date(2024, 6, 30),
)
# Ventes des cinq derniers semestres, en millions : +60 % sur un an, contre +45 % juste avant.
_HALF_SALES = (320, 290, 200, 200, 160)
_STEADY_ABROAD = {
    Figure.OPERATING_CASH_FLOW: 40 * _MILLION,
    Figure.SHARES_OUTSTANDING: 10 * _MILLION,
    Figure.ASSETS: 1_000 * _MILLION,
    Figure.ACQUISITIONS: 0.0,
}


def quarters(
    now: Mapping[str, float | None] | None = None,
    year_ago: Mapping[str, float | None] | None = None,
    sales: Sequence[float] = _SALES,
    just_before: Mapping[str, float | None] | None = None,
) -> StatementHistory:
    """Comptes sans défaut, avec des chiffres changés ce trimestre, un an plus tôt, ou juste avant
    celui d'il y a un an."""
    rows: list[dict[str, float]] = []
    for rank, amount in enumerate(sales):
        revenue = amount * _MILLION
        changes = {0: now, 4: year_ago, 5: just_before}.get(rank) or {}
        figures = {**_STEADY, "revenue": revenue, "operating_profit": revenue * 0.2, **changes}
        rows.append({name: value for name, value in figures.items() if value is not None})
    return prepare_history(None, filed_quarters(*rows), TODAY)


def half_years(
    now: Mapping[Figure, float | None] | None = None,
    before: Mapping[Figure, float | None] | None = None,
    year_ago: Mapping[Figure, float | None] | None = None,
    sales: Sequence[float] = _HALF_SALES,
    currency: str = "EUR",
    filing: Filing | None = None,
) -> StatementHistory:
    """Comptes sans défaut d'une société connue par semestre, sauf pour ce qui est changé."""
    periods = []
    for rank, (end, amount) in enumerate(zip(_HALF_ENDS, sales, strict=False)):
        revenue = amount * _MILLION
        profits = {Figure.OPERATING_PROFIT: revenue * 0.2, Figure.PRETAX_INCOME: revenue * 0.18}
        changes = {0: now, 1: before, 2: year_ago}.get(rank) or {}
        known = {Figure.REVENUE: revenue, **profits, **_STEADY_ABROAD, **changes}
        figures = {figure: value for figure, value in known.items() if value is not None}
        start = date(end.year, 1 if end.month == 6 else 7, 1)
        periods.append(FiscalPeriod(start, end, figures, {name: Origin(name) for name in figures}))
    accounts = CompanyAccounts(currency, tuple(periods), "sparcero")
    filed = FiledAccounts(accounts, filing or Filing(TODAY, ""))
    return prepare_history(None, filed, TODAY, StatementKind.HALF_YEAR)


@cache
def prices(seed: int = 1, last: float = 60.0, days: int = 380) -> Mapping[date, TradedPrice]:
    """Un cours par jour ouvré : stable à 100, puis en baisse depuis le 1er octobre."""
    # Le même hasard à chaque essai, propre à chaque société.
    noise = random.Random(seed)  # noqa: S311
    start = date(2026, 10, 1)
    found = {}
    for back in range(days, -1, -1):
        day = LAST_DAY - timedelta(back)
        if day.weekday() >= 5:
            continue
        share = max(0, (day - start).days) / (LAST_DAY - start).days
        close = 100 * (last / 100) ** share * math.exp(noise.gauss(0, 0.015) * (1 - share))
        found[day] = TradedPrice(close, 5_000.0)
    return found


def filed(day: date, *items: str, form: str = "8-K") -> OfficialFiling:
    """Une déclaration à la SEC."""
    return OfficialFiling(day, form, items, FILING)


def candidate(company: str = "1", seed: int = 1, **changes: object) -> Candidate:
    """Société qui passe le tri, sauf pour ce qui est changé."""
    base = Candidate(
        company,
        f"Company {company}",
        "3674",
        quarters(),
        (Listing(f"T{company}", APPLE, prices(seed)),),
        (Announcement(date(2026, 11, 4), "Third quarter results", FILING),),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def foreign(company: str = "1", seed: int = 1, **changes: object) -> Candidate:
    """Société allemande qui passe le tri, sauf pour ce qui est changé."""
    abroad = Abroad(Region.EUROPE, "Germany", "Machinery", Theme.INDUSTRY)
    base = candidate(company, seed, sic="", history=half_years(), announcements=(), abroad=abroad)
    return replace(base, **changes)  # type: ignore[arg-type]


def listing(
    isin: str = APPLE, seed: int = 1, last: float = 60.0, jumps: tuple[PriceJump, ...] = ()
) -> Listing:
    """Titre coté, avec ses cours."""
    return Listing("ABC", isin, prices(seed, last), jumps)


def idea(company: str = "1", **changes: object) -> Idea:
    """Idée complète, telle que le tri la donne."""
    base = Idea(
        company=company,
        name="Company Inc.",
        ticker="ABC",
        isin=APPLE,
        market=Market.AMERICAN,
        region=Region.UNITED_STATES,
        country="",
        theme=Theme.ELECTRONICS,
        period_end=date(2026, 9, 30),
        accounts_day=date(2026, 11, 5),
        accounts_source=FILING,
        announcement_day=date(2026, 11, 4),
        announcement_source=FILING,
        currency="USD",
        revenue=160 * _MILLION,
        growth=0.6,
        growth_before=0.5,
        margin=0.2,
        margin_before=0.18,
        backlog_growth=None,
        guidance_raised=False,
        price_day=LAST_DAY,
        price=60.0,
        high_day=date(2026, 9, 30),
        high=100.0,
        arguments=(Argument(Doubt.WHOLE_SECTOR, -0.35), Argument(Doubt.UNKNOWN_CAUSE)),
        next_accounts_by=date(2027, 3, 30),
        traded_a_day=5_000.0,
        year_change=0.2,
        next_accounts_expected=date(2027, 2, 4),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def foreign_idea(company: str = "1", **changes: object) -> Idea:
    """Idée hors des États-Unis, sans document officiel connu, telle que le tri la donne."""
    base = idea(
        company,
        market=Market.WORLD,
        region=Region.EUROPE,
        country="Germany",
        theme=Theme.INDUSTRY,
        period_end=date(2026, 6, 30),
        accounts_day=None,
        accounts_source="",
        announcement_day=None,
        announcement_source="",
        currency="EUR",
        arguments=(Argument(Doubt.MAYBE_BOUGHT), Argument(Doubt.UNREAD_NEWS)),
        next_accounts_expected=None,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def proven_idea(company: str = "1", **changes: object) -> Idea:
    """Idée hors des États-Unis qui a de quoi être montrée : un document, et un vrai argument."""
    proofs = {
        "accounts_day": date(2026, 9, 15),
        "accounts_source": FRENCH_DOCUMENT,
        "arguments": (Argument(Doubt.WHOLE_SECTOR, -0.35), Argument(Doubt.UNREAD_NEWS)),
    }
    return foreign_idea(company, **(proofs | changes))


def tracked(company: str = "1", **changes: object) -> TrackedIdea:
    """Idée suivie depuis un mois."""
    base = TrackedIdea(
        company=company,
        name="Company Inc.",
        ticker="ABC",
        isin=APPLE,
        found_on=date(2026, 11, 26),
        period_end=date(2026, 9, 30),
        growth=0.6,
        among_first=True,
        price_day=date(2026, 11, 25),
        price=70.0,
        measured_on=LAST_DAY,
        gain=-0.1,
        fund_gain=0.02,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def book(**changes: object) -> IdeaBook:
    """Bilan avec une idée du jour et une idée suivie."""
    base = IdeaBook(
        searched_on=TODAY,
        prices_until=LAST_DAY,
        steps={Market.AMERICAN: SearchSteps(1_005, 263, 98)},
        ideas=(idea(),),
        tracked=(tracked(),),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def first_version(content: IdeaBook) -> dict[str, Any]:
    """Le même bilan, écrit comme avant la recherche hors des États-Unis."""
    new = write_books({Currency.EURO: content})["books"][Currency.EURO]
    old = new | {"version": 1, "steps": new["steps"]["american"]}
    del old["bets"]
    for key in ("ideas", "tracked"):
        old[key] = [
            {name.replace("period_end", "quarter_end"): value for name, value in row.items()}
            for row in new[key]
        ]
    for row in old["tracked"]:
        del row["least_growth"]
    for row in old["ideas"]:
        for name in ("market", "region", "country", "theme", *NEW_FIELDS):
            del row[name]
        row["sic"] = "3674"
    return old


def edition(
    directory: Path,
    content: IdeaBook,
    generation: str = "20261226T041755Z",
    in_dollars: IdeaBook | None = None,
    trends: Mapping[Currency, TrendBook] | None = None,
    news: NewsBook | None = None,
    economy: EconomyBook | None = None,
    prices: HistoryBook | None = None,
    rates: Mapping[date, Mapping[str, float]] | None = None,
    companies: Iterable[ListedCompany] | None = None,
    young: YoungBook | None = None,
    contents: ContentsBook | None = None,
    funds: IndexFundBook | None = None,
    stopped_on: date | None = None,
) -> Path:
    """Prépare une édition comme la tâche de nuit : le manifeste et les fichiers qu'il cite."""
    books = {Currency.EURO: content}
    if in_dollars is not None:
        books[Currency.DOLLAR] = in_dollars
    prepared, staged = directory / "prepared", directory / generation
    prepared.mkdir(parents=True, exist_ok=True)
    write_json(prepared / IDEAS.file_name(), write_books(books, stopped_on))
    if trends is not None:
        write_json(prepared / TRENDS.file_name(), write_trends(trends))
    if news is not None:
        write_json(prepared / NEWS.file_name(), write_news(news))
    if economy is not None:
        write_json(prepared / ECONOMY.file_name(), write_economy(economy))
    if prices is not None:
        write_json(prepared / HISTORIES.file_name(), write_histories(prices))
    if rates is not None:
        write_json(prepared / EXCHANGE_RATES.file_name(), write_rates(rates))
    if companies is not None:
        write_companies(prepared, companies)
    if young is not None:
        write_json(prepared / YOUNG_COMPANIES.file_name(), write_young(young))
    if contents is not None:
        write_json(prepared / FUND_CONTENTS.file_name(), write_contents(contents))
    if funds is not None:
        write_json(prepared / INDEX_FUNDS.file_name(), write_index_funds(funds))
    reports = {source.name: SourceReport() for source in SOURCES}
    datasets = stage(prepared, staged, generation, reports, None)
    write_manifest(staged, generation, datasets, reports, None, {})
    return staged
