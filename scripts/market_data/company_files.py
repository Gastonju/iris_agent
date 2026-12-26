"""Prépare de quoi faire la fiche d'une société : les comptes par métier, et le répertoire.

Rien n'est téléchargé ici. Les comptes américains de cette nuit tiennent dans deux gros fichiers :
ils sont rangés autrement, par grand métier, pour qu'un PC n'en prenne qu'un petit morceau. Les
comptes français ont déjà le leur. Le répertoire dit où est chaque société, et le dernier cours de
ses titres.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from modules.portfolio.adapters.published_companies import (
    CompanyOrigin,
    UnreadableCompanies,
    read_origins,
    read_share_kinds,
)
from modules.portfolio.adapters.published_groups import group_of, write_member
from modules.portfolio.adapters.published_prices import UnreadablePrices, latest_quotes, read_jumps
from modules.portfolio.adapters.published_quotes import FRENCH_GROUP, write_directory
from modules.portfolio.entities.corporate_action import PriceJump, Verdict
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.listed_company import ListedCompany
from modules.portfolio.entities.quote import Quote, ShareKind
from scripts.market_data.datasets import (
    AMERICAN_ACCOUNTS,
    AMERICAN_COMPANIES,
    AMERICAN_JUMPS,
    AMERICAN_QUARTERS,
    AMERICAN_SHARE_KINDS,
    AMERICAN_TICKERS,
    COMPANY_DIRECTORY,
    COMPANY_GROUPS,
    EURONEXT_PRICES,
    FRENCH_ACCOUNTS,
    SPARCERO_PRICES,
    Family,
)
from scripts.market_data.publish import read_json, read_rows, write_json
from scripts.market_data.run_report import SourceReport

# Au-delà, le titre ne s'échange presque plus, ou a quitté la bourse : sa fiche n'a pas de cours.
_OLDEST_QUOTE = timedelta(days=30)
# Le mois en cours et le précédent suffisent à le savoir.
_PRICE_FILES = 2
# Un taux de change sert jusqu'à une semaine après son jour.
_RATES_BEFORE_QUOTES = timedelta(days=7)
# Le 26 décembre 2026, 1 851 sociétés américaines avaient un cours récent en euros. Bien moins, et
# il manque un fichier.
_FEWEST_QUOTED = 800


def prepare_company_files(
    directory: Path, today: date, report: SourceReport, rates: Mapping[date, Mapping[str, float]]
) -> None:
    """Range les comptes par métier, et écrit le répertoire des sociétés.

    Args:
        directory: Fichiers de cette nuit et des précédentes.
        today: Date du jour.
        report: Compte rendu à remplir.
        rates: Unités de chaque devise pour un euro, par jour.

    Raises:
        ValueError: Un fichier manque ou ne se lit pas : ceux de la veille restent en ligne.
    """
    if not rates:
        raise ValueError("taux de change absents")
    try:
        origins = read_origins(read_rows(directory, AMERICAN_COMPANIES))
        groups = _group_accounts(directory, origins)
        members = {company: group for group, found in groups.items() for company in found}
        companies = [
            *_american_companies(directory, today, members, origins),
            *_french_companies(directory, today),
        ]
    except (UnreadableCompanies, UnreadablePrices) as error:
        raise ValueError(str(error)) from error
    if len(companies) < _FEWEST_QUOTED:
        raise ValueError(f"cours de {len(companies)} sociétés seulement")
    for group, found in groups.items():
        write_json(directory / COMPANY_GROUPS.file_name(group), found)
    since = today - _OLDEST_QUOTE - _RATES_BEFORE_QUOTES
    recent = {day: known for day, known in rates.items() if day >= since}
    write_json(directory / COMPANY_DIRECTORY.file_name(), write_directory(companies, recent))
    report.measure(companies=len(members), quoted=len(companies), groups=len(groups))


def _group_accounts(
    directory: Path, origins: Mapping[str, CompanyOrigin]
) -> dict[str, dict[str, Any]]:
    """Comptes de chaque société américaine, par grand métier."""
    years = read_json(directory / AMERICAN_ACCOUNTS.file_name())
    quarters = read_json(directory / AMERICAN_QUARTERS.file_name())
    if not years or not quarters:
        raise ValueError("comptes américains absents")
    groups: dict[str, dict[str, Any]] = defaultdict(dict)
    for company in years.keys() | quarters.keys():
        sic = origins.get(company, CompanyOrigin()).sic
        groups[group_of(sic)][company] = write_member(
            sic, years.get(company), quarters.get(company)
        )
    return dict(groups)


def _american_companies(
    directory: Path,
    today: date,
    groups: Mapping[str, str],
    origins: Mapping[str, CompanyOrigin],
) -> Iterator[ListedCompany]:
    kinds = read_share_kinds(read_rows(directory, AMERICAN_SHARE_KINDS))
    jumps = read_jumps(read_rows(directory, AMERICAN_JUMPS))
    # Un titre remplacé par un autre n'est plus celui de la société.
    tickers = {
        row["isin"]: (row["ticker"], row["company"])
        for row in read_rows(directory, AMERICAN_TICKERS)
        if not row["replaced_on"] and row["company"] in groups
    }
    known_jumps = {isin: _useful(jumps.get(ticker, ())) for isin, (ticker, _) in tickers.items()}
    quotes: dict[str, dict[str, Quote]] = defaultdict(dict)
    for isin, quote in _latest(directory, SPARCERO_PRICES, tickers.keys(), today, known_jumps):
        ticker, company = tickers[isin]
        country = origins.get(company, CompanyOrigin()).country
        is_one_share = kinds.get(ticker, ShareKind.UNCLEAR).is_one_share(country)
        quotes[company][isin] = replace(quote, one_share=is_one_share)
    for company, found in quotes.items():
        yield ListedCompany(company, groups[company], found)


def _french_companies(directory: Path, today: date) -> Iterator[ListedCompany]:
    """Sociétés françaises, rangées sous le code de leur action. Vide si leurs comptes manquent."""
    known = read_json(directory / FRENCH_ACCOUNTS.file_name())
    # Personne n'a cherché leurs divisions d'actions : la fiche le dira.
    quotes = dict(_latest(directory, EURONEXT_PRICES, known.keys(), today, None))
    for isin in known:
        found = {isin: quotes[isin]} if isin in quotes else {}
        yield ListedCompany(isin, FRENCH_GROUP, found)


def _useful(jumps: Iterable[PriceJump]) -> tuple[PriceJump, ...]:
    """Sauts qui changent le nombre d'actions, ou dont on ne sait pas s'ils le changent."""
    return tuple(jump for jump in jumps if jump.verdict is not Verdict.MARKET_MOVE)


def _latest(
    directory: Path,
    family: Family,
    wanted: Collection[str],
    today: date,
    jumps: Mapping[str, tuple[PriceJump, ...]] | None,
) -> Iterator[tuple[str, Quote]]:
    """Dernier cours en euros de chaque titre voulu, le plus échangé d'abord."""
    rows = [row for row in read_rows(directory, family, _PRICE_FILES) if row["isin"] in wanted]
    traded: dict[str, float] = defaultdict(float)
    for row in rows:
        traded[row["isin"]] += float(row["turnover"])
    quotes = latest_quotes(rows, Currency.EURO, jumps)
    for isin in sorted(quotes, key=lambda isin: (-traded[isin], isin)):
        if today - quotes[isin].day <= _OLDEST_QUOTE:
            yield isin, quotes[isin]
