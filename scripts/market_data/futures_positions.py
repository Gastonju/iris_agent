"""Paris des fonds spéculatifs sur les contrats à terme américains, relevés chaque semaine.

La CFTC, qui surveille ces marchés, publie le vendredi ce que chaque sorte d'acteur détenait le
mardi. Un camp très chargé n'annonce rien à lui seul : il dit seulement que beaucoup ont déjà acheté
ou vendu, et qu'ils devront un jour faire l'inverse.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

from modules.portfolio.entities.economy import Position
from modules.portfolio.entities.trend import Topic
from scripts.market_data.run_report import SourceReport
from scripts.market_data.web import download

NOTICE = "Commitments of Traders: U.S. Commodity Futures Trading Commission."

_HOST = "publicreporting.cftc.gov"
_MAX_BYTES = 20_000_000
_MOST_ROWS = 5_000
_DAY, _CONTRACT, _OPEN = (
    "report_date_as_yyyy_mm_dd",
    "cftc_contract_market_code",
    "open_interest_all",
)
_HISTORY = timedelta(weeks=156)
# Moins de deux ans de relevés ne disent pas ce qui est habituel.
_FEWEST_WEEKS = 104
_DIGITS = 4


@dataclass(frozen=True)
class _Report:
    """Un des deux relevés : son adresse, et les colonnes des fonds spéculatifs."""

    dataset: str
    bought: str
    sold: str
    contracts: Mapping[Topic, tuple[str, ...]]


_REPORTS = (
    _Report(
        "72hh-3qpy",
        "m_money_positions_long_all",
        "m_money_positions_short_all",
        {
            Topic.OIL: ("067651",),
            Topic.GAS: ("023651",),
            Topic.GOLD: ("088691",),
            Topic.SILVER: ("084691",),
            Topic.PLATINUM: ("076651",),
            Topic.COPPER: ("085692",),
            # Blé, maïs et soja ensemble : ce sont les plus gros marchés du sujet.
            Topic.AGRICULTURE: ("001602", "002602", "005602"),
        },
    ),
    # Les emprunts d'État n'y sont pas : ces fonds y vendent des contrats contre les titres qu'ils
    # achètent, ce n'est pas un pari sur leur prix.
    _Report(
        "gpe5-46if",
        "lev_money_positions_long",
        "lev_money_positions_short",
        {
            Topic.EURO: ("099741",),
            Topic.YEN: ("097741",),
            Topic.POUND: ("096742",),
            Topic.SWISS_FRANC: ("092741",),
            Topic.CANADIAN_DOLLAR: ("090741",),
            Topic.AUSTRALIAN_DOLLAR: ("232741",),
            Topic.REAL: ("102741",),
            Topic.RAND: ("122741",),
        },
    ),
)


def read_positions(today: date, report: SourceReport) -> tuple[Position, ...]:
    """Lit trois ans de relevés et situe le dernier parmi eux.

    Args:
        today: Jour en cours.
        report: Compte rendu à remplir.

    Raises:
        DownloadError: La CFTC ne répond pas.
        ValueError: Sa réponse n'a pas le format attendu, ou aucun sujet n'est mesurable.
    """
    found = [
        position
        for asked in _REPORTS
        for topic, weeks in _read_weeks(asked, today).items()
        if (position := _locate(topic, weeks)) is not None
    ]
    expected = sum(len(asked.contracts) for asked in _REPORTS)
    if not found:
        raise ValueError("aucune position mesurable")
    if len(found) < expected:
        report.miss(f"{expected - len(found)} sujets sans position")
    report.measure(topics=len(found), last_day=max(p.day for p in found).isoformat())
    return tuple(found)


def _read_weeks(asked: _Report, today: date) -> dict[Topic, dict[date, float]]:
    """Paris nets de chaque sujet, par relevé, en part des contrats ouverts."""
    codes = ",".join(f"'{code}'" for contracts in asked.contracts.values() for code in contracts)
    question = {
        "$select": ",".join((_DAY, _CONTRACT, _OPEN, asked.bought, asked.sold)),
        "$where": f"{_DAY} >= '{today - _HISTORY}' and {_CONTRACT} in ({codes})",
        "$limit": _MOST_ROWS,
    }
    url = f"https://{_HOST}/resource/{asked.dataset}.json?{urlencode(question)}"
    rows = json.load(download(url, _HOST, _MAX_BYTES))
    by_contract: dict[str, dict[date, tuple[int, int]]] = defaultdict(dict)
    try:
        for row in rows:
            net = int(row[asked.bought]) - int(row[asked.sold])
            by_contract[row[_CONTRACT]][_day(row[_DAY])] = net, int(row[_OPEN])
    except (LookupError, TypeError) as error:
        raise ValueError("relevé de la CFTC illisible") from error
    return {
        topic: dict(_together([by_contract[code] for code in contracts]))
        for topic, contracts in asked.contracts.items()
    }


def _together(contracts: list[dict[date, tuple[int, int]]]) -> Iterator[tuple[date, float]]:
    """Ajoute plusieurs contrats d'un même sujet, les semaines où tous sont connus."""
    for day in sorted(set.intersection(*(set(weeks) for weeks in contracts))):
        nets, opened = zip(*(weeks[day] for weeks in contracts), strict=True)
        share = sum(nets) / sum(opened) if sum(opened) > 0 else math.nan
        if -1 <= share <= 1:
            yield day, share


def _locate(topic: Topic, weeks: Mapping[date, float]) -> Position | None:
    if len(weeks) < _FEWEST_WEEKS:
        return None
    last = max(weeks)
    below = sum(share < weeks[last] for share in weeks.values()) / (len(weeks) - 1)
    return Position(topic, last, round(weeks[last], _DIGITS), round(below, _DIGITS))


def _day(text: Any) -> date:
    return datetime.fromisoformat(text).date()
