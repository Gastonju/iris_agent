"""Contrôle du contenu des fichiers JSON : identité, dates, devise, montants, provenance.

Un fichier peut être lisible et faux. Chaque famille a donc son contrôle, qui dit pour chaque
société, ou pour chaque jour d'annonces, ce qui interdit de la publier. Il se fait deux fois : à
l'écriture, pour ne laisser de côté que la société en cause, puis sur le fichier terminé.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import partial
from itertools import pairwise
from typing import Any

from modules.portfolio.adapters.published_accounts import UnreadableAccounts
from modules.portfolio.adapters.published_contents import UnreadableContents, read_contents
from modules.portfolio.adapters.published_economy import UnreadableEconomy, read_economy
from modules.portfolio.adapters.published_filings import UnreadableFilings, read_filings
from modules.portfolio.adapters.published_groups import UnreadableGroup, read_member
from modules.portfolio.adapters.published_histories import UnreadableHistories, read_histories
from modules.portfolio.adapters.published_holders import UnreadableHolders, read_holders
from modules.portfolio.adapters.published_ideas import UnreadableIdeas, read_books
from modules.portfolio.adapters.published_index_funds import (
    UnreadableIndexFunds,
    read_index_funds,
)
from modules.portfolio.adapters.published_insiders import UnreadableInsiders, read_insiders
from modules.portfolio.adapters.published_news import UnreadableNews, read_news
from modules.portfolio.adapters.published_quotes import UnreadableDirectory, read_directory
from modules.portfolio.adapters.published_rates import UnreadableRates, read_rates
from modules.portfolio.adapters.published_trends import UnreadableTrends, read_trends
from modules.portfolio.adapters.published_young import UnreadableYoungCompanies, read_young
from modules.portfolio.entities.accounting_standard import (
    IFRS,
    US_GAAP,
    US_GAAP_QUARTERS,
    AccountingStandard,
)
from modules.portfolio.entities.company_accounts import (
    AVERAGES,
    COUNTED_IN_SHARES,
    NEVER_NEGATIVE,
    CompanyAccounts,
    Figure,
    FiscalPeriod,
    Rejection,
)
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.use_cases.build_quarters import (
    LONGEST_QUARTER_DAYS,
    SHORTEST_QUARTER_DAYS,
)
from modules.portfolio.use_cases.check_accounts import find_problems
from scripts.market_data import french_accounts
from scripts.market_data.sec import Deposit

Check = Callable[[Mapping[str, Any], date], dict[str, str]]
"""Ce qui ne va pas dans un fichier, par société ou par jour. Vide si tout est publiable."""

SCOPE = "consolidated"
# Version de la lecture des rapports, à augmenter quand elle y cherche de nouveaux chiffres.
READING = 2
_COMPANY_FIELDS = {
    "name",
    "tickers",
    "published",
    "source",
    "currency",
    "standard",
    "scope",
    "tags",
    "periods",
}
_PERIOD_FIELDS = {"start", "end", "figures"}
_PERIOD_DETAILS = {
    "tags",
    "derived",
    "restated",
    "rejected",
    "comparative",
    "source",
    "published",
}
_CALCULATION_FIELDS = {"whole", "minus", "figures", "verified"}
_RELEASE_FIELDS = {
    "company",
    "name",
    "tickers",
    "accepted",
    "sector",
    "source",
    "headline",
    "highlights",
    "outlook",
}
_CURRENCY = re.compile(r"[A-Z]{3}")
_CIK = re.compile(r"[1-9]\d{0,9}")
_SECTOR = re.compile(r"(\d{3,4})?")
_FILING = re.compile(r"\d{10}-\d\d-\d{6}")
_FILING_PAGE = re.compile(r".*/(\d{10}-\d\d-\d{6})-index\.htm")
_ACCEPTED = "%Y%m%d%H%M%S"
# Des sociétés ferment leurs comptes un samedi : la date écrite varie de quelques jours.
_GAP_DAYS = 7


@dataclass(frozen=True)
class _Kind:
    """Ce qui distingue une famille de comptes d'une autre."""

    standards: tuple[AccountingStandard, ...]
    is_company: Callable[[str], bool]
    is_source: Callable[[str, str], bool]
    listed: bool
    quarterly: bool = False


def _is_cik(text: str) -> bool:
    return bool(_CIK.fullmatch(text))


def _is_filing_of(company: str, address: str) -> bool:
    """Vrai pour la page d'un dépôt fait par cette société-là, écrite comme la SEC l'écrit."""
    found = _FILING_PAGE.fullmatch(address)
    return found is not None and Deposit(int(company), "", found[1], date.min).page == address


def _is_french_file(_company: str, address: str) -> bool:
    return address.startswith(f"https://{french_accounts.FILE_HOST}/")


