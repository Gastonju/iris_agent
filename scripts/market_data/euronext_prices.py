"""Dernier cours du jour sur les bourses d'Euronext, tiré de leurs fichiers officiels.

Le cours retenu est la dernière transaction du carnet d'ordres, enchère de clôture comprise. Les
fichiers ne disent pas quelles transactions viennent de l'enchère : ce n'est donc pas le « cours
de clôture officiel », même s'il lui est presque toujours égal.

La loi européenne (MiFIR, art. 13) oblige les bourses à publier toutes leurs transactions
gratuitement après 15 minutes. Les redistribuer est permis si personne ne paie pour elles,
avec la mention `NOTICE`.
"""

from __future__ import annotations

import csv
import io
import logging
import math
import re
import zipfile
from collections.abc import Iterable
from datetime import UTC, date, datetime
from typing import IO

from modules.portfolio.entities.daily_price import DailyPrice
from modules.portfolio.entities.isin import is_valid_isin
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import DAMAGED_ARCHIVE, DownloadError, download

logger = logging.getLogger(__name__)

# Paris, Amsterdam, Bruxelles, Lisbonne, Dublin, Oslo, Milan.
_SHARES, _ETFS = "EQUITIES", "ETFS_FUNDS"
FILES = (
    *((market, _SHARES) for market in ("PAR", "AMS", "BRU", "LIS", "DUB", "OSL", "MIL")),
    # Aucun ETF ne s'échange à Dublin : ce fichier n'existe pas.
    *((market, _ETFS) for market in ("PAR", "AMS", "BRU", "LIS", "OSL", "MIL")),
)
_HOST = "marketdata.euronext.com"
_URL = (
    "https://" + _HOST + "/data-reporting-service/trades-file/download/"
    # Les deux dernières séances : une nuit ratée se rattrape la suivante.
    "{kind}/SINCE_PREVIOUS_TRADING_DAY/{market}"
)
_MAX_DOWNLOAD_BYTES = 100_000_000
_MAX_FILE_BYTES = 1_000_000_000

# Texte imposé par les conditions d'Euronext (art. 5) quand on redistribue ces données.
NOTICE = (
    "Source: Euronext. © {year} Euronext N.V. All Rights Reserved. The information, data, "
    "analysis and delayed (pre- and post-)trade data contained herein (i) include the "
    "proprietary information of Euronext and its content providers, (ii) may not be copied or "
    "further disseminated, by any media whatsoever, except as specifically authorized by "
    "Euronext, (iii) do not constitute investment advice, (iv) are provided solely for "
    "informational purposes and (v) are not warranted to be complete, accurate or timely."
)

# Une transaction qui fait le cours : passée dans le carnet d'ordres, en monnaie, et pas
# signalée comme sans effet sur le prix.
_PRICE_MAKING = {
    "MmtMarketMechanism": "1",
    "MmtContributionToPrice": "-",
    "MifidPriceNotation": "MONE",
}
# Une annulation ou une correction est une ligne de plus, avec le numéro de la transaction
# d'origine. Celle-ci reste dans le fichier : c'est à nous de l'écarter.
_MODIFICATION = "MmtModificationIndicator"
_ORIGINAL, _CANCELLED, _AMENDED = "-", "CANC", "AMND"
_NUMBER = "TradeUniqueIdentifier"
_COLUMNS = {
    *_PRICE_MAKING,
    _MODIFICATION,
    _NUMBER,
    "PublicationDateTime",
    "TradingDateTime",
    "MifidInstrumentID",
    "MifidPrice",
    "MifidQuantity",
    "MifidCurrency",
    "Venue",
}
_CURRENCY = re.compile(r"[A-Z]{3}")
# Au-delà, le format a sans doute changé : mieux vaut ne rien publier.
_MAX_UNREADABLE_SHARE = 0.01


def download_closing_prices(today: date, report: SourceReport) -> list[DailyPrice]:
    """Télécharge les cours des dernières séances terminées, actions et ETF.

    Args:
        today: Jour en cours, laissé de côté : sa séance n'est peut-être pas finie.
        report: Compte rendu à remplir. Une bourse en panne y est notée, sans arrêter les autres.
    """
    prices: list[DailyPrice] = []
    read = 0
    for market, kind in FILES:
        url = _URL.format(kind=kind, market=market)
        try:
            found = read_trades_file(download(url, _HOST, _MAX_DOWNLOAD_BYTES))
        except (*DAMAGED_ARCHIVE, csv.Error, DownloadError, ValueError) as error:
            logger.error("Euronext %s %s ignoré : %s", market, kind, error)
            report.miss(f"{market} {kind} : {error}")
            continue
        logger.info("Euronext %s %s : %d cours", market, kind, len(found))
        read += 1
        prices += [price for price in found if price.day < today]
    report.measure(
        files_expected=len(FILES),
        files_read=read,
        prices=len(prices),
        securities=len({price.isin for price in prices}),
        last_day=max((price.day.isoformat() for price in prices), default=""),
    )
    return prices


