"""De quoi faire la fiche d'une société : ses comptes, ceux de ses semblables, et leurs cours.

Un PC télécharge le répertoire de toutes les sociétés, ce que tous les dirigeants et tous les
grands fonds font de leurs actions, puis les comptes de tout un métier. La demande ne dit donc
jamais quelle société intéresse la personne.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from modules.portfolio.adapters.published_accounts import UnreadableAccounts
from modules.portfolio.adapters.published_file import Download, PublishedFile, portfolio_dir
from modules.portfolio.adapters.published_groups import (
    UnreadableGroup,
    read_french_member,
    read_member,
    same_business,
)
from modules.portfolio.adapters.published_holders import read_holders
from modules.portfolio.adapters.published_insiders import read_insiders
from modules.portfolio.adapters.published_quotes import FRENCH_GROUP, read_directory
from modules.portfolio.adapters.shared_feeds import Edition, SharedFeed
from modules.portfolio.entities.big_holder import HolderBook
from modules.portfolio.entities.insider_trade import InsiderBook
from modules.portfolio.entities.listed_company import CompanyDirectory, ListedCompany
from modules.portfolio.entities.profile import CompanyRecord
from modules.portfolio.entities.quote import Quote
from modules.portfolio.use_cases.quote_company import with_quote
from shared.web_file import web_file

_DIRECTORY = "company-directory"
_INSIDERS, _HOLDERS = "insider-trades", "big-holders"
_AMERICAN, _FRENCH = "accounts-us", "accounts"
# Les cours, et la preuve des divisions d'actions, viennent de ces sources.
_CREDITED = ("sparcero_prices", "euronext_prices", "sec_reference_prices", "ecb_rates")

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


@dataclass(frozen=True)
class Voices:
    """Ce que d'autres font des actions, pour toutes les sociétés.

    Attributes:
        insiders: Les dirigeants, `None` si leur fichier n'est pas là.
        holders: Les grands gérants de fonds, de même.
    """

    insiders: Edition[InsiderBook] | None = None
    holders: Edition[HolderBook] | None = None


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
        self._insiders: SharedFeed[InsiderBook] = SharedFeed(
            PublishedFile(_INSIDERS, ("sec_insiders",), self._folder / _INSIDERS, download),
            read_insiders,
        )
        self._holders: SharedFeed[HolderBook] = SharedFeed(
            PublishedFile(_HOLDERS, ("sec_holders",), self._folder / _HOLDERS, download),
            read_holders,
        )

    def voices(self, today: date) -> Voices | None:
        """Ce que les dirigeants et les grands fonds font de toutes les actions.

        Args:
            today: Date du jour.

        Returns:
            Le fichier du jour, sinon la copie de ce PC. `None` si aucun des deux n'est là.
        """
        found = Voices(
            self._insiders.refresh(today) or self._insiders.saved(today),
            self._holders.refresh(today) or self._holders.saved(today),
        )
        return found if found != Voices() else None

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

    read = read_french_member if company.group == FRENCH_GROUP else read_member
    try:
        record = read(company.company, accounts, today)
        names = _others(company, accounts)
        others = tuple(
            with_quote(read(name, accounts, today), favourite(name), directory.rates)
            for name in names
        )
    except (UnreadableGroup, UnreadableAccounts) as error:
        raise UnreadableCompany(str(error)) from error
    quote = company.quotes.get(code) or favourite(company.company)
    return CompanyFile(with_quote(record, quote, directory.rates), others)


def _others(company: ListedCompany, accounts: Accounts) -> tuple[str, ...]:
    if company.group == FRENCH_GROUP:
        return tuple(other for other in accounts if other != company.company)
    return same_business(company.company, accounts)
