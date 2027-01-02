"""Sociétés cotées hors des États-Unis, prêtes pour le tri des idées.

Aucune source gratuite ne suffit seule. Trois sont réunies, chacune pour ce qu'elle a de mieux :

- Sparcero donne les cours, dans les bourses qui permettent de les republier, et les comptes
  semestriels des actions qui ont chuté ;
- les comptes annuels officiels, déjà lus en France et à la SEC, contrôlent ces comptes ;
- le site de l'État donne l'adresse des rapports et des annonces des sociétés françaises.

La liste des sociétés de Sparcero sert aussi à celles qui sont cotées à New York mais enregistrées
ailleurs, comme en Irlande : la SEC a leurs comptes, et ne donne pas l'ISIN qu'il faut pour demander
leur cours. Elles sont jugées avec les sociétés américaines, pas ici.

Rien de tout cela n'est publié tel quel : seules le sont les idées qui en sortent.
"""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from modules.portfolio.adapters.published_accounts import UnreadableAccounts, read_company
from modules.portfolio.adapters.published_ideas import UnreadableIdeas, read_books
from modules.portfolio.entities.company_accounts import CompanyAccounts, Figure, Filing
from modules.portfolio.entities.idea import (
    Abroad,
    Announcement,
    Candidate,
    Listing,
    Region,
    Theme,
    TradedPrice,
)
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.statement import StatementHistory, StatementKind
from modules.portfolio.use_cases.convert_prices import convert_candidate
from modules.portfolio.use_cases.find_ideas import has_fallen, read_decline
from modules.portfolio.use_cases.prepare_statements import prepare_history
from modules.portfolio.use_cases.track_ideas import FOLLOWED
from scripts.market_data import french_accounts
from scripts.market_data.datasets import (
    AMERICAN_ACCOUNTS,
    AMERICAN_QUARTERS,
    FRENCH_ACCOUNTS,
    IDEAS,
)
from scripts.market_data.publish import read_json
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sparcero_accounts import (
    MOST_COMPANIES,
    Profile,
    download_half_years,
    download_profiles,
)
from scripts.market_data.sparcero_prices import download_prices
from scripts.market_data.web import DownloadError

logger = logging.getLogger(__name__)

# Un an pour comparer deux actions, et un peu plus pour les idées suivies depuis un an.
_PRICES = timedelta(days=400)
_RECENT_TRADES = timedelta(days=30)
# Un semestre, et le temps que la loi laisse pour en sortir les comptes.
_DOCUMENTS = timedelta(days=300)
# Plus de mille sociétés ont d'habitude un cours. Bien moins, et il manque des données.
_FEWEST_PRICED = 500
# Écart toléré entre l'exercice officiel et ses deux semestres : 19 sociétés françaises sur 20 y
# tiennent, et la vingtième avait bien des ventes fausses.
_LARGEST_GAP = 0.02
_HALVES_IN_A_YEAR = 2
_SAME_DAY = timedelta(days=10)
_AMERICA, _FRANCE = "United States", "France"
# Les revenus d'une banque, d'un assureur ou d'une foncière ne se lisent pas comme des ventes.
_WITHOUT_SALES = frozenset({"Financials", "Real Estate"})
_EUROPE = frozenset(
    (
        "Austria",
        "Belgium",
        "Bulgaria",
        "Croatia",
        "Cyprus",
        "Czech Republic",
        "Denmark",
        "Estonia",
        "Finland",
        "Germany",
        "Gibraltar",
        "Greece",
        "Guernsey",
        "Hungary",
        "Iceland",
        "Ireland",
        "Isle of Man",
        "Italy",
        "Jersey",
        "Latvia",
        "Liechtenstein",
        "Lithuania",
        "Luxembourg",
        "Malta",
        "Monaco",
        "Netherlands",
        "Norway",
        "Poland",
        "Portugal",
        "Romania",
        "Slovakia",
        "Slovenia",
        "Spain",
        "Sweden",
        "Switzerland",
        "United Kingdom",
    )
)
_ASIA = frozenset(
    (
        "Cambodia",
        "China",
        "Hong Kong",
        "India",
        "Indonesia",
        "Japan",
        "Macau",
        "Malaysia",
        "Philippines",
        "Singapore",
        "South Korea",
        "Taiwan",
        "Thailand",
        "Vietnam",
    )
)
_THEME_OF_INDUSTRY = {
    "IT Services": Theme.SOFTWARE,
    "Software": Theme.SOFTWARE,
    "Air Freight & Logistics": Theme.TRANSPORT,
    "Automobile Components": Theme.TRANSPORT,
    "Automobiles": Theme.TRANSPORT,
    "Ground Transportation": Theme.TRANSPORT,
    "Marine Transportation": Theme.TRANSPORT,
    "Passenger Airlines": Theme.TRANSPORT,
    "Transportation Infrastructure": Theme.TRANSPORT,
}
_THEME_OF_SECTOR = {
    "Communication Services": Theme.MEDIA,
    "Consumer Discretionary": Theme.CONSUMER,
    "Consumer Staples": Theme.CONSUMER,
    "Energy": Theme.ENERGY,
    "Health Care": Theme.HEALTH,
    "Industrials": Theme.INDUSTRY,
    "Information Technology": Theme.ELECTRONICS,
    "Materials": Theme.MATERIALS,
    "Utilities": Theme.ENERGY,
}