_FRENCH_YEARS = _Kind((IFRS,), is_valid_isin, _is_french_file, listed=False)
_AMERICAN_YEARS = _Kind((US_GAAP, IFRS), _is_cik, _is_filing_of, listed=True)
_AMERICAN_QUARTERS = _Kind((US_GAAP_QUARTERS,), _is_cik, _is_filing_of, listed=True, quarterly=True)


def check_french_years(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle les comptes annuels français, rangés par code ISIN."""
    return _problems(content, partial(_check_company, _FRENCH_YEARS, today))


def check_american_years(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle les comptes annuels américains, rangés par numéro de la SEC."""
    return _problems(content, partial(_check_company, _AMERICAN_YEARS, today))


def check_american_quarters(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle les comptes trimestriels américains, rangés par numéro de la SEC."""
    return _problems(content, partial(_check_company, _AMERICAN_QUARTERS, today))


def check_company_groups(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle les comptes d'un métier, en les relisant comme le fera l'application."""
    found = {}
    for company in content:
        try:
            read_member(company, content, today)
        except (UnreadableGroup, UnreadableAccounts) as error:
            found[company] = str(error)
    return found


def check_company_directory(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle le répertoire des sociétés, en le relisant comme le fera l'application."""
    try:
        read_directory(content, today)
    except UnreadableDirectory as error:
        return {"directory": str(error)}
    return {}


def check_releases(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle les annonces de résultats, rangées par jour."""
    seen: set[str] = set()
    return _problems(content, partial(_check_release_day, today, seen))


def check_events(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle les déclarations à la SEC, en les relisant comme le fera la recherche des idées."""
    try:
        read_filings(content, today)
    except UnreadableFilings as error:
        return {"events": str(error)}
    return {}


def check_ideas(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle le fichier d'idées, en le relisant comme le fera l'application."""
    try:
        read_books(content, today)
    except UnreadableIdeas as error:
        return {"ideas": str(error)}
    return {}


def count_tracked_ideas(content: Mapping[str, Any]) -> int:
    """Nombre d'idées au bilan, toutes devises comprises : il ne baisse jamais d'une nuit à l'autre.

    Args:
        content: Fichier d'idées déjà contrôlé. Sa première version n'a qu'un bilan, sans devise.
    """
    books = content["books"].values() if "books" in content else (content,)
    return sum(len(book["tracked"]) for book in books)


def check_trends(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle le fichier des tendances, en le relisant comme le fera l'application."""
    try:
        read_trends(content, today)
    except UnreadableTrends as error:
        return {"trends": str(error)}
    return {}


def check_news(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle le fichier de la presse, en le relisant comme le fera l'application."""
    try:
        read_news(content, today)
    except UnreadableNews as error:
        return {"news": str(error)}
    return {}


def check_economy(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle le fichier de l'économie, en le relisant comme le fera l'application."""
    try:
        read_economy(content, today)
    except UnreadableEconomy as error:
        return {"economy": str(error)}
    return {}


def check_young_companies(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle les jeunes sociétés, en les relisant comme le fera l'application."""
    try:
        read_young(content, today)
    except UnreadableYoungCompanies as error:
        return {"young": str(error)}
    return {}


def check_fund_contents(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle le contenu des indices, en le relisant comme le fera l'application."""
    try:
        read_contents(content, today)
    except UnreadableContents as error:
        return {"fund_contents": str(error)}
    return {}


def check_insiders(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle les opérations des dirigeants, en les relisant comme le fera l'application."""
    try:
        read_insiders(content, today)
    except UnreadableInsiders as error:
        return {"insiders": str(error)}
    return {}


def check_holders(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle les grands gérants, en les relisant comme le fera l'application."""
    try:
        read_holders(content, today)
    except UnreadableHolders as error:
        return {"holders": str(error)}
    return {}


def count_followed_companies(content: Mapping[str, Any]) -> int:
    """Nombre de sociétés d'un fichier déjà contrôlé."""
    return len(content["companies"])


def check_index_funds(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle les ETF comparés, en les relisant comme le fera l'application."""
    try:
        read_index_funds(content, today)
    except UnreadableIndexFunds as error:
        return {"index_funds": str(error)}
    return {}


def count_indexes(content: Mapping[str, Any]) -> int:
    """Nombre d'indices d'un fichier déjà contrôlé."""
    return len(content["book"]["indexes"])


def check_rates(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle les taux de change, en les relisant comme le fera l'application."""
    try:
        read_rates(content, today)
    except UnreadableRates as error:
        return {"rates": str(error)}
    return {}


def check_histories(content: Mapping[str, Any], today: date) -> dict[str, str]:
    """Contrôle les cours de chaque semaine, en les relisant comme le fera l'application."""
    try:
        read_histories(content, today)
    except UnreadableHistories as error:
        return {"histories": str(error)}
    return {}


def filing_number(address: str) -> str:
    """Numéro du dépôt dont voici la page à la SEC.

    Raises:
        ValueError: Ce n'est pas la page d'un dépôt.
    """
    found = _FILING_PAGE.fullmatch(address)
    if found is None:
        raise ValueError("adresse du dépôt inattendue")
    return found[1]


def check_release(row: Mapping[str, Any], day: date) -> None:
    """Contrôle une annonce.

    Args:
        row: Annonce, telle qu'elle est publiée.
        day: Jour du registre où elle figure.

    Raises:
        ValueError: Elle n'est pas publiable.
    """
    _require(set(row) == _RELEASE_FIELDS, "champs inattendus")
    _require(_is_cik(row["company"]), "société inconnue")
    _require(_is_filing_of(row["company"], row["source"]), "adresse du dépôt inattendue")
    _require(_is_text(row["name"]) and _are_tickers(row["tickers"]), "nom ou code absent")
    _require(bool(_SECTOR.fullmatch(row["sector"])), "activité inattendue")
    # Une annonce faite d'un seul tableau n'a qu'un titre.
    _require(_is_text(row["headline"]), "titre absent")
    _require(type(row["highlights"]) is type(row["outlook"]) is str, "texte illisible")
    accepted = datetime.strptime(row["accepted"], _ACCEPTED)
    _require(accepted.strftime(_ACCEPTED) == row["accepted"], "heure de dépôt illisible")
    _require(accepted.date() <= day, "reçue après le jour du registre")


def _problems(
    content: Mapping[str, Any], check: Callable[[str, Mapping[str, Any]], None]
) -> dict[str, str]:
    found = {}
    for key, entry in content.items():
        try:
            check(key, entry)
        except ValueError as error:
            found[key] = str(error)
        except (LookupError, TypeError, AttributeError, OverflowError) as error:
            found[key] = f"forme inattendue ({type(error).__name__})"
    return found


def _require(correct: bool, problem: str) -> None:
    if not correct:
        raise ValueError(problem)


def _check_company(kind: _Kind, today: date, company: str, entry: Mapping[str, Any]) -> None:
    # Les comptes lus par une version plus ancienne restent valables : ils n'ont pas `reading`.
    _require(set(entry) - {"reading"} == _COMPANY_FIELDS, "champs inattendus")
    reading = entry.get("reading", 1)
    _require(type(reading) is int and 1 <= reading <= READING, "version de lecture inconnue")
    _require(kind.is_company(company), "code de société impossible")
    _require(_is_text(entry["name"]), "nom absent")
    _require(
        _are_tickers(entry["tickers"]) if kind.listed else entry["tickers"] == [], "codes boursiers"
    )
    _require(kind.is_source(company, entry["source"]), "adresse du rapport inattendue")
    _require(bool(_CURRENCY.fullmatch(entry["currency"])), "devise inconnue")
    _require(entry["scope"] == SCOPE, "périmètre inattendu")
    standard = next((s for s in kind.standards if s.name == entry["standard"]), None)
    if standard is None:
        raise ValueError("norme comptable inattendue")
    periods = [
        _read_period(row, entry["tags"], standard, kind.quarterly) for row in entry["periods"]
    ]
    _require(bool(periods), "aucune période")
    published = _day(entry["published"])
    _require(periods[0].end <= published <= today, "date de publication impossible")
    for newer, older in pairwise(periods):
        overlap = (older.end - newer.start).days
        _require(older.end < newer.end and overlap <= _GAP_DAYS, "périodes en double")
    if kind.quarterly:
        lengths = [(period.end - period.start).days for period in periods]
        usual = SHORTEST_QUARTER_DAYS <= min(lengths) and max(lengths) <= LONGEST_QUARTER_DAYS
        _require(usual, "durée anormale")
        annual_only = {"comparative", "source", "published"}
        _require(not any(annual_only & row.keys() for row in entry["periods"]), "champs inattendus")
        return
    _check_filings(kind, company, entry["periods"], published)
    if problems := find_problems(
        CompanyAccounts(entry["currency"], tuple(periods), standard.name), today
    ):
        raise ValueError(problems[0])


def _check_filings(
    kind: _Kind, company: str, rows: list[Mapping[str, Any]], published: date
) -> None:
    """Vérifie de quel rapport vient chaque exercice : le dernier, puis des rapports plus anciens.

    Raises:
        ValueError: La provenance d'un exercice manque, ou ses dates sont impossibles.
    """
    older = False
    for index, row in enumerate(rows):
        _require(("source" in row) == ("published" in row), "rapport d'origine incomplet")
        if "source" in row:
            older = True
            _require(index > 0, "rapport d'origine inattendu")
            _require(kind.is_source(company, row["source"]), "adresse du rapport inattendue")
            filed = _day(row["published"])
            # Un rapport corrigé sort parfois après celui de l'exercice suivant.
            _require(_day(row["end"]) <= filed <= published, "date de publication impossible")
        _require(not (older and "source" not in row), "exercice sans rapport d'origine")
        _require(
            row.get("comparative", False) is (index > 0 and not older),
            "exercice de comparaison mal noté",
        )


def _read_period(
    row: Mapping[str, Any],
    usual_tags: Mapping[str, str],
    standard: AccountingStandard,
    quarterly: bool,
) -> FiscalPeriod:
    """Relit une période publiée, et vérifie d'où vient chacun de ses chiffres.

    Raises:
        ValueError: Un chiffre est impossible, ou sa provenance manque.
    """
    _require(set(row) >= _PERIOD_FIELDS, "période incomplète")
    _require(set(row) <= _PERIOD_FIELDS | _PERIOD_DETAILS, "champs inattendus")
    start, end = _day(row["start"]), _day(row["end"])
    figures = {Figure(name): _number(value) for name, value in row["figures"].items()}
    _require(bool(figures), "période sans aucun chiffre")
    names = {**standard.flows, **standard.balances}
    tags = {**usual_tags, **row.get("tags", {})}
    for figure, value in figures.items():
        _require(tags.get(figure) in names.get(figure, ()), f"{figure} : provenance inconnue")
        _require(value >= 0 or figure not in NEVER_NEGATIVE, f"{figure} : négatif")
    _require(all(figures.get(figure) != 0 for figure in COUNTED_IN_SHARES), "aucune action")
    rejected = {Figure(name): Rejection(why) for name, why in row.get("rejected", {}).items()}
    _require(not rejected.keys() & figures.keys(), "chiffre à la fois montré et refusé")
    restated = row.get("restated", [])
    _require(set(restated) <= figures.keys(), "correction d'un chiffre absent")
    derived = row.get("derived", [])
    _require(quarterly or not (derived or restated), "un exercice ne se calcule pas")
    _check_calculations(derived, start, end, figures, standard)
    return FiscalPeriod(start, end, figures, rejected=rejected)


def _check_calculations(
    derived: list[Mapping[str, Any]],
    start: date,
    end: date,
    figures: Mapping[Figure, float],
    standard: AccountingStandard,
) -> None:
    """Vérifie que les chiffres calculés sont bien l'année moins son début, et rien d'autre.

    Raises:
        ValueError: Le calcul annoncé ne donne pas cette période, ou pas ce chiffre.
    """
    computed: list[str] = []
    for calculation in derived:
        _require(set(calculation) == _CALCULATION_FIELDS, "calcul mal décrit")
        whole, minus = ([_day(day) for day in calculation[name]] for name in ("whole", "minus"))
        _require(len(whole) == len(minus) == 2, "calcul mal décrit")
        rest_starts = minus[1] + timedelta(1)
        _require(
            whole[0] == minus[0] < minus[1] < whole[1] == end
            and abs((start - rest_starts).days) <= _GAP_DAYS,
            "calcul d'une autre période",
        )
        _require(
            set(calculation["verified"]) <= set(calculation["figures"]), "vérification sans calcul"
        )
        computed += calculation["figures"]
    _require(len(set(computed)) == len(computed), "chiffre calculé deux fois")
    # Une situation à une date, ou une moyenne, ne s'obtient pas par soustraction.
    possible = figures.keys() & (standard.flows.keys() - AVERAGES)
    _require(set(computed) <= possible, "chiffre qui ne se calcule pas")


def _check_release_day(today: date, seen: set[str], day: str, found: Mapping[str, Any]) -> None:
    _require(set(found) == {"missed", "releases"}, "champs inattendus")
    published = _day(day)
    _require(published <= today, "jour à venir")
    for row in found["releases"]:
        check_release(row, published)
    missed = found["missed"]
    _require(all(_FILING.fullmatch(number) for number in missed), "numéro de dépôt inattendu")
    numbers = [*missed, *(filing_number(row["source"]) for row in found["releases"])]
    _require(
        len(set(numbers)) == len(numbers) and not seen.intersection(numbers), "dépôt en double"
    )
    seen.update(numbers)


def _day(text: str) -> date:
    day = date.fromisoformat(text)
    _require(day.isoformat() == text, "date mal écrite")
    return day


def _number(value: Any) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("montant illisible")
    return float(value)


def _is_text(value: Any) -> bool:
    return type(value) is str and bool(value.strip())


def _are_tickers(value: Any) -> bool:
    return type(value) is list and bool(value) and all(map(_is_text, value))
