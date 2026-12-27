"""Prépare les cours de chaque semaine de tous les titres suivis, pour les portefeuilles.

Tout l'historique est relu chaque nuit, en deux mille demandes très courtes : il n'y a donc rien à
recoller, et une correction de Sparcero est prise en compte le lendemain.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from itertools import groupby
from operator import attrgetter
from pathlib import Path

from modules.portfolio.adapters.published_histories import write_histories
from modules.portfolio.adapters.published_prices import read_jumps
from modules.portfolio.entities.corporate_action import PriceJump
from modules.portfolio.entities.price_history import HistoryBook, PriceHistory, friday_of
from modules.portfolio.use_cases.keep_weeks import keep_weeks
from modules.portfolio.use_cases.track_ideas import WORLD_FUND
from scripts.market_data.datasets import AMERICAN_JUMPS, AMERICAN_TICKERS, HISTORIES, SECURITIES
from scripts.market_data.publish import family_files, read_rows, write_json
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sparcero_prices import stream_prices

# Trois ans suffisent pour mesurer un risque, et le fichier cesse alors de grossir. Les cours de
# Sparcero commencent en septembre 2025.
_WEEKS = 157
# La liste compte près de 30 000 titres, dont plus de 8 000 ont un cours récent. Nettement moins, et
# une source a sans doute changé.
_FEWEST_PRICED = 5_000


def prepare_histories(key: str, directory: Path, today: date, report: SourceReport) -> None:
    """Lit les cours, les résume par semaine, et écrit le fichier.

    Args:
        key: Clé du compte Sparcero.
        directory: Fichiers de cette nuit, où se trouve déjà la liste des titres.
        today: Jour en cours.
        report: Compte rendu à remplir.

    Raises:
        DownloadError: Sparcero ne répond pas ou refuse la clé.
        ValueError: La liste des titres manque, ou trop peu ont un cours.
    """
    wanted = {row["isin"] for row in read_rows(directory, SECURITIES)}
    jumps = _read_jumps(directory)
    last_week = friday_of(today)
    weeks = tuple(last_week - timedelta(weeks=n) for n in reversed(range(_WEEKS)))
    since = weeks[0] - timedelta(days=4)
    found: dict[str, PriceHistory] = {}
    for batch in stream_prices(key, wanted, since, today, report):
        for isin, prices in groupby(batch, key=attrgetter("isin")):
            closes = {price.day: price.close for price in prices}
            found[isin] = keep_weeks(closes, jumps.get(isin, ()), weeks)
    traded = _still_traded(weeks, found)
    if len(traded) < _FEWEST_PRICED or WORLD_FUND not in traded:
        raise ValueError(f"cours de {len(traded)} titres seulement")
    book = _without_empty_weeks(weeks, traded)
    write_json(directory / HISTORIES.file_name(), write_histories(book))
    report.measure(
        securities_kept=len(traded),
        weeks=len(book.weeks),
        splits=sum(bool(known.splits) for known in traded.values()),
        broken=sum(known.broken_on is not None for known in traded.values()),
    )


def _still_traded(
    weeks: Sequence[date], found: Mapping[str, PriceHistory]
) -> dict[str, PriceHistory]:
    """Retire les titres sans cours récent : l'application ne s'en servirait pas."""
    until = max((known.day for known in found.values()), default=weeks[-1])
    book = HistoryBook(until, tuple(weeks), found)
    return {isin: known for isin, known in found.items() if book.is_alive(isin)}


def _without_empty_weeks(weeks: Sequence[date], found: Mapping[str, PriceHistory]) -> HistoryBook:
    """Retire les semaines d'avant le premier cours connu, et celle qui n'a pas encore commencé."""
    until = max(known.day for known in found.values())
    last = weeks.index(friday_of(until))
    first = next(
        n for n in range(len(weeks)) if any(known.closes[n] is not None for known in found.values())
    )
    kept = slice(first, last + 1)
    return HistoryBook(
        until,
        tuple(weeks[kept]),
        {isin: replace(known, closes=known.closes[kept]) for isin, known in found.items()},
    )


def _read_jumps(directory: Path) -> dict[str, tuple[PriceJump, ...]]:
    """Sauts de prix expliqués, par code ISIN. Seuls ceux des actions américaines sont cherchés."""
    if not family_files(directory, AMERICAN_JUMPS) or not family_files(directory, AMERICAN_TICKERS):
        return {}
    by_ticker = read_jumps(read_rows(directory, AMERICAN_JUMPS))
    return {
        row["isin"]: by_ticker[row["ticker"]]
        for row in read_rows(directory, AMERICAN_TICKERS)
        if not row["replaced_on"] and row["ticker"] in by_ticker
    }
