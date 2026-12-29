"""Cours frais des actions du monde entier, lus là où elles s'échangent aussi : en Europe.

Sparcero rassemble les transactions que les bourses européennes doivent publier gratuitement
après 15 minutes (MiFIR, art. 13). Les redistribuer est permis si personne ne paie pour elles,
avec la mention `NOTICE`, mais les conditions de chaque bourse passent avant celles de Sparcero :
seules sont lues celles de `ALLOWED_VENUES`. Un compte gratuit suffit ; sa clé est réservée à
cette tâche.

Ces cours sont ceux de la séance officielle, enchère de clôture comprise. Ils ne sont corrigés ni
des divisions ni des dividendes. Un jour sans échange, ou dont des échanges manquent, n'a pas de
cours : le dernier prix connu n'est jamais répété à sa place.

La liste des derniers prix ne couvre que quatre jours : après Noël ou Pâques, elle est presque vide.
Chaque titre est donc demandé sur toutes ces bourses, et cette liste ne sert qu'à vérifier que rien
ne manque dans les réponses.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlencode

from modules.portfolio.entities.daily_price import DailyPrice, most_active
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import DAMAGED_ARCHIVE, download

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
# Bourses dont les conditions, lues une par une, permettent elles aussi de redistribuer sans frais :
# Tradegate, et celles du groupe Euronext. Les autres l'interdisent, le font payer, ou n'en disent
# rien : voir `DATA_LICENSES.md`. Les transactions hors bourse (XOFF, SINT) n'y ont pas leur place
# non plus : leur prix peut s'écarter du marché.
ALLOWED_VENUES = frozenset(("TGAT", "XMIL", "XAMS", "XPAR", "XBRU", "XLIS"))
# Une bourse allemande cote aussi le week-end, sans les autres : ces prix ne valent pas clôture.
_SATURDAY = 5
_DAY_S = 86_400
# Au-delà, le format a sans doute changé : mieux vaut ne rien publier.
_MAX_IMPOSSIBLE_SHARE = 0.01
# Sparcero saute sans le dire un titre sans aucun cours sur la période : quelques-uns chaque nuit.
_MAX_MISSING_SHARE = 0.01


def download_prices(
    key: str, isins: Collection[str], since: date, today: date, report: SourceReport
) -> list[DailyPrice]:
    """Lit d'un coup les cours de quelques titres (voir `stream_prices`)."""
    return [price for batch in stream_prices(key, isins, since, today, report) for price in batch]


def stream_prices(
    key: str, isins: Collection[str], since: date, today: date, report: SourceReport
) -> Iterator[list[DailyPrice]]:
    """Lit les cours de clôture en euros, sur la bourse où chaque titre s'échange le plus.

    Args:
        key: Clé du compte Sparcero.
        isins: Titres voulus ; ceux qui ne s'échangent pas sur ces bourses sont laissés de côté.
        since: Premier jour voulu.
        today: Jour en cours : demandé pour le contrôle, mais ses cours sont laissés de côté, car
            sa séance n'est peut-être pas finie.
        report: Compte rendu, rempli une fois tout lu.

    Yields:
        Tous les cours d'un groupe de titres, rangés par titre puis par jour.

    Raises:
        DownloadError: Sparcero ne répond pas ou refuse la clé.
        ValueError: Sa réponse n'a pas le format attendu.
    """
    content = download(_LAST_PRICES_URL, _HOST, _MAX_BYTES, key=key).read()
    try:
        recent = set(_recently_traded(json.loads(gzip.decompress(content)), isins))
    except (*DAMAGED_ARCHIVE, TypeError, AttributeError) as error:
        raise ValueError("derniers cours de Sparcero illisibles") from error
    seen = _Observations()
    priced, last_day = 0, ""
    for asked in _batches(isins):
        question = {
            "pairs": ",".join(f"{venue}:{isin}" for isin, venue in asked),
            "interval": "1d",
            "from": since.isoformat(),
            # La liste de contrôle contient aussi les échanges du jour. Sans lui, un titre qui
            # s'échange aujourd'hui pour la première fois depuis longtemps semblerait manquer.
            "to": today.isoformat(),
            "fields": ",".join(_FIELDS[1:]),
        }
        url = f"{_HISTORY_URL}?{urlencode(question)}"
        answer = json.load(download(url, _HOST, _MAX_BYTES, key=key))
        found = _read_history(answer, asked, today, seen)
        prices = most_active([price for price in found if since <= price.day])
        priced += len({price.isin for price in prices})
        last_day = max((last_day, *(price.day.isoformat() for price in prices)))
        yield prices
    if seen.impossible > _MAX_IMPOSSIBLE_SHARE * seen.total:
        raise ValueError(f"{seen.impossible} cours impossibles sur {seen.total}")
    missing = len(recent - seen.series)
    report.measure(
        securities_asked=len(set(isins)),
        securities_priced=priced,
        series_expected=len(recent),
        series_missing=missing,
        series_received=len(seen.series),
        days_without_trade=seen.without_trade,
        days_incomplete=seen.incomplete,
        observations_rejected=seen.impossible,
        last_day=last_day,
    )
    if missing > _MAX_MISSING_SHARE * len(recent):
        report.miss(f"{missing} séries absentes de la réponse")
    logger.info("Sparcero : %d séries pour %d titres", len(seen.series), priced)


