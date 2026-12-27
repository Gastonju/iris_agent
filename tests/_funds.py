"""Contenus d'indices et ETF inventés, dont chaque chiffre se vérifie à la main."""

from __future__ import annotations

from datetime import date

from modules.portfolio.entities.fund_contents import ContentsBook, HeldCompany, IndexContents
from modules.portfolio.entities.index_fund import (
    IndexFund,
    IndexFundBook,
    IndexPrice,
    Likeness,
)
from modules.portfolio.entities.isin import isin_from_national_code
from modules.portfolio.entities.security import Income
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


def code(number: int) -> str:
    """Code valide d'un ETF irlandais qui n'existe pas."""
    return isin_from_national_code("IE", f"00TEST{number:03d}")


def index_fund(number: int = 1, **changes: object) -> IndexFund:
    """Un ETF du S&P 500 qui garde ses dividendes et fait comme les autres."""
    known: dict[str, object] = {
        "isin": code(number),
        "name": f"Fund {number} S&P 500 UCITS ETF",
        "index": "S&P 500",
        "hedge": "",
        "income": Income.KEPT,
        "places": 10 - number,
        "likeness": Likeness.ALIKE,
        "gap": 0.0004,
        "margin": 0.002,
        **changes,
    }
    return IndexFund(**known)  # type: ignore[arg-type]


def index_fund_book(*funds: IndexFund, **changes: object) -> IndexFundBook:
    """Ces ETF, et le prix de deux indices."""
    known: dict[str, object] = {
        "until": date(2026, 12, 18),
        "funds": {fund.isin: fund for fund in funds or (index_fund(1), index_fund(2))},
        "prices": {"sp-500": IndexPrice(22.6, 0.95), "msci-france": IndexPrice(19.8, 0.92)},
        **changes,
    }
    return IndexFundBook(**known)  # type: ignore[arg-type]
