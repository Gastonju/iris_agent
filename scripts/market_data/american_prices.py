"""Prix de référence des actions américaines, tirés de fichiers publics de la SEC.

La SEC publie deux fois par mois les actions vendues mais pas livrées à temps (« fails to
deliver »), avec un prix. Elle prévient : ce prix peut différer des cours de clôture d'autres
sources, et n'est pas garanti. Une action sans titre non livré n'y figure pas ce jour-là. Ce
n'est donc pas un historique de cours, mais de quoi suivre une tendance et repérer une
division, avec deux à quatre semaines de retard. Un jour absent n'est jamais deviné.
"""

from __future__ import annotations

import logging
import math
import re
import zipfile
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import IO

from modules.portfolio.entities.isin import isin_from_national_code
from modules.portfolio.entities.quote import ShareKind
from scripts.market_data.american_share_kinds import share_kind
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sec import HOST, MAX_LIST_BYTES
from scripts.market_data.web import DAMAGED_ARCHIVE, DownloadError, download

logger = logging.getLogger(__name__)

_PAGE_URL = f"https://{HOST}/data-research/sec-markets-data/fails-deliver-data"
# Les fichiers changent parfois de dossier : leur adresse se lit sur la page, elle ne se devine pas.
_LINK = re.compile(r'href="(/files/[\w/.-]*cnsfails(\d{4})(\d\d)([ab])\w*\.zip)"')
_MAX_DOWNLOAD_BYTES = 50_000_000
_MAX_FILE_BYTES = 200_000_000
# La SEC annonce au plus un mi-mois d'attente ; au-delà de ce délai, il manque vraiment.
_LATE_DAYS = 35
_COLUMNS = 6
_FIRST_HALF_DAYS = 15
_MONDAY = 0
# Les sociétés d'autres pays ont un code qui commence par une lettre : leur ISIN est ailleurs, dans
# la liste que lit `world_companies`.
_NATIONAL_CODE = re.compile(r"[0-9][0-9A-Z]{8}")
_COUNTRIES = ("US", "CA")
_OCTOBER, _NOVEMBER = 10, 11


@dataclass(frozen=True)
class ReferencePrice:
    """Prix que la SEC joint aux titres non livrés, en dollars, sans correction de division.

    `day` est la séance à laquelle ce prix se rapporte, la veille de la livraison manquée.
    """

    ticker: str
    day: date
    price: float


@dataclass(frozen=True)
class AmericanPrices:
    """Ce que les fichiers de la SEC apprennent sur les actions américaines.

    Attributes:
        by_half: Prix de référence de chaque moitié de mois.
        tickers: Code en bourse de chaque code ISIN possible. Le fichier ne dit pas si une
            société est américaine ou canadienne : les deux codes y sont, un seul existe.
        kinds: Ce qu'est chaque titre, par code en bourse, et le dernier jour où il a été vu.
        without_isin: Codes en bourse des titres d'un autre pays : rien ici ne donne leur ISIN.
    """

    by_half: dict[str, list[ReferencePrice]]
    tickers: dict[str, str]
    kinds: dict[str, tuple[ShareKind, date]]
    without_isin: frozenset[str]


@dataclass(frozen=True)
class HalfMonth:
    """Moitié de mois couverte par un fichier de la SEC : `a` jusqu'au 15, `b` ensuite."""

    year: int
    month: int
    half: str

    @property
    def label(self) -> str:
        """Nom lisible, dont l'ordre alphabétique est l'ordre du temps."""
        return f"{self.year}-{self.month:02d}{self.half}"

    @property
    def end(self) -> date:
        """Dernier jour couvert."""
        if self.half == "a":
            return date(self.year, self.month, _FIRST_HALF_DAYS)
        return (date(self.year, self.month, 1) + timedelta(31)).replace(day=1) - timedelta(1)


@dataclass(frozen=True, slots=True)
class PriceRow:
    """Ligne d'un fichier : `day` est le jour de livraison, pas celui du cours."""

    day: date
    national_code: str
    code: str
    description: str
    price: float


