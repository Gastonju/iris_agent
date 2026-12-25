"""Cours de clôture des bourses d'Euronext, tirés de leurs fichiers officiels.

La loi européenne (MiFIR, art. 13) oblige les bourses à publier toutes leurs transactions
gratuitement après 15 minutes. Les redistribuer est permis si personne ne paie pour elles,
avec la mention `NOTICE`.
"""

from __future__ import annotations

import csv
import io
import logging
import math
import zipfile
from datetime import UTC, date, datetime
from typing import BinaryIO

from modules.portfolio.entities.daily_price import DailyPrice
from modules.portfolio.entities.isin import is_valid_isin
from scripts.market_data.web import DownloadError, download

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

# Une transaction qui fait le cours : passée dans le carnet d'ordres, en monnaie, ni annulée
# ni corrigée, ni signalée comme sans effet sur le prix.
_PRICE_MAKING = {
    "MmtMarketMechanism": "1",
    "MmtModificationIndicator": "-",
    "MmtContributionToPrice": "-",
    "MifidPriceNotation": "MONE",
}
_COLUMNS = {
    *_PRICE_MAKING,
    "TradingDateTime",
    "MifidInstrumentID",
    "MifidPrice",
    "MifidQuantity",
    "MifidCurrency",
    "Venue",
}
_CURRENCY_LENGTH = 3
# Au-delà, le format a sans doute changé : mieux vaut ne rien publier.
_MAX_UNREADABLE_SHARE = 0.01


def download_closing_prices(today: date) -> tuple[list[DailyPrice], list[str]]:
    """Télécharge les cours des dernières séances terminées, actions et ETF.

    Args:
        today: Jour en cours, laissé de côté : sa séance n'est peut-être pas finie.

    Returns:
        Les cours, puis les fichiers manquants. Une bourse en panne n'arrête pas les autres.
    """
    prices: list[DailyPrice] = []
    missing: list[str] = []
    for market, kind in FILES:
        url = _URL.format(kind=kind, market=market)
        try:
            found = read_trades_file(download(url, _HOST, _MAX_DOWNLOAD_BYTES))
        except (DownloadError, ValueError, zipfile.BadZipFile) as error:
            logger.error("Euronext %s %s ignoré : %s", market, kind, error)
            missing.append(f"{market} {kind}")
            continue
        logger.info("Euronext %s %s : %d cours", market, kind, len(found))
        prices += [price for price in found if price.day < today]
    return prices, missing


def read_trades_file(archive: BinaryIO) -> list[DailyPrice]:
    """Calcule les cours de clôture à partir de toutes les transactions, jour par jour.

    Args:
        archive: Fichier `.zip` d'Euronext, qui contient un seul CSV.

    Raises:
        ValueError: Le contenu n'a pas le format attendu.
    """
    with zipfile.ZipFile(archive) as files:
        entry = files.infolist()[0] if files.infolist() else None
        if entry is None or entry.file_size > _MAX_FILE_BYTES:
            raise ValueError("archive vide ou trop grosse")
        with files.open(entry) as raw, io.TextIOWrapper(raw, "utf-8", newline="") as text:
            text.readline()  # mention légale
            return _closing_prices(csv.DictReader(text))


def _closing_prices(rows: csv.DictReader[str]) -> list[DailyPrice]:
    if missing := _COLUMNS - set(rows.fieldnames or ()):
        raise ValueError(f"colonnes absentes : {', '.join(sorted(missing))}")
    last: dict[tuple[str, str, str, date], tuple[datetime, float]] = {}
    turnover: dict[tuple[str, str, str, date], float] = {}
    read = unreadable = 0
    for row in rows:
        read += 1
        if any(row[column] != value for column, value in _PRICE_MAKING.items()):
            continue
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
        DailyPrice(isin, day, last[key][1], currency, venue, turnover[key])
        for key in last
        for isin, currency, venue, day in [key]
    ]


def _trade(row: dict[str, str]) -> tuple[str, str, str, datetime, float, float]:
    """Contrôle une transaction.

    Raises:
        ValueError: Un champ n'a pas la forme attendue.
    """
    isin, currency = row["MifidInstrumentID"], row["MifidCurrency"]
    price, quantity = float(row["MifidPrice"]), float(row["MifidQuantity"])
    if not is_valid_isin(isin) or len(currency) != _CURRENCY_LENGTH or not currency.isalpha():
        raise ValueError("titre ou devise")
    if not (math.isfinite(price) and math.isfinite(quantity) and price > 0 and quantity > 0):
        raise ValueError("prix ou quantité")
    moment = datetime.fromisoformat(row["TradingDateTime"]).astimezone(UTC)
    return isin, currency, row["Venue"], moment, price, quantity
