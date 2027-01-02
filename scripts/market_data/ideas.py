"""Prépare les idées à étudier, une fois par nuit, avec les fichiers des autres sources.

Tout vient des comptes, des cours et des annonces déjà vérifiés de cette nuit et des précédentes, et
des sociétés étrangères déjà réunies. Une seule lecture attend ce moment : les autres déclarations à
la SEC, demandées seulement pour les sociétés en chute et en croissance. Le bilan de la veille est
repris et complété ; s'il est illisible, tout s'arrête, parce que le refaire effacerait les ratés.

La recherche est faite deux fois, avec les cours en euros puis en dollars : chaque devise a sa
liste et son bilan.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

from modules.portfolio.adapters.published_accounts import (
    PublishedCompany,
    UnreadableAccounts,
    read_company,
)
from modules.portfolio.adapters.published_companies import UnreadableCompanies, read_origins
from modules.portfolio.adapters.published_ideas import (
    UnreadableIdeas,
    read_books,
    read_stop,
    write_books,
)
from modules.portfolio.adapters.published_prices import UnreadablePrices, read_jumps
from modules.portfolio.adapters.published_quotes import UnreadableDirectory, read_directory
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.idea import (
    Announcement,
    Candidate,
    IdeaBook,
    Listing,
    Market,
    SearchSteps,
    TradedPrice,
)
from modules.portfolio.entities.listed_company import CompanyDirectory
from modules.portfolio.entities.official_filing import OfficialFiling
from modules.portfolio.entities.quote import Quote
from modules.portfolio.use_cases.convert_prices import convert_candidate, convert_closes
from modules.portfolio.use_cases.find_ideas import find_ideas, growing_and_fallen
from modules.portfolio.use_cases.prepare_statements import prepare_history
from modules.portfolio.use_cases.track_ideas import WORLD_FUND, find_stop, update_book
from scripts.market_data.datasets import (
    AMERICAN_ACCOUNTS,
    AMERICAN_COMPANIES,
    AMERICAN_JUMPS,
    AMERICAN_QUARTERS,
    AMERICAN_RELEASES,
    AMERICAN_TICKERS,
    COMPANY_DIRECTORY,
    EURONEXT_PRICES,
    IDEAS,
    SPARCERO_PRICES,
    Family,
)
from scripts.market_data.publish import family_files, read_json, read_rows, write_json
from scripts.market_data.run_report import SourceReport

# Un millier de sociétés américaines passent les premiers contrôles. Bien moins, et il manque un
# fichier : « rien de solide » serait alors une panne déguisée.
_FEWEST_EXAMINED = 300
# Sans ce fonds, aucune idée n'est jugée : le bilan ne pourrait plus jamais arrêter la page. Un
# échec visible vaut mieux, et les idées de la veille disparaissent d'elles-mêmes en dix jours.
_OLDEST_FUND = timedelta(days=10)

_Prices = Mapping[str, Mapping[date, TradedPrice]]
_ReadEvents = Callable[[Collection[str]], Mapping[str, tuple[OfficialFiling, ...]]]


def prepare_ideas(
    directory: Path,
    today: date,
    report: SourceReport,
    abroad: Sequence[Candidate] = (),
    rates: Mapping[date, Mapping[str, float]] | None = None,
    read_events: _ReadEvents = lambda _: {},
    new_york: Mapping[str, Listing] | None = None,
) -> None:
    """Trie les sociétés, met à jour le bilan, et écrit le fichier d'idées.

    Args:
        directory: Fichiers de cette nuit et des précédentes.
        today: Date du jour.
        report: Compte rendu à remplir.
        abroad: Sociétés hors des États-Unis, vide si leurs sources ont manqué : leurs idées ne sont
            alors pas cherchées, et celles déjà sorties gardent leur dernier résultat.
        rates: Unités de chaque devise pour un euro, par jour. Sans eux, la liste et le bilan en
            dollars de la veille restent en place.
        read_events: Lit les déclarations à la SEC des sociétés dont elle reçoit le numéro. Une
            société absente de sa réponse est montrée comme non lue.
        new_york: Titre des sociétés américaines enregistrées dans un autre pays, par numéro de la
            SEC, avec des cours qui ne sont dans aucun fichier.

    Raises:
        ValueError: Un fichier manque ou ne se lit pas, ou le fonds Monde n'a plus de cours : les
            idées de la veille restent en ligne.
    """
    path = directory / IDEAS.file_name()
    books: dict[Currency, IdeaBook] = {}
    stopped_on: date | None = None
    try:
        if path.exists():
            published = read_json(path)
            books, stopped_on = read_books(published, today), read_stop(published, today)
        known_quotes = _read_directory(directory, today)
        candidates = [*_read_candidates(directory, today, known_quotes, new_york or {}), *abroad]
        fund = _read_prices(directory, EURONEXT_PRICES, {WORLD_FUND}).get(WORLD_FUND, {})
    except (
        UnreadableIdeas,
        UnreadableAccounts,
        UnreadableCompanies,
        UnreadablePrices,
        UnreadableDirectory,
    ) as error:
        raise ValueError(str(error)) from error
    if today - max(fund, default=date.min) > _OLDEST_FUND:
        raise ValueError(f"fonds Monde {WORLD_FUND} sans cours depuis plus de dix jours")
    closes = {day: price.close for day, price in fund.items()}
    latest = rates[max(rates)] if rates else {}
    quote_rates = known_quotes.rates if known_quotes else None

    # Chaque devise a sa propre recherche : une baisse n'y a pas la même taille.
    dollars = {day: known[Currency.DOLLAR] for day, known in (rates or {}).items()}
    converted = [convert_candidate(c, dollars) for c in candidates] if rates else []
    filings = read_events(
        growing_and_fallen(candidates, today) | growing_and_fallen(converted, today)
    )

    def update(currency: Currency, known: Sequence[Candidate], world: Mapping[date, float]) -> None:
        known = [replace(c, filings=filings.get(c.company)) for c in known]
        search = find_ideas(known, today, latest, quote_rates)
        examined = search.steps.get(Market.AMERICAN, SearchSteps()).examined
        if examined < _FEWEST_EXAMINED:
            raise ValueError(f"seulement {examined} sociétés lisibles en {currency}")
        books[currency] = update_book(books.get(currency), search, known, world, today)
        _measure(books[currency], currency, report)

    update(Currency.EURO, candidates, closes)
    if rates:
        update(Currency.DOLLAR, converted, convert_closes(closes, dollars))
    write_json(path, write_books(books, find_stop(stopped_on, books.values(), today)))


def _measure(book: IdeaBook, currency: Currency, report: SourceReport) -> None:
    for market, steps in book.steps.items():
        report.measure(
            **{
                f"{currency}_{market}_examined": steps.examined,
                f"{currency}_{market}_growing": steps.growing,
                f"{currency}_{market}_fallen": steps.fallen,
                f"{currency}_{market}_ideas": sum(idea.market is market for idea in book.ideas),
            }
        )
    report.measure(
        **{f"{currency}_ideas": len(book.ideas), f"{currency}_tracked": len(book.tracked)}
    )


def _read_directory(directory: Path, today: date) -> CompanyDirectory | None:
    """Le répertoire dont l'application tire le cours de chaque fiche, `None` s'il manque."""
    path = directory / COMPANY_DIRECTORY.file_name()
    return read_directory(read_json(path), today) if path.exists() else None


def _read_candidates(
    directory: Path,
    today: date,
    known_quotes: CompanyDirectory | None,
    new_york: Mapping[str, Listing],
) -> Iterator[Candidate]:
    quarters = read_json(directory / AMERICAN_QUARTERS.file_name())
    years = read_json(directory / AMERICAN_ACCOUNTS.file_name())
    if not quarters or not years:
        raise ValueError("comptes américains absents")
    origins = read_origins(read_rows(directory, AMERICAN_COMPANIES))
    jumps = read_jumps(read_rows(directory, AMERICAN_JUMPS))
    # Un titre remplacé par un autre n'est plus celui de la société.
    current = [row for row in read_rows(directory, AMERICAN_TICKERS) if not row["replaced_on"]]
    prices = _read_prices(directory, SPARCERO_PRICES, {row["isin"] for row in current})
    listings = defaultdict(list)
    for row in current:
        ticker, isin = row["ticker"], row["isin"]
        if isin in prices:
            listing = Listing(ticker, isin, prices[isin], jumps.get(ticker, ()))
            listings[row["company"]].append(listing)
    for company, listing in new_york.items():
        listings[company].append(replace(listing, jumps=jumps.get(listing.ticker, ())))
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
            quote=_quote_of(company, known_quotes),
        )


def _quote_of(company: str, known: CompanyDirectory | None) -> Quote | None:
    """Cours de sa fiche : celui de son titre le plus échangé."""
    listed = known.companies.get(company) if known else None
    return next(iter(listed.quotes.values()), None) if listed else None


def _read_prices(directory: Path, family: Family, wanted: Collection[str]) -> _Prices:
    """Cours en euros des titres voulus, dans tous les fichiers de cette famille."""
    found: dict[str, dict[date, TradedPrice]] = defaultdict(dict)
    for row in read_rows(directory, family):
        if row["isin"] in wanted and row["currency"] == Currency.EURO:
            price = TradedPrice(float(row["close"]), float(row["turnover"]))
            found[row["isin"]][date.fromisoformat(row["day"])] = price
    return found


def _read_announcements(directory: Path) -> Mapping[str, list[Announcement]]:
    found = defaultdict(list)
    for path in family_files(directory, AMERICAN_RELEASES):
        for day, content in read_json(path).items():
            for row in content["releases"]:
                text = "\n".join((row["headline"], row["highlights"], row["outlook"]))
                said = Announcement(date.fromisoformat(day), text, row["source"])
                found[row["company"]].append(said)
    return found