def download_prices(
    contact: str, since: date, today: date, tickers: Collection[str], report: SourceReport
) -> AmericanPrices:
    """Lit les prix de chaque moitié de mois déjà publiée.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        since: Premier jour voulu.
        today: Date du jour.
        tickers: Codes des sociétés cotées, tels que la SEC les écrit dans sa liste.
        report: Compte rendu à remplir : une moitié de mois attendue qui manque y est notée.

    Raises:
        DownloadError: La page des fichiers ne répond pas.
        ValueError: Elle ne cite plus aucun fichier.
    """
    links = _read_links(contact)
    codes = _codes_in_files(tickers)
    prices: dict[str, list[ReferencePrice]] = {}
    isins: dict[str, str] = {}
    titles: dict[str, PriceRow] = {}
    sessions = ambiguous = 0
    previous: list[date] = []
    for half in _halves(since - timedelta(_FIRST_HALF_DAYS), today):
        try:
            url = f"https://{HOST}{links[half.label]}"
            with download(url, HOST, _MAX_DOWNLOAD_BYTES, contact) as archive:
                rows = read_rows(archive)
        except (KeyError, DownloadError, ValueError) as error:
            previous = []
            if (today - half.end).days > _LATE_DAYS:
                logger.error("Prix de référence de %s absents : %s", half.label, error)
                report.miss(f"moitié de mois {half.label} absente")
            continue
        for row in rows:
            if row.code not in codes:
                continue
            ticker = codes[row.code]
            if ticker not in titles or row.day >= titles[ticker].day:
                titles[ticker] = row
            if _NATIONAL_CODE.fullmatch(row.national_code):
                for country in _COUNTRIES:
                    isins[isin_from_national_code(country, row.national_code)] = ticker
        settled = sorted({row.day for row in rows})
        # Sans la moitié d'avant, le jour du premier cours est inconnu : elle ne sert qu'à ça.
        if previous:
            closing_days = find_closing_days([previous[-1], *settled])
            prices[half.label], doubtful = _one_price_a_day(
                ReferencePrice(codes[row.code], closing_days[row.day], row.price)
                for row in rows
                if row.code in codes
            )
            ambiguous += doubtful
            sessions += len(settled)
        previous = settled
    found = [price for half_prices in prices.values() for price in half_prices]
    expected = len(set(tickers))
    possible = sessions * expected
    report.measure(
        securities_expected=expected,
        securities_observed=len({price.ticker for price in found}),
        halves_read=len(prices),
        sessions=sessions,
        security_sessions_observed=len(found),
        security_sessions_possible=possible,
        security_sessions_ambiguous=ambiguous,
        # Sur tous les titres attendus, y compris ceux qui n'ont jamais de prix.
        coverage_of_expected_universe=round(len(found) / max(1, possible), 3),
        last_day=max((price.day.isoformat() for price in found), default=""),
    )
    kinds = {
        ticker: (share_kind(row.national_code, row.description), row.day)
        for ticker, row in titles.items()
    }
    abroad = frozenset(t for t, row in titles.items() if row.national_code[:1].isalpha())
    return AmericanPrices(prices, isins, kinds, abroad)


def latest_national_codes(contact: str, tickers: Collection[str]) -> dict[str, str]:
    """Numéro CUSIP des titres vus dans le dernier fichier, pour les reconnaître ailleurs.

    Ces numéros appartiennent à une société qui les vend : ils ne sont jamais publiés.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        tickers: Codes en bourse voulus.

    Returns:
        Le code en bourse de chaque numéro.

    Raises:
        DownloadError: La SEC ne répond pas.
        ValueError: Un de ses fichiers n'a pas la forme attendue.
    """
    links, codes = _read_links(contact), _codes_in_files(tickers)
    url = f"https://{HOST}{links[max(links)]}"
    with download(url, HOST, _MAX_DOWNLOAD_BYTES, contact) as archive:
        # Du plus ancien au plus récent : après une fusion, le nouveau titre garde le code.
        rows = sorted(read_rows(archive), key=lambda row: row.day)
    latest = {codes[row.code]: row.national_code for row in rows if row.code in codes}
    return {national: ticker for ticker, national in latest.items()}


