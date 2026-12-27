"""Les sociétés dont Iris connaît les comptes, et leurs titres en bourse."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from modules.portfolio.entities.quote import Quote
from modules.portfolio.entities.rate_book import RateBook


@dataclass(frozen=True)
class ListedCompany:
    """Une société cotée.

    Attributes:
        company: Son code : numéro de la SEC, ou code ISIN pour une société française.
        group: Fichier où sont ses comptes.
        quotes: Dernier cours de chacun de ses titres, par code ISIN, le plus échangé d'abord.
    """

    company: str
    group: str
    quotes: Mapping[str, Quote]


@dataclass(frozen=True)
class CompanyDirectory:
    """Toutes ces sociétés.

    Attributes:
        companies: Chacune par son code.
        rates: Taux de change des jours de cotation.
        titles: Code de la société de chaque titre, par code ISIN.
    """

    companies: Mapping[str, ListedCompany]
    rates: RateBook
    titles: Mapping[str, str]

    def find(self, code: str) -> ListedCompany | None:
        """Société d'un titre, `None` si ses comptes ne sont pas connus.

        Args:
            code: Code ISIN d'un de ses titres, ou son numéro à la SEC.
        """
        return self.companies.get(self.titles.get(code, code))
