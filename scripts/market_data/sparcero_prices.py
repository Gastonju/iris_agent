"""Cours frais des actions américaines, lus là où elles s'échangent aussi : en Europe.

Sparcero rassemble les transactions que les bourses européennes doivent publier gratuitement
après 15 minutes (MiFIR, art. 13). Les redistribuer est permis si personne ne paie pour elles,
avec la mention `NOTICE`. Un compte gratuit suffit ; sa clé est réservée à cette tâche.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
from collections.abc import Collection, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from modules.portfolio.entities.daily_price import DailyPrice, most_active
from scripts.market_data.web import download

logger = logging.getLogger(__name__)

NOTICE = "Market data by Sparcero."

_HOST = "mifid.sparcero.com"
_BASE = f"https://{_HOST}/api/1.0"
_LAST_PRICES_URL = f"{_BASE}/files/last-prices.json.gz"
_HISTORY_URL = f"{_BASE}/cgi/candles/"
_MAX_BYTES = 200_000_000
_SERIES_AT_ONCE = 100
_FIELDS = ("t", "c", "v")
_CURRENCY = "EUR"
# Transactions négociées hors des bourses : leur prix peut s'écarter du marché.
_OFF_EXCHANGE = {"XOFF", "SINT"}
# Une bourse allemande cote aussi le week-end, sans les autres : ces prix ne valent pas clôture.
_SATURDAY = 5


def download_prices(key: str, isins: Collection[str], since: date, today: date) -> list[DailyPrice]:
    """Lit les cours de clôture en euros, sur la bourse où chaque titre s'échange le plus.

    Args:
        key: Clé du compte Sparcero.
        isins: Titres voulus ; ceux qui ne s'échangent pas en Europe sont laissés de côté.
        since: Premier jour voulu.
        today: Jour en cours, laissé de côté : sa séance n'est peut-être pas finie.

    Raises:
        DownloadError: Sparcero ne répond pas ou refuse la clé.
        ValueError: Sa réponse n'a pas le format attendu.
    """
    content = download(_LAST_PRICES_URL, _HOST, _MAX_BYTES, key=key).read()
    try:
        series = sorted(_series(json.loads(gzip.decompress(content)), isins))
    except (OSError, EOFError, TypeError, AttributeError) as error:
        raise ValueError("derniers cours de Sparcero illisibles") from error
    prices: list[DailyPrice] = []
    for index in range(0, len(series), _SERIES_AT_ONCE):
        question = {
            "pairs": ",".join(
                f"{venue}:{isin}" for isin, venue in series[index:][:_SERIES_AT_ONCE]
            ),
            "interval": "1d",
            "from": since.isoformat(),
            "to": (today - timedelta(1)).isoformat(),
            "fields": ",".join(_FIELDS[1:]),
        }
        url = f"{_HISTORY_URL}?{urlencode(question)}"
        answer = json.load(download(url, _HOST, _MAX_BYTES, key=key))
        # Tri au fur et à mesure : un an d'historique sur toutes les bourses serait énorme.
        prices += most_active([p for p in _read_history(answer) if since <= p.day < today])
    logger.info(
        "Sparcero : %d séries lues pour %d titres", len(series), len({i for i, _ in series})
    )
    return most_active(prices)


def _series(last_prices: dict[str, Any], isins: Collection[str]) -> Iterator[tuple[str, str]]:
    """Titres voulus et bourses où ils se sont échangés ces derniers jours."""
    for isin in isins:
        for venue, currencies in last_prices.get(isin, {}).items():
            if venue not in _OFF_EXCHANGE and _CURRENCY in currencies:
                yield isin, venue


def _read_history(answer: Any) -> Iterator[DailyPrice]:
    """Un cours par jour où le titre s'est vraiment échangé.

    Raises:
        ValueError: Les colonnes ne sont pas celles demandées.
    """
    try:
        if tuple(answer["fields"]) != _FIELDS:
            raise ValueError("colonnes de Sparcero inattendues")
        for series in answer["series"]:
            if series["currency"] != _CURRENCY:
                continue
            for moment, close, volume in series["candles"]:
                turnover = float(close or 0) * float(volume or 0)
                day = datetime.fromtimestamp(moment, UTC).date()
                if math.isfinite(turnover) and turnover > 0 and day.weekday() < _SATURDAY:
                    venue = str(series["operatingVenue"])
                    yield DailyPrice(
                        str(series["isin"]), day, float(close), _CURRENCY, venue, turnover
                    )
    except (KeyError, TypeError) as error:
        raise ValueError("historique de Sparcero illisible") from error