def _read_links(contact: str) -> dict[str, str]:
    """Adresse du fichier de chaque moitié de mois."""
    page = download(_PAGE_URL, HOST, MAX_LIST_BYTES, contact).read().decode("utf-8", "replace")
    links = {f"{year}-{month}{half}": path for path, year, month, half in _LINK.findall(page)}
    if not links:
        raise ValueError("page des prix de la SEC illisible")
    return links


def _one_price_a_day(prices: Iterable[ReferencePrice]) -> tuple[list[ReferencePrice], int]:
    """Un prix par titre et par séance, et le nombre de séances laissées de côté.

    Le jour d'une division, l'ancien et le nouveau titre portent le même code, chacun avec son
    prix. Rien ne dit lequel est le bon : ce jour-là n'a pas de prix.
    """
    seen: dict[tuple[str, date], set[float]] = defaultdict(set)
    for price in prices:
        seen[price.ticker, price.day].add(price.price)
    sure = [
        ReferencePrice(ticker, day, found.pop())
        for (ticker, day), found in seen.items()
        if len(found) == 1
    ]
    return sure, len(seen) - len(sure)


def _codes_in_files(tickers: Collection[str]) -> dict[str, str]:
    """Code écrit dans les fichiers de prix, vers celui de la liste : BRKB vers BRK-B."""
    codes = {ticker: ticker for ticker in tickers}
    for ticker in tickers:
        codes.setdefault(ticker.replace("-", ""), ticker)
    return codes


def _halves(since: date, today: date) -> Iterator[HalfMonth]:
    first = since.replace(day=1)
    while first <= today:
        for name in "ab":
            half = HalfMonth(first.year, first.month, name)
            if since <= half.end < today:
                yield half
        first = (first + timedelta(31)).replace(day=1)


def read_rows(archive: IO[bytes]) -> list[PriceRow]:
    """Lit les lignes utilisables d'un fichier de la SEC.

    Args:
        archive: Fichier zip d'une moitié de mois.

    Raises:
        ValueError: Ce n'est pas le fichier attendu.
    """
    try:
        with zipfile.ZipFile(archive) as files:
            inside = files.infolist()
            if len(inside) != 1 or inside[0].file_size > _MAX_FILE_BYTES:
                raise ValueError("contenu inattendu")
            text = files.read(inside[0]).decode("latin-1")
    except DAMAGED_ARCHIVE as error:
        raise ValueError("archive abîmée") from error
    header, _, body = text.partition("\n")
    names = header.strip().split("|")
    if len(names) != _COLUMNS or (names[0], names[2], names[5]) != (
        "SETTLEMENT DATE",
        "SYMBOL",
        "PRICE",
    ):
        raise ValueError("colonnes inattendues")
    return [row for line in body.splitlines() if (row := _read_row(line))]


def _read_row(line: str) -> PriceRow | None:
    columns = line.split("|")
    if len(columns) != _COLUMNS:
        return None
    try:
        day = datetime.strptime(columns[0], "%Y%m%d").date()
        price = float(columns[5])
    except ValueError:  # Un point remplace le prix quand il est inconnu.
        return None
    if not math.isfinite(price) or price <= 0:
        return None
    return PriceRow(day, columns[1], columns[2], columns[4], price)


def find_closing_days(settled: list[date]) -> dict[date, date]:
    """Jour de bourse du prix écrit en face de chaque jour de livraison.

    Le fichier donne le prix de la veille. Les livraisons suivent les jours de bourse, sauf
    deux jours par an où la bourse est ouverte et les banques fermées.

    Args:
        settled: Jours de livraison, du plus ancien au plus récent. Le premier n'a pas de réponse.
    """
    days = {}
    for before, day in zip(settled, settled[1:], strict=False):
        between = (day - timedelta(back) for back in range(1, (day - before).days))
        days[day] = next(filter(_only_banks_closed, between), before)
    return days


def _only_banks_closed(day: date) -> bool:
    """Columbus Day (2e lundi d'octobre) et Veterans Day (11 novembre, ou le lundi 12)."""
    if day.month == _OCTOBER:
        return day.weekday() == _MONDAY and 8 <= day.day <= 14
    return day.month == _NOVEMBER and (
        (day.day == 11 and day.weekday() < 5) or (day.day == 12 and day.weekday() == _MONDAY)
    )
