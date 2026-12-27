"""Grands gérants de fonds qui détiennent chaque société, d'après leurs listes (formulaire 13F).

Un gérant qui place plus de 100 millions de dollars en actions cotées aux États-Unis en donne la
liste à la SEC, au plus tard 45 jours après chaque trimestre. La SEC réunit toutes ces listes dans
un fichier : Iris lit les deux derniers, une fois par trimestre, et une fois par mois pour les
sociétés arrivées depuis.

Chaque action y est désignée par son numéro CUSIP, qui appartient à une société qui vend ces
numéros. Il sert ici à reconnaître l'action, et n'est jamais publié.
"""

from __future__ import annotations

import csv
import io
import logging
import re
import zipfile
import zlib
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from operator import itemgetter
from pathlib import Path
from typing import IO

from modules.portfolio.adapters.published_holders import read_holders, write_holders
from modules.portfolio.adapters.published_quotes import FRENCH_GROUP, read_directory
from modules.portfolio.entities.big_holder import CompanyHolders, HolderBook
from modules.portfolio.use_cases.sum_up_holders import Position, sum_up_holders
from scripts.market_data.american_prices import latest_national_codes
from scripts.market_data.datasets import AMERICAN_ACCOUNTS, BIG_HOLDERS, COMPANY_DIRECTORY
from scripts.market_data.publish import read_json, write_json
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sec import HOST, MAX_LIST_BYTES
from scripts.market_data.web import download

logger = logging.getLogger(__name__)

_PAGE_URL = f"https://{HOST}/data-research/sec-markets-data/form-13f-data-sets"
_LINK = re.compile(
    r'href="(/files/[\w/.-]*form-13f-data-sets/\w+-(\d\d[a-z]{3}\d{4})_form13f\.zip)"'
)
# Une société arrivée dans le répertoire depuis la dernière lecture attend un mois au plus.
_READ_AGAIN = timedelta(days=30)
_MAX_ARCHIVE_BYTES = 400_000_000
_MAX_TABLE_BYTES = 2_000_000_000
_DAMAGED = (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError)
# 8 881 gérants et 2 000 sociétés le 27 décembre 2026.
_FEWEST_LISTS = 4_000
_FEWEST_COMPANIES = 800
_COLUMNS = {
    "COVERPAGE": ("ACCESSION_NUMBER", "AMENDMENTTYPE", "FILINGMANAGER_NAME"),
    "SUBMISSION": ("ACCESSION_NUMBER", "SUBMISSIONTYPE", "CIK", "PERIODOFREPORT", "FILING_DATE"),
    "INFOTABLE": (
        *("ACCESSION_NUMBER", "CUSIP", "VALUE", "SSHPRNAMT", "SSHPRNAMTTYPE", "PUTCALL"),
    ),
}
_NOTHING = Position(0, 0)
_HOLDINGS = "13F-HR"
_ADDITION = "NEW HOLDINGS"
# Les obligations se comptent en capital, et une option n'est pas une action.
_SHARES = "SH"
# Un code ISIN américain ou canadien contient le CUSIP. Pour les autres pays, il faut le chercher.
_CUSIP_INSIDE = ("US", "CA")
_CUSIP = slice(2, 11)
_QUARTER_MONTHS = 3
_LONGEST_NAME = 150


@dataclass(frozen=True, slots=True)
class _Filing:
    """Une liste déposée. `is_addition` : elle complète la précédente au lieu de la remplacer."""

    number: str
    manager: int
    name: str
    day: date
    filed: date
    is_addition: bool


# Par action, puis par gérant.
_Held = Mapping[str, Mapping[int, Position]]