def read_candidates(
    key: str,
    directory: Path,
    today: date,
    report: SourceReport,
    dollars: Mapping[date, float],
    without_isin: Collection[str],
    new_york: dict[str, Listing],
) -> list[Candidate]:
    """Réunit les sociétés qui ont un cours, avec les comptes de celles qui ont chuté.

    Args:
        key: Clé du compte Sparcero.
        directory: Fichiers de cette nuit et des précédentes.
        today: Jour en cours.
        report: Compte rendu à remplir.
        dollars: Dollars pour un euro, par jour ouvré. Les comptes des actions qui n'ont chuté que
            dans cette devise sont demandés aussi.
        without_isin: Codes en bourse des titres de New York dont la SEC ne donne pas l'ISIN.
        new_york: À remplir avec ces titres et leurs cours, par numéro de la SEC. C'est fait avant
            de demander les comptes, dont ils n'ont pas besoin : un refus ne les fait pas perdre.

    Raises:
        DownloadError: Sparcero ne répond pas, ou les demandes du jour sont épuisées.
        ValueError: Une réponse ou un fichier ne se lit pas, ou il manque trop de cours.
    """
    american = read_json(directory / AMERICAN_QUARTERS.file_name())
    companies = download_profiles(key)
    profiles = {p.isin: p for p in companies if _is_wanted(p, american)}
    titles = _find_titles(companies, american, without_isin)
    listings = _read_listings(key, profiles | titles, today, report)
    found = {str(p.cik): listings.pop(isin) for isin, p in titles.items() if isin in listings}
    if len(listings) < _FEWEST_PRICED:
        raise ValueError(f"seulement {len(listings)} sociétés avec un cours")
    new_york.update(found)
    report.measure(new_york_asked=len(titles), new_york_priced=len(found))
    candidates = {
        isin: Candidate(
            isin,
            profiles[isin].name,
            "",
            StatementHistory(),
            (listing,),
            abroad=_describe(profiles[isin]),
        )
        for isin, listing in listings.items()
    }
    asked = _choose(candidates, _waiting(directory, today), today, dollars)
    accounts = download_half_years(key, asked, today, report)
    official = _official_accounts(directory, [profiles[isin] for isin in accounts])
    reports, announcements = _french_documents(
        [isin for isin in accounts if profiles[isin].country == _FRANCE], today, report
    )
    for isin, filed in accounts.items():
        if problem := _contradiction(filed.accounts, official.get(isin)):
            report.reject(isin, problem)
            continue
        ends = filed.accounts.periods[0].end
        out = [document for document in reports.get(isin, ()) if document.published > ends]
        if out:
            # Le premier document sorti après la fin du semestre, et non une reprise plus tardive.
            first = min(out, key=lambda document: document.published)
            filed = replace(filed, filing=Filing(first.published, first.url))
        candidates[isin] = replace(
            candidates[isin],
            history=prepare_history(None, filed, today, StatementKind.HALF_YEAR),
            announcements=tuple(
                Announcement(document.published, "", document.url)
                for document in announcements.get(isin, ())
            ),
        )
    return list(candidates.values())


def _is_wanted(profile: Profile, american: Collection[str]) -> bool:
    """Laisse de côté les sociétés déjà cherchées par trimestre, avec les comptes de la SEC."""
    return (
        profile.country != _AMERICA
        and profile.sector not in _WITHOUT_SALES
        and str(profile.cik) not in american
    )


def _find_titles(
    companies: Sequence[Profile], american: Mapping[str, Any], without_isin: Collection[str]
) -> dict[str, Profile]:
    """Titres de New York que cette liste est seule à nommer, par code ISIN.

    La SEC et Sparcero doivent donner à la société le même numéro et le même code en bourse : un
    ancien ISIN reste parfois dans la liste. Une société ou un titre qui y est deux fois est laissé.
    """
    numbers = Counter(p.cik for p in companies)
    isins = Counter(p.isin for p in companies)
    return {
        p.isin: p
        for p in companies
        if p.ticker in without_isin
        and p.ticker in american.get(str(p.cik), {}).get("tickers", ())
        and numbers[p.cik] == isins[p.isin] == 1
    }


def _describe(profile: Profile) -> Abroad:
    regions = {_FRANCE: Region.FRANCE} | dict.fromkeys(_EUROPE, Region.EUROPE)
    regions |= dict.fromkeys(_ASIA, Region.ASIA)
    theme = _THEME_OF_INDUSTRY.get(profile.industry) or _THEME_OF_SECTOR.get(profile.sector)
    return Abroad(
        regions.get(profile.country, Region.ELSEWHERE),
        profile.country,
        profile.industry,
        theme or Theme.OTHER,
    )


