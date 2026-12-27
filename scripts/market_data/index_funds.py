"""Compare les ETF qui suivent le même indice, et dit combien valent les sociétés de cet indice.

Rien n'est téléchargé ici : la liste des titres, un an de cours, le contenu des indices et les
comptes des sociétés viennent d'être lus. Le calcul est fait une fois pour tout le monde.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path

from modules.portfolio.adapters.published_accounts import UnreadableAccounts
from modules.portfolio.adapters.published_contents import read_contents
from modules.portfolio.adapters.published_groups import (
    UnreadableGroup,
    read_french_member,
    read_member,
)
from modules.portfolio.adapters.published_histories import read_histories
from modules.portfolio.adapters.published_index_funds import write_index_funds
from modules.portfolio.adapters.published_quotes import FRENCH_GROUP, read_directory
from modules.portfolio.adapters.published_rates import read_rates
from modules.portfolio.entities.fund_contents import IndexContents
from modules.portfolio.entities.index_fund import IndexFundBook, Likeness
from modules.portfolio.entities.listed_company import CompanyDirectory, ListedCompany
from modules.portfolio.entities.security import Income, Security, SecurityKind
from modules.portfolio.use_cases.compare_funds import compare_funds
from modules.portfolio.use_cases.price_index import earnings_yield, price_index
from modules.portfolio.use_cases.quote_company import with_quote
from scripts.market_data.datasets import (
    COMPANY_DIRECTORY,
    COMPANY_GROUPS,
    EXCHANGE_RATES,
    FRENCH_ACCOUNTS,
    FUND_CONTENTS,
    HISTORIES,
    INDEX_FUNDS,
    SECURITIES,
)
from scripts.market_data.publish import read_json, read_rows, write_json
from scripts.market_data.run_report import SourceReport

# Le 27 décembre 2026, 428 ETF avaient un indice reconnu et un cours. Bien moins, et il manque un
# fichier.
_FEWEST = 150


def prepare_index_funds(directory: Path, today: date, report: SourceReport) -> None:
    """Écrit la comparaison des ETF et le prix des indices.

    Args:
        directory: Fichiers de cette nuit et des précédentes.
        today: Date du jour.
        report: Compte rendu à remplir.

    Raises:
        ValueError: Un fichier manque ou est abîmé, ou trop peu d'ETF sont reconnus.
    """
    prices = read_histories(read_json(directory / HISTORIES.file_name()), today)
    rates = read_rates(read_json(directory / EXCHANGE_RATES.file_name()), today)
    funds = compare_funds(_listed_funds(directory), prices, rates)
    if len(funds) < _FEWEST:
        raise ValueError(f"{len(funds)} ETF reconnus seulement")
    contents = read_contents(read_json(directory / FUND_CONTENTS.file_name()), today).indexes
    yields = _yields(directory, contents.values(), today)
    priced = {code: price_index(known, yields) for code, known in contents.items()}
    kept = {code: price for code, price in priced.items() if price is not None}
    book = IndexFundBook(prices.until, funds, kept)
    write_json(directory / INDEX_FUNDS.file_name(), write_index_funds(book))
    found = [fund.likeness for fund in funds.values()]
    report.measure(
        funds=len(funds),
        compared=found.count(Likeness.ALIKE) + found.count(Likeness.APART),
        hidden_hedges=found.count(Likeness.HEDGED),
        priced_indexes=len(kept),
    )


def _listed_funds(directory: Path) -> Iterable[Security]:
    return (
        Security(
            row["isin"], row["name"], SecurityKind.FUND, Income(row["income"]), int(row["places"])
        )
        for row in read_rows(directory, SECURITIES)
        if row["kind"] == SecurityKind.FUND
    )


def _yields(directory: Path, indexes: Iterable[IndexContents], today: date) -> dict[str, float]:
    """Bénéfice d'un an pour un euro d'action, pour chaque société de ces indices."""
    companies = read_directory(read_json(directory / COMPANY_DIRECTORY.file_name()), today)
    wanted = {
        isin: known
        for contents in indexes
        for company in contents.largest
        for isin in company.isins
        if (known := companies.find(isin)) is not None and known.quotes
    }
    groups: defaultdict[str, dict[str, ListedCompany]] = defaultdict(dict)
    for known in wanted.values():
        groups[known.group][known.company] = known
    found: dict[str, float] = {}
    for group, members in groups.items():
        found |= _yields_of_group(directory, group, members, companies, today)
    return {isin: found[known.company] for isin, known in wanted.items() if known.company in found}


def _yields_of_group(
    directory: Path,
    group: str,
    members: Mapping[str, ListedCompany],
    companies: CompanyDirectory,
    today: date,
) -> dict[str, float]:
    is_french = group == FRENCH_GROUP
    name = FRENCH_ACCOUNTS.file_name() if is_french else COMPANY_GROUPS.file_name(group)
    accounts, read = read_json(directory / name), read_french_member if is_french else read_member
    found = {}
    for company, listed in members.items():
        try:
            record = read(company, accounts, today)
        except (UnreadableGroup, UnreadableAccounts):
            # Une société de moins : la part couverte le dira.
            continue
        quote = next(iter(listed.quotes.values()))
        earned = earnings_yield(with_quote(record, quote, companies.rates), today)
        if earned is not None:
            found[company] = earned
    return found