def update_holders(contact: str, directory: Path, today: date, report: SourceReport) -> None:
    """Refait le fichier quand la SEC publie un nouveau trimestre, ou quand il a plus d'un mois.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        directory: Fichiers de cette nuit et des précédentes.
        today: Jour en cours.
        report: Compte rendu à remplir.

    Raises:
        DownloadError: La SEC ne répond pas.
        ValueError: Un de ses fichiers n'a pas la forme attendue, ou un des nôtres manque.
    """
    page = download(_PAGE_URL, HOST, MAX_LIST_BYTES, contact).read().decode("utf-8", "replace")
    links = {_read_day(day): path for path, day in _LINK.findall(page)}
    if len(links) < 2:
        raise ValueError("page des grands gérants de la SEC illisible")
    previous, newest = sorted(links)[-2:]
    path = directory / BIG_HOLDERS.file_name()
    book = _published(path, today)
    if book is None or book.filed_until != newest or today - book.read_on >= _READ_AGAIN:
        codes = _company_codes(contact, directory, today)
        with ExitStack() as opened:
            tables = [
                opened.enter_context(
                    download(f"https://{HOST}{links[day]}", HOST, _MAX_ARCHIVE_BYTES, contact)
                )
                for day in (previous, newest)
            ]
            day, companies = read_archives(tables, codes)
        if not len(companies) >= _FEWEST_COMPANIES or day >= newest:
            raise ValueError(f"grands gérants de {len(companies)} sociétés seulement au {day}")
        book = HolderBook(today, newest, day, _quarter_before(day), companies)
        write_json(path, write_holders(book))
    report.measure(
        companies=len(book.companies),
        day=book.day.isoformat(),
        filed_until=book.filed_until.isoformat(),
        read_on=book.read_on.isoformat(),
    )


def read_archives(
    archives: Sequence[IO[bytes]], codes: Mapping[str, str]
) -> tuple[date, dict[str, CompanyHolders]]:
    """Lit les listes de deux trimestres.

    Args:
        archives: Fichiers de la SEC, le plus récent en dernier.
        codes: Société de chaque numéro CUSIP connu.

    Returns:
        La fin du trimestre décrit, et les gérants de chaque société.

    Raises:
        ValueError: Un fichier est abîmé, ou il y manque trop de listes.
    """
    try:
        with ExitStack() as opened:
            files = [opened.enter_context(zipfile.ZipFile(archive)) for archive in archives]
            filings = [filing for inside in files for filing in _read_filings(inside)]
            day = _described_day(filings)
            now = _in_force(filings, day)
            before = _in_force(filings, _quarter_before(day))
            if min(len(now), len(before)) < _FEWEST_LISTS:
                raise ValueError(f"listes de {min(len(now), len(before))} gérants seulement")
            wanted = {
                filing.number: (is_now, filing.manager)
                for is_now, lists in ((True, now), (False, before))
                for kept in lists.values()
                for filing in kept
            }
            held_now, held_before = _read_positions(files, wanted, codes)
    except _DAMAGED as error:
        raise ValueError("archive des grands gérants abîmée") from error
    names = {manager: kept[-1].name for manager, kept in now.items()}
    both = now.keys() & before.keys()
    companies = {}
    for company, titles in _titles_of(held_now, codes).items():
        pairs = [(held_now[title], held_before.get(title, {})) for title in titles]
        if found := sum_up_holders(pairs, both, names):
            companies[company] = found
    return day, companies


def _published(path: Path, today: date) -> HolderBook | None:
    """Fichier déjà publié, `None` la première fois ou si sa forme a changé depuis."""
    if not path.exists():
        return None
    try:
        return read_holders(read_json(path), today)
    except ValueError as error:
        logger.warning("Grands gérants de la veille illisibles, tout est relu : %s", error)
        return None


def _company_codes(contact: str, directory: Path, today: date) -> dict[str, str]:
    """Société de chaque numéro CUSIP, pour toutes celles du répertoire qui sont à la SEC."""
    listed = read_directory(read_json(directory / COMPANY_DIRECTORY.file_name()), today)
    known = {
        company.company: company.quotes.keys()
        for company in listed.companies.values()
        if company.group != FRENCH_GROUP
    }
    accounts = read_json(directory / AMERICAN_ACCOUNTS.file_name())
    owners = {
        ticker: company
        for company in known
        for ticker in accounts.get(company, {}).get("tickers", ())
    }
    codes = {
        code: owners[ticker] for code, ticker in latest_national_codes(contact, owners).items()
    }
    return codes | {
        isin[_CUSIP]: company
        for company, isins in known.items()
        for isin in isins
        if isin.startswith(_CUSIP_INSIDE)
    }


