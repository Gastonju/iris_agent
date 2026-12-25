"""Cours de clôture des actions américaines, tirés de fichiers publics de la SEC.

La SEC publie deux fois par mois les actions vendues mais pas livrées à temps, avec leur
cours. Presque toutes les sociétés cotées y figurent, mais avec deux à quatre semaines de
retard et des jours manquants : de quoi suivre une tendance, pas connaître le prix du jour.
"""

from __future__ import annotations

import logging
import math
import re
import zipfile
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import IO

from modules.portfolio.entities.isin import isin_from_national_code
from scripts.market_data.sec import HOST, MAX_LIST_BYTES
from scripts.market_data.web import DownloadError, download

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
# Les sociétés d'autres pays ont un code qui commence par une lettre : leur ISIN est ailleurs.
_NATIONAL_CODE = re.compile(r"[0-9][0-9A-Z]{8}")
_COUNTRIES = ("US", "CA")
_OCTOBER, _NOVEMBER = 10, 11


@dataclass(frozen=True)
class TickerPrice:
    """Cours de clôture d'une action américaine, en dollars, sans correction de division."""

    ticker: str
    day: date
    close: float


@dataclass(frozen=True)
class AmericanPrices:
    """Ce que les fichiers de la SEC apprennent sur les actions américaines.

    Attributes:
        by_half: Cours de chaque moitié de mois.
        tickers: Code en bourse de chaque code ISIN possible. Le fichier ne dit pas si une
            société est américaine ou canadienne : les deux codes y sont, un seul existe.
        complete: `False` si une moitié de mois attendue a manqué.
    """

    by_half: dict[str, list[TickerPrice]]
    tickers: dict[str, str]
    complete: bool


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
class _Row:
    """Ligne d'un fichier : `day` est le jour de livraison, pas celui du cours."""

    day: date
    national_code: str
    code: str
    close: float


def download_prices(
    contact: str, since: date, today: date, tickers: Collection[str]
) -> AmericanPrices:
    """Lit les cours de chaque moitié de mois déjà publiée.

    Args:
        contact: Adresse e-mail que la SEC exige de tout programme.
        since: Premier jour voulu.
        today: Date du jour.
        tickers: Codes des sociétés cotées, tels que la SEC les écrit dans sa liste.

    Raises:
        DownloadError: La page des fichiers ne répond pas.
        ValueError: Elle ne cite plus aucun fichier.
    """
    page = download(_PAGE_URL, HOST, MAX_LIST_BYTES, contact).read().decode("utf-8", "replace")
    links = {f"{year}-{month}{half}": path for path, year, month, half in _LINK.findall(page)}
    if not links:
        raise ValueError("page des cours de la SEC illisible")
    codes = _codes_in_files(tickers)
    prices: dict[str, list[TickerPrice]] = {}
    isins: dict[str, str] = {}
    complete = True
    previous: list[date] = []
    for half in _halves(since - timedelta(_FIRST_HALF_DAYS), today):
        try:
            url = f"https://{HOST}{links[half.label]}"
            with download(url, HOST, _MAX_DOWNLOAD_BYTES, contact) as archive:
                rows = _read_rows(archive)
        except (KeyError, DownloadError, ValueError) as error:
            previous = []
            if (today - half.end).days > _LATE_DAYS:
                logger.error("Cours américains de %s absents : %s", half.label, error)
                complete = False
            continue
        for row in rows:
            if row.code in codes and _NATIONAL_CODE.fullmatch(row.national_code):
                for country in _COUNTRIES:
                    isin = isin_from_national_code(country, row.national_code)
                    isins[isin] = codes[row.code]
        settled = sorted({row.day for row in rows})
        # Sans la moitié d'avant, le jour du premier cours est inconnu : elle ne sert qu'à ça.
        if previous:
            closing_days = _closing_days([previous[-1], *settled])
            prices[half.label] = [
                TickerPrice(codes[row.code], closing_days[row.day], row.close)
                for row in rows
                if row.code in codes
            ]
        previous = settled
    return AmericanPrices(prices, isins, complete)


def _codes_in_files(tickers: Collection[str]) -> dict[str, str]:
    """Code écrit dans les fichiers de cours, vers celui de la liste : BRKB vers BRK-B."""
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


def _read_rows(archive: IO[bytes]) -> list[_Row]:
    """Lignes utilisables du fichier.

    Raises:
        ValueError: Ce n'est pas le fichier attendu.
    """
    try:
        with zipfile.ZipFile(archive) as files:
            inside = files.infolist()
            if len(inside) != 1 or inside[0].file_size > _MAX_FILE_BYTES:
                raise ValueError("contenu inattendu")
            text = files.read(inside[0]).decode("latin-1")
    except zipfile.BadZipFile as error:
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


def _read_row(line: str) -> _Row | None:
    columns = line.split("|")
    if len(columns) != _COLUMNS:
        return None
    try:
        day = datetime.strptime(columns[0], "%Y%m%d").date()
        close = float(columns[5])
    except ValueError:  # Un point remplace le cours quand il est inconnu.
        return None
    if not math.isfinite(close) or close <= 0:
        return None
    return _Row(day, columns[1], columns[2], close)


def _closing_days(settled: list[date]) -> dict[date, date]:
    """Jour de bourse du cours écrit en face de chaque jour de livraison.

    Le fichier donne le cours de la veille. Les livraisons suivent les jours de bourse, sauf
    deux jours par an où la bourse est ouverte et les banques fermées.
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
