"""De quoi faire la fiche d'une société : ses comptes, ceux de ses semblables, et leurs cours.

Un PC télécharge le répertoire de toutes les sociétés, puis les comptes de tout un métier. La
demande ne dit donc jamais quelle société intéresse la personne.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from modules.portfolio.adapters.published_accounts import UnreadableAccounts, read_company
from modules.portfolio.adapters.published_file import Download, PublishedFile, portfolio_dir
from modules.portfolio.adapters.published_groups import (
    UnreadableGroup,
    read_member,
    same_business,
)
from modules.portfolio.adapters.published_quotes import FRENCH_GROUP, read_directory
from modules.portfolio.adapters.shared_feeds import SharedFeed
from modules.portfolio.entities.listed_company import CompanyDirectory, ListedCompany
from modules.portfolio.entities.profile import CompanyRecord
from modules.portfolio.entities.quote import ExchangeRate, Quote
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.use_cases.prepare_statements import prepare_history
from shared.web_file import web_file

_DIRECTORY = "company-directory"
_AMERICAN, _FRENCH = "accounts-us", "accounts"
# Les cours, et la preuve des divisions d'actions, viennent de ces sources.
_CREDITED = ("sparcero_prices", "euronext_prices", "sec_reference_prices", "ecb_rates")
_RATE_SOURCE = "ecb_rates"

Accounts = Mapping[str, Any]


class UnreadableCompany(ValueError):
    """Les comptes de cette société manquent, ou ne se lisent pas."""


@dataclass(frozen=True)
class CompanyFile:
    """Tout ce qu'il faut pour la fiche d'une société.

    Attributes:
        record: La société.
        others: Celles qui font le même métier.
    """

    record: CompanyRecord
    others: tuple[CompanyRecord, ...]


class CompanyFeed:
    """Le répertoire des sociétés et leurs comptes, en ligne et sur ce PC."""

    def __init__(self, directory: Path | None = None, download: Download = web_file) -> None:
        """Prépare le dossier de leurs copies. Ne télécharge rien.

        Args:
            directory: Où les garder (`<données d'Iris>/portfolio` par défaut).
            download: Va chercher une adresse, sans dépasser une taille.
        """
        self._folder = directory if directory is not None else portfolio_dir()
        self._download = download
        self.directory: SharedFeed[CompanyDirectory] = SharedFeed(
            PublishedFile(_DIRECTORY, _CREDITED, self._folder / _DIRECTORY, download),
            read_directory,
        )

    def accounts(self, group: str) -> SharedFeed[Accounts]:
        """Comptes de toutes les sociétés d'un métier.

        Args:
            group: Ce métier, tel que le dit le répertoire.
        """
        is_french = group == FRENCH_GROUP
        dataset = _FRENCH if is_french else f"{_AMERICAN}-{group}"
        credited = "french_accounts" if is_french else "sec_accounts"
        file = PublishedFile(dataset, (credited,), self._folder / dataset, self._download)
        return SharedFeed(file, _read_accounts)


def _read_accounts(content: Any, _today: date) -> Accounts:
    # Chaque société est vérifiée au moment de la lire : neuf cents d'un coup prendraient longtemps.
    if not isinstance(content, dict):
        raise UnreadableCompany("comptes d'une forme inattendue")
    return content


def gather_company(
    company: ListedCompany, code: str, accounts: Accounts, directory: CompanyDirectory, today: date
) -> CompanyFile:
    """Réunit une société et ses semblables, chacune avec son dernier cours.

    Args:
        company: La société.
        code: Titre qui intéresse la personne : une société en a parfois plusieurs. Son cours est
            alors celui qui sert.
        accounts: Comptes de son métier.
        directory: Répertoire de toutes les sociétés.
        today: Jour du calcul.

    Raises:
        UnreadableCompany: Ses comptes manquent, ou ceux d'une semblable sont abîmés.
    """

    def favourite(other: str) -> Quote | None:
        known = directory.companies.get(other)
        return next(iter(known.quotes.values()), None) if known else None

    read = _read_french if company.group == FRENCH_GROUP else read_member
    try:
        record = read(company.company, accounts, today)
        names = _others(company, accounts)
        others = tuple(
            with_quote(read(name, accounts, today), favourite(name), directory) for name in names
        )
    except (UnreadableGroup, UnreadableAccounts) as error:
        raise UnreadableCompany(str(error)) from error
    quote = company.quotes.get(code) or favourite(company.company)
    return CompanyFile(with_quote(record, quote, directory), others)


def with_quote(
    record: CompanyRecord, quote: Quote | None, directory: CompanyDirectory
) -> CompanyRecord:
    """Ajoute son cours à une société, et le taux de change qui le ramène à ses comptes.

    Args:
        record: La société.
        quote: Le cours d'un de ses titres, `None` s'il n'y en a pas.
        directory: Répertoire d'où il vient.
    """
    if quote is None:
        return record
    return replace(record, quote=quote, rate=_rate(record, quote, directory.rates))


def _others(company: ListedCompany, accounts: Accounts) -> tuple[str, ...]:
    if company.group == FRENCH_GROUP:
        return tuple(other for other in accounts if other != company.company)
    return same_business(company.company, accounts)


def _read_french(company: str, accounts: Accounts, today: date) -> CompanyRecord:
    entry = accounts.get(company)
    if not isinstance(entry, Mapping):
        raise UnreadableGroup(f"{company} : absente")
    known = read_company(company, entry)
    return CompanyRecord(company, known.name, prepare_history(known.filed, None, today))


def _rate(record: CompanyRecord, quote: Quote, rates: RateBook) -> ExchangeRate | None:
    """Taux pour ramener le cours à la devise des comptes."""
    statements = (*record.history.years, *record.history.quarters)
    day = rates.published_on(quote.day)
    if not statements or day is None or statements[0].currency == quote.currency:
        return None
    target = statements[0].currency
    change = rates.change(quote.currency, target, day)
    if change is None:
        return None
    return ExchangeRate(quote.currency, target, Decimal(repr(change)), day, _RATE_SOURCE)
