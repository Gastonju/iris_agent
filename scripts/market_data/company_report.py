"""Comptes d'une société, prêts à être publiés, quelle que soit leur source."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from modules.portfolio.entities.company_accounts import CompanyAccounts


@dataclass(frozen=True)
class CompanyReport:
    """Comptes lus et contrôlés, avec le document d'où ils viennent.

    `company` est le code ISIN en France, le numéro de la SEC (CIK) aux États-Unis.
    """

    company: str
    name: str
    published: date
    source: str
    accounts: CompanyAccounts
    tickers: tuple[str, ...] = ()
