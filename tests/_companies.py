"""Sociétés d'essai pour les fiches : de vrais comptes publics, et des cours inventés.

Les comptes sont ceux de `_reference_reports`. Les cours en euros sont ronds et faux : ceux des
bourses ne se republient pas.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from modules.portfolio.adapters.company_feed import CompanyFeed
from modules.portfolio.adapters.holdings_feeds import HoldingsFeeds, Market
from modules.portfolio.adapters.published_groups import group_of, write_member
from modules.portfolio.adapters.published_holders import write_holders
from modules.portfolio.adapters.published_insiders import write_insiders
from modules.portfolio.adapters.published_quotes import FRENCH_GROUP, write_directory
from modules.portfolio.adapters.shared_feeds import Edition
from modules.portfolio.company_sheets import CompanySheets
from modules.portfolio.entities.big_holder import (
    BigHolder,
    CompanyHolders,
    HolderBook,
    HolderMoves,
)
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.daily_price import PriceKind
from modules.portfolio.entities.insider_trade import (
    FollowedInsiders,
    InsiderBook,
    InsiderTrade,
    TradeKind,
)
from modules.portfolio.entities.listed_company import ListedCompany
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.quote import Quote
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.market_prices import MarketPrices
from scripts.market_data.datasets import (
    BIG_HOLDERS,
    COMPANY_DIRECTORY,
    COMPANY_GROUPS,
    FRENCH_ACCOUNTS,
    INSIDERS,
)
from scripts.market_data.manifest import stage, write_manifest
from scripts.market_data.publish import write_json
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sources import SOURCES
from shared.web_file import WebFile
from tests._holdings import WORLD, price_book, rate_book
from tests._reference_reports import reference_entries
from tests._statements import TODAY

APPLE, MICROSOFT, JPMORGAN, FIGMA = "320193", "789019", "19617", "1579878"
APPLE_ISIN, MICROSOFT_ISIN = "US0378331005", "US5949181045"
JPMORGAN_ISIN, FIGMA_ISIN = "US46625H1005", "US3168411052"
TOTAL, LOREAL = "FR0000120271", "FR0000120321"
QUOTED_ON = date(2026, 12, 23)
_CURRENCIES = tuple(currency for currency in Currency if currency is not Currency.EURO)
# Un euro vaut 1,25 unité de chaque devise le jour des cours, et 1,20 la veille.
RATES = {
    date(2026, 12, 22): dict.fromkeys(_CURRENCIES, 1.2),
    QUOTED_ON: dict.fromkeys(_CURRENCIES, 1.25),
}


def quote(price: str, day: date = QUOTED_ON, **changes: Any) -> Quote:
    """Un cours en euros."""
    details = {"jumps": (), "one_share": True, "source": "sparcero_prices"} | changes
    return Quote(Decimal(price), Currency.EURO, day, PriceKind.DELAYED_CLOSE, **details)


def american(company: str, isin: str, price: str = "100") -> ListedCompany:
    """Une société américaine dont on a les comptes."""
    group = group_of(reference_entries()[company]["industry"])
    return ListedCompany(company, group, {isin: quote(price)})


def french(isin: str, price: str = "50") -> ListedCompany:
    """Une société française dont on a les comptes."""
    known = quote(price, jumps=None, source="euronext_prices")
    return ListedCompany(isin, FRENCH_GROUP, {isin: known})


COMPANIES = (
    american(APPLE, APPLE_ISIN, "300"),
    american(MICROSOFT, MICROSOFT_ISIN, "400"),
    american(FIGMA, FIGMA_ISIN, "20"),
    american(JPMORGAN, JPMORGAN_ISIN, "250"),
    french(TOTAL),
    french(LOREAL, "350"),
)


def insider_book() -> InsiderBook:
    """Apple : deux achats, dont un même homme deux fois, et une vente prévue d'avance."""
    buy, sell = TradeKind.BUY, TradeKind.SELL
    apple = (
        InsiderTrade(date(2026, 9, 1), buy, "00000009", 900_000_000, False),  # Avant la période.
        InsiderTrade(date(2026, 11, 3), buy, "0000000a", 40_000, False),
        InsiderTrade(date(2026, 11, 9), buy, "0000000a", 60_000, False),
        InsiderTrade(date(2026, 11, 9), buy, "0000000b", 1_300_000, False),
        InsiderTrade(date(2026, 12, 1), sell, "0000000c", 30_000_000, True),
        InsiderTrade(date(2026, 12, 2), sell, "0000000c", 10_000_000, False),
    )
    since = date(2026, 10, 1)
    return InsiderBook(
        QUOTED_ON,
        {
            APPLE: FollowedInsiders(since, True, apple),
            MICROSOFT: FollowedInsiders(since, True, ()),
            JPMORGAN: FollowedInsiders(since, False, ()),
        },
    )