def _read_listings(
    key: str, profiles: Mapping[str, Profile], today: date, report: SourceReport
) -> dict[str, Listing]:
    prices: dict[str, dict[date, TradedPrice]] = defaultdict(dict)
    for price in download_prices(key, profiles, today - _PRICES, today, report):
        prices[price.isin][price.day] = TradedPrice(price.close, price.turnover)
    return {isin: Listing(profiles[isin].ticker, isin, days) for isin, days in prices.items()}


def _waiting(directory: Path, today: date) -> list[str]:
    """Idées déjà sorties dont les comptes suivants ne sont pas connus : à demander d'abord."""
    path = directory / IDEAS.file_name()
    if not path.exists():
        return []
    try:
        books = read_books(read_json(path), today)
    except UnreadableIdeas as error:
        raise ValueError(str(error)) from error
    return [
        idea.company
        for book in books.values()
        for idea in book.tracked
        if is_valid_isin(idea.company)
        and idea.next_period_end is None
        and today - idea.found_on < FOLLOWED
    ]


def _choose(
    candidates: Mapping[str, Candidate],
    waiting: Iterable[str],
    today: date,
    dollars: Mapping[date, float],
) -> list[str]:
    """Sociétés dont demander les comptes : les idées en attente, puis les chutes, sans dépasser."""
    traded = {}
    for isin, candidate in candidates.items():
        declines = (
            read_decline(known, today)
            for known in (candidate, convert_candidate(candidate, dollars))
        )
        if any(decline is not None and has_fallen(decline) for decline in declines):
            prices = candidate.listings[0].prices.items()
            traded[isin] = sum(p.turnover for day, p in prices if day >= today - _RECENT_TRADES)
    fallen = sorted(traded, key=lambda isin: -traded[isin])
    known = [isin for isin in waiting if isin in candidates]
    return list(dict.fromkeys((*known, *fallen)))[:MOST_COMPANIES]


def _official_accounts(directory: Path, profiles: Sequence[Profile]) -> dict[str, CompanyAccounts]:
    """Comptes annuels officiels de ces sociétés, déjà lus en France ou à la SEC."""
    french = read_json(directory / FRENCH_ACCOUNTS.file_name())
    american = read_json(directory / AMERICAN_ACCOUNTS.file_name())
    found = {}
    for profile in profiles:
        entry = french.get(profile.isin) or american.get(str(profile.cik))
        if entry is None:
            continue
        try:
            found[profile.isin] = read_company(profile.isin, entry).filed.accounts
        except UnreadableAccounts as error:
            raise ValueError(str(error)) from error
    return found


def _contradiction(halves: CompanyAccounts, official: CompanyAccounts | None) -> str:
    """Compare le dernier exercice officiel à ses deux semestres, vide si rien ne cloche.

    Un exercice plus ancien a pu être corrigé depuis, sans que personne se soit trompé. La réponse
    finit dans le rapport de qualité, qui est public : aucun chiffre de Sparcero n'y figure, ni
    l'écart exact, qui permettrait de le retrouver.
    """
    if official is None or official.currency != halves.currency or not official.periods:
        return ""
    year = official.periods[0]
    parts = [
        half.figures.get(Figure.REVENUE)
        for half in halves.periods
        if half.start >= year.start - _SAME_DAY and half.end <= year.end + _SAME_DAY
    ]
    sales = year.figures.get(Figure.REVENUE)
    known = [part for part in parts if part is not None]
    if not sales or len(known) < _HALVES_IN_A_YEAR or len(known) < len(parts):
        return ""
    gap = abs(sum(known) / sales - 1)
    if gap <= _LARGEST_GAP:
        return ""
    return f"exercice {year.end} : plus de {_LARGEST_GAP:.0%} d'écart avec les ventes officielles"


def _french_documents(
    isins: Collection[str], today: date, report: SourceReport
) -> tuple[dict[str, list[french_accounts.Filing]], dict[str, list[french_accounts.Filing]]]:
    """Rapports et annonces des sociétés françaises. Sans eux, l'idée reste, sans son lien."""
    kinds = (french_accounts.HALF_YEAR_REPORTS, french_accounts.ANNOUNCEMENTS)
    try:
        found = [french_accounts.list_documents(isins, kind, today - _DOCUMENTS) for kind in kinds]
    except (DownloadError, ValueError) as error:
        report.miss(f"documents français absents : {error}")
        return {}, {}
    reports, announcements = (_by_company(documents) for documents in found)
    return reports, announcements


def _by_company(
    documents: Iterable[french_accounts.Filing],
) -> dict[str, list[french_accounts.Filing]]:
    found: dict[str, list[french_accounts.Filing]] = defaultdict(list)
    for document in documents:
        found[document.isin].append(document)
    return found