def _read_filings(files: zipfile.ZipFile) -> Iterator[_Filing]:
    covers = {
        number: (amendment, name) for number, amendment, name in _read_table(files, "COVERPAGE")
    }
    for number, kind, manager, day, filed in _read_table(files, "SUBMISSION"):
        # Les autres disent seulement qu'un autre gérant donne la liste pour eux.
        if kind.startswith(_HOLDINGS) and number in covers:
            amendment, name = covers[number]
            yield _Filing(
                number,
                int(manager),
                " ".join(name.split())[:_LONGEST_NAME],
                _read_day(day.replace("-", "")),
                _read_day(filed.replace("-", "")),
                amendment == _ADDITION,
            )


def _described_day(filings: Iterable[_Filing]) -> date:
    """Trimestre que décrivent presque toutes les listes du dernier fichier."""
    ends = Counter(filing.day for filing in filings)
    most = max(ends.values(), default=0)
    # Deux fichiers couvrent deux trimestres, chacun avec des milliers de listes.
    return max((day for day, count in ends.items() if count > most / 2), default=date.min)


def _quarter_before(day: date) -> date:
    first = day.replace(day=1)
    for _ in range(_QUARTER_MONTHS - 1):
        first = (first - timedelta(days=1)).replace(day=1)
    return first - timedelta(days=1)


def _in_force(filings: Iterable[_Filing], day: date) -> dict[int, list[_Filing]]:
    """Listes de chaque gérant qui comptent pour ce jour : la dernière complète, et ses ajouts."""
    kept: dict[int, list[_Filing]] = {}
    for filing in sorted(filings, key=lambda filing: (filing.filed, filing.number)):
        if filing.day != day:
            continue
        if filing.is_addition:
            kept.setdefault(filing.manager, []).append(filing)
        else:
            kept[filing.manager] = [filing]
    return kept


def _read_positions(
    archives: Iterable[zipfile.ZipFile],
    wanted: Mapping[str, tuple[bool, int]],
    codes: Collection[str],
) -> tuple[_Held, _Held]:
    """Actions de chaque gérant, à chacune des deux dates."""
    held: dict[bool, defaultdict[str, dict[int, Position]]] = {
        is_now: defaultdict(dict) for is_now in (True, False)
    }
    for files in archives:
        for number, cusip, value, shares, unit, option in _read_table(files, "INFOTABLE"):
            place, code = wanted.get(number), cusip.upper()
            if place is None or code not in codes or unit != _SHARES or option:
                continue
            is_now, manager = place
            # Un gérant donne souvent une ligne par fonds qu'il dirige.
            known = held[is_now][code].get(manager, _NOTHING)
            held[is_now][code][manager] = Position(
                known.shares + float(shares or 0), known.value + float(value or 0)
            )
    return held[True], held[False]


def _titles_of(held: _Held, codes: Mapping[str, str]) -> dict[str, list[str]]:
    """Numéros des actions de chaque société : certaines en ont plusieurs sortes."""
    titles: defaultdict[str, list[str]] = defaultdict(list)
    for code in sorted(held):
        titles[codes[code]].append(code)
    return titles


def _read_table(files: zipfile.ZipFile, name: str) -> Iterator[tuple[str, ...]]:
    """Colonnes utiles d'un tableau, dans l'ordre de `_COLUMNS`."""
    member = f"{name}.tsv"
    if member not in files.namelist() or files.getinfo(member).file_size > _MAX_TABLE_BYTES:
        raise ValueError(f"tableau {name} absent ou trop gros")
    with files.open(member) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
        rows = csv.reader(text, delimiter="\t", quoting=csv.QUOTE_NONE)
        titles = next(rows, [])
        if not {*_COLUMNS[name]} <= {*titles}:
            raise ValueError(f"colonnes de {name} inattendues")
        useful = itemgetter(*map(titles.index, _COLUMNS[name]))
        for row in rows:
            if len(row) != len(titles):
                raise ValueError(f"ligne de {name} inattendue")
            yield useful(row)


def _read_day(text: str) -> date:
    return datetime.strptime(text, "%d%b%Y").date()