def holder_book() -> HolderBook:
    """Apple et Figma : la seconde vient d'arriver en bourse, rien n'est donc comparé."""
    largest = (BigHolder("BLACKROCK, INC.", 385_000_000_000), BigHolder("<b>Petit</b>", 2_000_000))
    return HolderBook(
        read_on=date(2026, 12, 20),
        filed_until=date(2026, 11, 30),
        day=date(2026, 9, 30),
        before=date(2026, 6, 30),
        companies={
            APPLE: CompanyHolders(6161, 3_153_000_000_000, largest, HolderMoves(2521, 3284, -0.02)),
            FIGMA: CompanyHolders(12, 90_000_000, largest[1:], None),
        },
    )


def group_files(companies: Iterable[ListedCompany]) -> dict[str, dict[str, Any]]:
    """Comptes de ces sociétés, rangés par métier."""
    found: dict[str, dict[str, Any]] = defaultdict(dict)
    for known in companies:
        row = reference_entries()[known.company]
        found[known.group][known.company] = (
            row["entry"]
            if known.group == FRENCH_GROUP
            else write_member(row["industry"], row["entry"], None)
        )
    return dict(found)


def write_companies(
    prepared: Path,
    companies: Iterable[ListedCompany] = COMPANIES,
    rates: Mapping[date, Mapping[str, float]] = RATES,
) -> None:
    """Écrit le répertoire et les comptes, comme la tâche de nuit."""
    known = tuple(companies)
    for group, content in group_files(known).items():
        family = FRENCH_ACCOUNTS if group == FRENCH_GROUP else COMPANY_GROUPS
        part = "" if group == FRENCH_GROUP else group
        write_json(prepared / family.file_name(part), content)
    write_json(prepared / COMPANY_DIRECTORY.file_name(), write_directory(known, rates))
    write_json(prepared / INSIDERS.file_name(), write_insiders(insider_book()))
    write_json(prepared / BIG_HOLDERS.file_name(), write_holders(holder_book()))


def companies_edition(
    directory: Path,
    companies: Iterable[ListedCompany] = COMPANIES,
    generation: str = "20261226T041755Z",
) -> dict[str, bytes]:
    """Fichiers en ligne : le manifeste, le répertoire et les comptes."""
    prepared, staged = directory / "prepared", directory / generation
    prepared.mkdir(parents=True, exist_ok=True)
    write_companies(prepared, companies)
    reports = {source.name: SourceReport() for source in SOURCES}
    datasets = stage(prepared, staged, generation, reports, None)
    write_manifest(staged, generation, datasets, reports, None, {})
    return {path.name: path.read_bytes() for path in staged.iterdir()}


class _Prices(HoldingsFeeds):
    """Des cours en mémoire : ceux d'Apple tombent de moitié, puis remontent un peu."""

    def __init__(self, book: HistoryBook, rates: RateBook) -> None:
        self._found = Market(Edition(book, ("Cours d'essai",)), Edition(rates, ()))

    def saved(self, today: date) -> None:
        del today

    def refresh(self, today: date) -> Market:
        del today
        return self._found


def market_feeds() -> HoldingsFeeds:
    """Une année de cours d'Apple et du fonds Monde."""
    closes = {
        APPLE_ISIN: [360.0] * 30 + [400.0] * 10 + [200.0] * 23 + [300.0],
        WORLD: [100.0] * 64,
    }
    return _Prices(price_book(closes), rate_book(USD=1.25))


class CompanyBench:
    """Les fiches, devant un site en mémoire. Les travaux lents attendent `work()`."""

    def __init__(self, folder: Path) -> None:
        self.files: dict[str, bytes] = {}
        self.asked: list[str] = []
        self.waiting: list[Callable[[], None]] = []
        self.today = TODAY
        self.changes = 0
        self.currency = Currency.EURO
        self._folder = folder
        self.sheets = self.restart()

    def restart(self) -> CompanySheets:
        """Relance Iris, avec les copies déjà sur le PC."""
        feed = CompanyFeed(self._folder / "pc", self._download)
        self.sheets = CompanySheets(feed, run=self.waiting.append, today=lambda: self.today)
        self.sheets.changed.connect(self._count)
        return self.sheets

    def publish(self, companies: Iterable[ListedCompany] = COMPANIES) -> None:
        """Met une édition en ligne."""
        self.files = companies_edition(self._folder / "robot", companies)

    def work(self) -> None:
        """Fait tous les travaux lents."""
        while self.waiting:
            self.waiting.pop(0)()

    def opened(self) -> CompanySheets:
        """Les fiches, une fois le répertoire arrivé."""
        self.publish()
        self.sheets.open()
        self.work()
        return self.sheets

    def give_prices(self) -> None:
        """Branche les cours d'une année (voir `market_feeds`). Ils arrivent à `work()`."""
        self.prices = MarketPrices(market_feeds(), self.waiting.append, lambda: self.today)
        self.sheets.use_market(self.prices, lambda: (self.currency, None))

    def _download(self, address: str, max_bytes: int) -> WebFile | None:
        name = address.rpartition("/")[2]
        self.asked.append(name)
        data = self.files.get(name)
        return None if data is None or len(data) > max_bytes else WebFile(address, data)

    def _count(self) -> None:
        self.changes += 1
