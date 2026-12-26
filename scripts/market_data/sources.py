"""Sources des données : qui les donne, à quelles conditions, et quel genre de prix.

`DATA_LICENSES.md` explique ces conditions en détail. Une source dont les conditions n'ont pas
été lues (`terms_checked` vide) ne peut pas être publiée.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from modules.portfolio.entities.daily_price import PriceKind
from scripts.market_data import euronext_prices, french_accounts, sec, sparcero_prices

_TERMS_CHECKED = date(2026, 12, 26)
_SEC = "U.S. Securities and Exchange Commission"
_SEC_TERMS = "https://www.sec.gov/privacy"


@dataclass(frozen=True)
class Source:
    """Origine d'une famille de fichiers.

    Attributes:
        name: Nom court, celui du manifeste et du compte rendu.
        provider: Organisme qui donne les données.
        page: Page publique qui les présente.
        terms: Conditions d'utilisation.
        terms_checked: Jour où elles ont été lues, `None` si elles ne l'ont pas été.
        attribution: Mention à afficher avec les données, avec `{year}` pour l'année en cours.
        free_use_only: Vrai si personne ne doit payer pour y accéder, même indirectement.
        price_kind: Genre de prix, pour une source de prix.
    """

    name: str
    provider: str
    page: str
    terms: str
    terms_checked: date | None
    attribution: str
    free_use_only: bool = False
    price_kind: PriceKind | None = None

    def notice(self, year: str) -> str:
        """Mention à afficher cette année-là."""
        return self.attribution.format(year=year)


EURONEXT_PRICES = Source(
    "euronext_prices",
    "Euronext N.V.",
    "https://marketdata.euronext.com/data-reporting-service",
    "https://www.euronext.com/sites/default/files/stld/terms_and_conditions_for_delayed_data.pdf",
    _TERMS_CHECKED,
    euronext_prices.NOTICE,
    free_use_only=True,
    price_kind=PriceKind.LAST_TRADE,
)
SPARCERO_PRICES = Source(
    "sparcero_prices",
    "Sparcero",
    "https://sparcero.com/documentation/mifid-ii-api/",
    "https://sparcero.com/mifid-ii-data-licence/",
    _TERMS_CHECKED,
    sparcero_prices.NOTICE,
    free_use_only=True,
    price_kind=PriceKind.DELAYED_CLOSE,
)
SEC_REFERENCE_PRICES = Source(
    "sec_reference_prices",
    _SEC,
    "https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data",
    _SEC_TERMS,
    _TERMS_CHECKED,
    sec.NOTICE,
    price_kind=PriceKind.SEC_REFERENCE,
)
SEC_ACCOUNTS = Source(
    "sec_accounts",
    _SEC,
    "https://www.sec.gov/search-filings/edgar-application-programming-interfaces",
    _SEC_TERMS,
    _TERMS_CHECKED,
    sec.NOTICE,
)
SEC_RELEASES = Source(
    "sec_releases",
    _SEC,
    "https://www.sec.gov/search-filings",
    _SEC_TERMS,
    _TERMS_CHECKED,
    sec.NOTICE,
)
FRENCH_ACCOUNTS = Source(
    "french_accounts",
    "Direction de l'information légale et administrative (DILA)",
    "https://www.info-financiere.gouv.fr",
    "https://github.com/etalab/licence-ouverte/blob/master/LO.md",
    _TERMS_CHECKED,
    french_accounts.NOTICE,
)
SOURCES = (
    EURONEXT_PRICES,
    SPARCERO_PRICES,
    SEC_REFERENCE_PRICES,
    SEC_ACCOUNTS,
    SEC_RELEASES,
    FRENCH_ACCOUNTS,
)