def read_trades_file(archive: IO[bytes]) -> list[DailyPrice]:
    """Calcule les cours de clôture à partir de toutes les transactions, jour par jour.

    Args:
        archive: Fichier `.zip` d'Euronext, qui contient un seul CSV.

    Raises:
        ValueError: Le contenu n'a pas le format attendu.
        csv.Error: Un guillemet ou un retour à la ligne est mal placé.
    """
    with zipfile.ZipFile(archive) as files:
        entry = files.infolist()[0] if files.infolist() else None
        if entry is None or entry.file_size > _MAX_FILE_BYTES:
            raise ValueError("archive vide ou trop grosse")
        # Deux lectures : une annulation arrive toujours après la transaction qu'elle vise.
        with files.open(entry) as raw, io.TextIOWrapper(raw, "utf-8", newline="") as text:
            modified = _modified_trades(_rows(text))
        with files.open(entry) as raw, io.TextIOWrapper(raw, "utf-8", newline="") as text:
            return _closing_prices(_rows(text), modified)


def _rows(text: io.TextIOWrapper) -> csv.DictReader[str]:
    """Lignes du fichier, une fois ses colonnes contrôlées.

    Raises:
        ValueError: Une colonne manque.
    """
    text.readline()  # mention légale
    rows = csv.DictReader(text, restval="")  # une ligne coupée a des cases vides
    if missing := _COLUMNS - set(rows.fieldnames or ()):
        raise ValueError(f"colonnes absentes : {', '.join(sorted(missing))}")
    return rows


def _identity(row: dict[str, str]) -> tuple[str, str, str]:
    return row["Venue"], row["MifidInstrumentID"], row[_NUMBER]


def _modified_trades(rows: Iterable[dict[str, str]]) -> dict[tuple[str, str, str], str]:
    """Dernière correction de chaque transaction modifiée : son heure, vide si elle est annulée."""
    latest: dict[tuple[str, str, str], tuple[str, str]] = {}
    for row in rows:
        if row[_MODIFICATION] in (_CANCELLED, _AMENDED) and row[_NUMBER]:
            change = row["PublicationDateTime"], row[_MODIFICATION]
            latest[_identity(row)] = max(change, latest.get(_identity(row), ("", "")))
    return {trade: "" if kind == _CANCELLED else at for trade, (at, kind) in latest.items()}


def _is_current(row: dict[str, str], modified: dict[tuple[str, str, str], str]) -> bool:
    """Vrai pour la version valable d'une transaction : l'originale, ou sa dernière correction."""
    published = modified.get(_identity(row))
    if published is None:
        return row[_MODIFICATION] == _ORIGINAL
    return row[_MODIFICATION] == _AMENDED and row["PublicationDateTime"] == published


def _closing_prices(
    rows: Iterable[dict[str, str]], modified: dict[tuple[str, str, str], str]
) -> list[DailyPrice]:
    last: dict[tuple[str, str, str, date], tuple[datetime, float]] = {}
    turnover: dict[tuple[str, str, str, date], float] = {}
    seen: set[tuple[str, str, str]] = set()
    read = unreadable = 0
    for row in rows:
        read += 1
        if any(row[column] != value for column, value in _PRICE_MAKING.items()):
            continue
        if not _is_current(row, modified):
            continue
        # La même transaction écrite deux fois ne compte qu'une fois.
        if row[_NUMBER] and _identity(row) in seen:
            continue
        seen.add(_identity(row))
        try:
            isin, currency, venue, moment, price, quantity = _trade(row)
        except (TypeError, ValueError):
            unreadable += 1
            continue
        key = (isin, currency, venue, moment.date())
        turnover[key] = turnover.get(key, 0.0) + price * quantity
        # `>=` : à la même microseconde, la dernière ligne du fichier est la plus récente.
        if key not in last or moment >= last[key][0]:
            last[key] = (moment, price)
    if unreadable > _MAX_UNREADABLE_SHARE * read:
        raise ValueError(f"{unreadable} lignes illisibles sur {read}")
    return [
        DailyPrice(isin, day, price, currency, venue, turnover[key], moment)
        for key, (moment, price) in last.items()
        for isin, currency, venue, day in [key]
    ]


def _trade(row: dict[str, str]) -> tuple[str, str, str, datetime, float, float]:
    """Contrôle une transaction.

    Raises:
        ValueError: Un champ n'a pas la forme attendue.
    """
    isin, currency = row["MifidInstrumentID"], row["MifidCurrency"]
    price, quantity = float(row["MifidPrice"]), float(row["MifidQuantity"])
    if not is_valid_isin(isin) or not _CURRENCY.fullmatch(currency):
        raise ValueError("titre ou devise")
    if not (math.isfinite(price) and math.isfinite(quantity) and price > 0 and quantity > 0):
        raise ValueError("prix ou quantité")
    moment = datetime.fromisoformat(row["TradingDateTime"]).astimezone(UTC)
    return isin, currency, row["Venue"], moment, price, quantity
