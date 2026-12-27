"""Contenus d'indices inventés, dont chaque part se vérifie à la main."""

from __future__ import annotations

from datetime import date

from modules.portfolio.entities.fund_contents import ContentsBook, HeldCompany, IndexContents
from tests._holdings import APPLE, LVMH, NVIDIA

FUND_PAGE = (
    "https://www.sec.gov/Archives/edgar/data/930667/000207169126023456/"
    "0002071691-26-023456-index.htm"
)
REPORTED_ON = date(2026, 8, 31)


def held(
    name: str = "Apple Inc.", weight: float = 0.5, country: str = "US", *isins: str
) -> HeldCompany:
    """Une société dans un fonds."""
    return HeldCompany(name, weight, country, isins)


def index_contents(*companies: HeldCompany, **changes: object) -> IndexContents:
    """Un indice de cent sociétés, américain à 60 % et japonais à 40 %, sauf pour ce qui change."""
    known: dict[str, object] = {
        "fund": "iShares MSCI World ETF",
        "day": REPORTED_ON,
        "page": FUND_PAGE,
        "companies": 100,
        "largest": companies or (held("Apple Inc.", 0.5, "US", APPLE),),
        "countries": {"US": 0.6, "JP": 0.4},
        "currencies": {"USD": 0.6, "JPY": 0.4},
        **changes,
    }
    return IndexContents(**known)  # type: ignore[arg-type]


def contents_book() -> ContentsBook:
    """Un indice mondial et un indice américain, qui ont Apple et NVIDIA en commun."""
    return ContentsBook(
        {
            "msci-world": index_contents(
                held("Apple Inc.", 0.30, "US", APPLE),
                held("NVIDIA Corp.", 0.20, "US", NVIDIA),
                held("LVMH Moet Hennessy Louis Vuitton SE", 0.10, "FR", LVMH),
                countries={"US": 0.5, "JP": 0.3, "FR": 0.12, "": 0.08},
                currencies={"USD": 0.6, "JPY": 0.3, "EUR": 0.1},
            ),
            "sp-500": index_contents(
                held("Apple Inc.", 0.40, "US", APPLE),
                held("NVIDIA Corp.", 0.35, "US", NVIDIA),
                fund="iShares Core S&P 500 ETF",
                countries={"US": 1.0},
                currencies={"USD": 1.0},
            ),
        }
    )
