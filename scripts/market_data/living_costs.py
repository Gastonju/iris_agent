"""Hausse des prix sur un an, et croissance : Eurostat, le BLS américain et la Banque mondiale."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from datetime import date
from typing import Any

from modules.portfolio.entities.economy import Country, Inflation, Level
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import download

EUROSTAT_NOTICE = "Source: Eurostat. Selected and rounded by Iris."
BLS_NOTICE = (
    "U.S. consumer prices: Bureau of Labor Statistics, yearly change computed by Iris. BLS.gov"
    " cannot vouch for the data or analyses derived from these data after the data have been"
    " retrieved from BLS.gov."
)
WORLD_BANK_NOTICE = "World Development Indicators, The World Bank, CC BY 4.0."

_MAX_BYTES = 5_000_000
_PERCENT = 100
_DIGITS = 4
_MONTHS = 12

_EUROSTAT_HOST = "ec.europa.eu"
# Indice harmonisé, tous produits, évolution sur un an.
_EUROSTAT = (
    f"https://{_EUROSTAT_HOST}/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr"
    "?format=JSON&coicop18=TOTAL&unit=RCH_A&lastTimePeriod=13"
)
EURO_PLACES = ("EA", "FR", "DE", "IT", "ES", "BE")

_BLS_HOST = "api.bls.gov"
# Prix à la consommation, toutes les villes, non corrigés des saisons : l'indice dont tout le monde
# parle quand il est question d'inflation américaine.
_BLS_SERIES = "CUUR0000SA0"
_BLS = f"https://{_BLS_HOST}/publicAPI/v2/timeseries/data/{_BLS_SERIES}"
_BLS_SUCCESS = "REQUEST_SUCCEEDED"

_WORLD_BANK_HOST = "api.worldbank.org"
_GROWTH, _PRICES = "NY.GDP.MKTP.KD.ZG", "FP.CPI.TOTL.ZG"
# Codes de la Banque mondiale, et ceux d'Iris. Elle ne suit pas Taïwan.
COUNTRIES = {
    "US": "US",
    "XC": "EA",
    "FR": "FR",
    "DE": "DE",
    "GB": "GB",
    "CH": "CH",
    "NO": "NO",
    "CA": "CA",
    "AU": "AU",
    "JP": "JP",
    "CN": "CN",
    "IN": "IN",
    "KR": "KR",
    "BR": "BR",
    "ZA": "ZA",
}


def read_euro_inflation(report: SourceReport) -> tuple[Inflation, ...]:
    """Lit la hausse des prix de la zone euro et de quelques pays.

    Args:
        report: Compte rendu à remplir.

    Raises:
        DownloadError: Eurostat ne répond pas.
        ValueError: Sa réponse n'a pas le format attendu.
    """
    url = _EUROSTAT + "".join(f"&geo={place}" for place in EURO_PLACES)
    answer = json.load(download(url, _EUROSTAT_HOST, _MAX_BYTES))
    try:
        # Les valeurs se suivent dans un seul rang : le mois avance d'abord, puis le pays.
        if answer["id"][-2:] != ["geo", "time"] or any(n != 1 for n in answer["size"][:-2]):
            raise ValueError("colonnes d'Eurostat inattendues")
        months, places = (
            answer["dimension"][name]["category"]["index"] for name in ("time", "geo")
        )
        found = {
            place: {
                _month_end(month): _change(value)
                for month, position in months.items()
                if (value := answer["value"].get(str(row * len(months) + position))) is not None
            }
            for place, row in places.items()
        }
    except (LookupError, TypeError, AttributeError) as error:
        raise ValueError("réponse d'Eurostat illisible") from error
    inflation = tuple(
        Inflation(place, _level(found[place])) for place in EURO_PLACES if found.get(place)
    )
    if not inflation:
        raise ValueError("aucune inflation dans la réponse d'Eurostat")
    report.measure(places=len(inflation), last_day=inflation[0].level.day.isoformat())
    return inflation


def read_american_inflation(today: date, report: SourceReport) -> tuple[Inflation, ...]:
    """Lit l'indice des prix américain, et en calcule la hausse sur un an.

    Args:
        today: Jour en cours.
        report: Compte rendu à remplir.

    Raises:
        DownloadError: Le BLS ne répond pas.
        ValueError: Sa réponse n'a pas le format attendu, ou deux mois manquent.
    """
    url = f"{_BLS}?startyear={today.year - 2}&endyear={today.year}"
    answer = json.load(download(url, _BLS_HOST, _MAX_BYTES))
    try:
        if answer["status"] != _BLS_SUCCESS:
            raise ValueError("demande refusée par le BLS")
        rows = answer["Results"]["series"][0]["data"]
        # Un mois sans relevé, comme octobre 2025, est écrit « - ».
        index = {
            _month_end(f"{row['year']}-{row['period'][1:]}"): float(row["value"])
            for row in rows
            if row["value"] != "-"
        }
    except (LookupError, TypeError) as error:
        raise ValueError("réponse du BLS illisible") from error
    changes = {
        day: round(value / index[before] - 1, _DIGITS)
        for day, value in index.items()
        if (before := _month_end(f"{day.year - 1}-{day.month:02}")) in index
    }
    if not changes:
        raise ValueError("aucune hausse des prix mesurable aux États-Unis")
    level = _level(changes)
    report.measure(last_day=level.day.isoformat())
    return (Inflation("US", level),)


def read_countries(report: SourceReport) -> tuple[Country, ...]:
    """Lit la dernière année connue de quelques pays : croissance et hausse des prix.

    Args:
        report: Compte rendu à remplir.

    Raises:
        DownloadError: La Banque mondiale ne répond pas.
        ValueError: Sa réponse n'a pas le format attendu.
    """
    growth, prices = (_read_indicator(indicator) for indicator in (_GROWTH, _PRICES))
    countries = tuple(
        Country(code, *growth[code], *prices.get(code, (None, None)))
        for code in COUNTRIES.values()
        if code in growth
    )
    if not countries:
        raise ValueError("aucun pays dans la réponse de la Banque mondiale")
    report.measure(countries_expected=len(COUNTRIES), countries=len(countries))
    return countries


def _read_indicator(indicator: str) -> dict[str, tuple[int, float]]:
    """Dernière valeur connue de chaque pays, avec son année."""
    url = (
        f"https://{_WORLD_BANK_HOST}/v2/country/{';'.join(COUNTRIES)}/indicator/{indicator}"
        "?format=json&mrnev=1&per_page=100"
    )
    answer = json.load(download(url, _WORLD_BANK_HOST, _MAX_BYTES))
    try:
        return {
            COUNTRIES[row["country"]["id"]]: (int(row["date"]), _change(row["value"]))
            for row in answer[1]
            if row["value"] is not None
        }
    except (LookupError, TypeError) as error:
        raise ValueError("réponse de la Banque mondiale illisible") from error


def _level(changes: Mapping[date, float]) -> Level:
    last = max(changes)
    return Level(last, changes[last], changes.get(_month_end(f"{last.year - 1}-{last.month:02}")))


def _month_end(month: str) -> date:
    """Dernier jour d'un mois écrit « 2026-11 »."""
    year, number = (int(part) for part in month.split("-"))
    following = date(year + number // _MONTHS, number % _MONTHS + 1, 1)
    return date.fromordinal(following.toordinal() - 1)


def _change(value: Any) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("évolution illisible")
    return round(float(value) / _PERCENT, _DIGITS)
