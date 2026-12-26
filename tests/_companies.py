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
from modules.portfolio.adapters.published_groups import group_of, write_member
from modules.portfolio.adapters.published_quotes import FRENCH_GROUP, write_directory
from modules.portfolio.company_sheets import CompanySheets
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.daily_price import PriceKind
from modules.portfolio.entities.listed_company import ListedCompany
from modules.portfolio.entities.quote import Quote
from scripts.market_data.datasets import COMPANY_DIRECTORY, COMPANY_GROUPS, FRENCH_ACCOUNTS
from scripts.market_data.manifest import stage, write_manifest
from scripts.market_data.publish import write_json
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sources import SOURCES
from shared.web_file import WebFile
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


class CompanyBench:
    """Les fiches, devant un site en mémoire. Les travaux lents attendent `work()`."""

    def __init__(self, folder: Path) -> None:
        self.files: dict[str, bytes] = {}
        self.asked: list[str] = []
        self.waiting: list[Callable[[], None]] = []
        self.today = TODAY
        self.changes = 0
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

    def _download(self, address: str, max_bytes: int) -> WebFile | None:
        name = address.rpartition("/")[2]
        self.asked.append(name)
        data = self.files.get(name)
        return None if data is None or len(data) > max_bytes else WebFile(address, data)

    def _count(self) -> None:
        self.changes += 1