@dataclass
class _Observations:
    """Ce que contenaient les réponses : un cours absent, sans échange ou impossible se compte."""

    series: set[tuple[str, str]] = field(default_factory=set)
    total: int = 0
    without_trade: int = 0
    incomplete: int = 0
    impossible: int = 0


def _recently_traded(
    last_prices: dict[str, Any], isins: Collection[str]
) -> Iterator[tuple[str, str]]:
    """Titres voulus et bourses où ils se sont échangés ces quatre derniers jours."""
    for isin in isins:
        for venue, currencies in last_prices.get(isin, {}).items():
            if venue in ALLOWED_VENUES and _CURRENCY in currencies:
                yield isin, venue


def _batches(isins: Collection[str]) -> Iterator[list[tuple[str, str]]]:
    """Groupes à demander en une fois. Les bourses d'un même titre restent ensemble."""
    wanted, venues = sorted(set(isins)), sorted(ALLOWED_VENUES)
    at_once = _SERIES_AT_ONCE // len(venues)
    for start in range(0, len(wanted), at_once):
        yield [(isin, venue) for isin in wanted[start : start + at_once] for venue in venues]


def _read_history(
    answer: Any, asked: Collection[tuple[str, str]], today: date, seen: _Observations
) -> Iterator[DailyPrice]:
    """Un cours par jour où le titre s'est vraiment échangé.

    Un titre ou une bourse qui n'ont pas été demandés sont ignorés : rien ne dit que leurs cours
    peuvent être republiés.

    Le prix et la quantité se contrôlent chacun de leur côté : un prix sans échange est celui
    d'un autre jour, une quantité sans prix ne dit rien. Un jour où Sparcero sait qu'il lui manque
    des échanges est laissé de côté : le dernier échange du jour peut être un de ceux-là.

    La séance d'aujourd'hui, peut-être pas finie, est ignorée avant tout contrôle : elle montre que
    le titre n'est pas perdu, et rien d'autre.

    Raises:
        ValueError: Les colonnes ne sont pas celles demandées.
    """
    today_starts = datetime(today.year, today.month, today.day, tzinfo=UTC).timestamp()
    try:
        if tuple(answer["fields"]) != _FIELDS:
            raise ValueError("colonnes de Sparcero inattendues")
        for series in answer["series"]:
            isin, venue = str(series["isin"]), str(series["operatingVenue"])
            if series["currency"] != _CURRENCY or (isin, venue) not in asked:
                continue
            seen.series.add((isin, venue))
            incomplete = {date.fromisoformat(day) for day in series.get("incomplete_days", ())}
            for moment, close, volume in series["candles"]:
                if _is_positive(moment) and moment >= today_starts:
                    continue
                seen.total += 1
                if not volume:
                    seen.without_trade += 1
                    continue
                if not (_is_positive(close) and _is_positive(volume) and _is_midnight(moment)):
                    seen.impossible += 1
                    continue
                day = datetime.fromtimestamp(moment, UTC).date()
                if day in incomplete:
                    seen.incomplete += 1
                elif day.weekday() < _SATURDAY:
                    yield DailyPrice(isin, day, float(close), _CURRENCY, venue, close * volume)
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError("historique de Sparcero illisible") from error


def _is_positive(value: Any) -> bool:
    return type(value) in (int, float) and 0 < value < math.inf


def _is_midnight(moment: Any) -> bool:
    """Vrai pour une date de séance : Sparcero la donne à minuit, heure universelle."""
    return _is_positive(moment) and moment % _DAY_S == 0
