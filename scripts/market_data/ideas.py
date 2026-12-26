"""Prépare les idées à étudier, une fois par nuit, avec les fichiers des autres sources.

Rien n'est téléchargé ici : tout vient des comptes, des cours et des annonces déjà vérifiés de cette
nuit et des précédentes, et des sociétés étrangères déjà réunies. Le bilan de la veille est repris
et complété ; s'il est illisible, tout s'arrête, parce que le refaire effacerait les ratés.
"""

from __future__ import annotations

import csv
import gzip
import io
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path

from modules.portfolio.adapters.published_accounts import (
    PublishedCompany,
    UnreadableAccounts,
    read_company,
)
from modules.portfolio.adapters.published_companies import UnreadableCompanies, read_origins
from modules.portfolio.adapters.published_ideas import UnreadableIdeas, read_book, write_book
from modules.portfolio.adapters.published_prices import UnreadablePrices, read_jumps
from modules.portfolio.entities.idea import (
    Announcement,
    Candidate,
    IdeaBook,
    Listing,
    Market,
    SearchSteps,
    TradedPrice,
)
from modules.portfolio.use_cases.find_ideas import find_ideas
from modules.portfolio.use_cases.prepare_statements import prepare_history
from modules.portfolio.use_cases.track_ideas import WORLD_FUND, update_book
from scripts.market_data.datasets import (
    AMERICAN_ACCOUNTS,
    AMERICAN_COMPANIES,
    AMERICAN_JUMPS,
    AMERICAN_QUARTERS,
    AMERICAN_RELEASES,
    AMERICAN_TICKERS,
    EURONEXT_PRICES,
    IDEAS,
    SPARCERO_PRICES,
    Family,
)
from scripts.market_data.ecb_rates import DOLLAR, EURO
from scripts.market_data.publish import read_json, write_json
from scripts.market_data.run_report import SourceReport

# Un millier de sociétés américaines passent les premiers contrôles. Bien moins, et il manque un
# fichier : « rien de solide » serait alors une panne déguisée.
_FEWEST_EXAMINED = 300

_Row = Mapping[str, str]
_Prices = Mapping[str, Mapping[date, TradedPrice]]


def prepare_ideas(
    directory: Path,
    today: date,
    report: SourceReport,
    abroad: Sequence[Candidate] = (),
    rates: Mapping[date, Mapping[str, float]] | None = None,
) -> None:
    """Trie les sociétés, met à jour le bilan, et écrit le fichier d'idées.

    Args:
        directory: Fichiers de cette nuit et des précédentes.
        today: Date du jour.
        report: Compte rendu à remplir.
        abroad: Sociétés hors des États-Unis, vide si leurs sources ont manqué : leurs idées ne sont
            alors pas cherchées, et celles déjà sorties gardent leur dernier résultat.
        rates: Unités de chaque devise pour un euro, par jour. Sans eux, ceux du dollar déjà
            publiés restent en place.

    Raises:
        ValueError: Un fichier manque ou ne se lit pas : les idées de la veille restent en ligne.
    """
    path = directory / IDEAS.file_name()
    try:
        book = read_book(read_json(path), today) if path.exists() else None
        candidates = [*_read_candidates(directory, today), *abroad]
        fund = _read_prices(directory, EURONEXT_PRICES, {WORLD_FUND}).get(WORLD_FUND, {})
    except (UnreadableIdeas, UnreadableAccounts, UnreadableCompanies, UnreadablePrices) as error:
        raise ValueError(str(error)) from error
    search = find_ideas(candidates, today, rates[max(rates)] if rates else None)
    examined = search.steps.get(Market.AMERICAN, SearchSteps()).examined
    if examined < _FEWEST_EXAMINED:
        raise ValueError(f"seulement {examined} sociétés lisibles")
    if not fund:
        report.miss("cours du fonds Monde absent")
    closes = {day: price.close for day, price in fund.items()}
    dollars = book.dollars if book else {}
    if rates:
        dollars = {day: known[DOLLAR] for day, known in rates.items()}
    updated = replace(update_book(book, search, candidates, closes, today), dollars=dollars)
    _measure(updated, report)
    write_json(path, write_book(updated))


def _measure(book: IdeaBook, report: SourceReport) -> None:
    for market, steps in book.steps.items():
        report.measure(
            **{
                f"{market}_examined": steps.examined,
                f"{market}_growing": steps.growing,
                f"{market}_fallen": steps.fallen,
                f"{market}_ideas": sum(idea.market is market for idea in book.ideas),
            }
        )
    report.measure(ideas=len(book.ideas), ideas_tracked=len(book.tracked))


def _read_candidates(directory: Path, today: date) -> Iterator[Candidate]:
    quarters = read_json(directory / AMERICAN_QUARTERS.file_name())
    years = read_json(directory / AMERICAN_ACCOUNTS.file_name())
    if not quarters or not years:
        raise ValueError("comptes américains absents")
    origins = read_origins(_rows(directory, AMERICAN_COMPANIES))
    jumps = read_jumps(_rows(directory, AMERICAN_JUMPS))
    # Un titre remplacé par un autre n'est plus celui de la société.
    current = [row for row in _rows(directory, AMERICAN_TICKERS) if not row["replaced_on"]]
    prices = _read_prices(directory, SPARCERO_PRICES, {row["isin"] for row in current})
    listings = defaultdict(list)
    for row in current:
        ticker, isin = row["ticker"], row["isin"]
        if isin in prices:
            listing = Listing(ticker, isin, prices[isin], jumps.get(ticker, ()))
            listings[row["company"]].append(listing)
    announcements = _read_announcements(directory)
    for company in listings.keys() & quarters.keys():
        recent = read_company(company, quarters[company])
        full: PublishedCompany | None = None
        if company in years:
            full = read_company(company, years[company])
        yield Candidate(
            company,
            recent.name,
            origins[company].sic if company in origins else "",
            prepare_history(full.filed if full else None, recent.filed, today),
            tuple(listings[company]),
            tuple(announcements.get(company, ())),
        )


def _read_prices(directory: Path, family: Family, wanted: Collection[str]) -> _Prices:
    """Cours en euros des titres voulus, dans tous les fichiers de cette famille."""
    found: dict[str, dict[date, TradedPrice]] = defaultdict(dict)
    for row in _rows(directory, family):
        if row["isin"] in wanted and row["currency"] == EURO:
            price = TradedPrice(float(row["close"]), float(row["turnover"]))
            found[row["isin"]][date.fromisoformat(row["day"])] = price
    return found


def _read_announcements(directory: Path) -> Mapping[str, list[Announcement]]:
    found = defaultdict(list)
    for path in _files(directory, AMERICAN_RELEASES):
        for day, content in read_json(path).items():
            for row in content["releases"]:
                text = "\n".join((row["headline"], row["highlights"], row["outlook"]))
                said = Announcement(date.fromisoformat(day), text, row["source"])
                found[row["company"]].append(said)
    return found


def _files(directory: Path, family: Family) -> list[Path]:
    return [path for path in sorted(directory.iterdir()) if family.part_of(path.name) is not None]


def _rows(directory: Path, family: Family) -> Iterable[_Row]:
    paths = _files(directory, family)
    if not paths:
        raise ValueError(f"{family.file_name()} absent")
    for path in paths:
        text = gzip.decompress(path.read_bytes()).decode("utf-8")
        yield from csv.DictReader(io.StringIO(text))
