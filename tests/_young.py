"""Jeunes sociétés toutes prêtes. Les noms et les montants sont inventés."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from modules.portfolio.entities.young_company import Arrival, Field, PrivateCompany, YoungBook
from modules.portfolio.use_cases.measure_arrival import Debut

RAISED_UNTIL = date(2026, 9, 30)
READ_ON = date(2026, 12, 24)


def filing_page(company: str = "1", number: int = 1) -> str:
    """Page d'un document, à l'adresse que la SEC lui donnerait."""
    code = f"{int(company):010d}-26-{number:06d}"
    folder = f"{int(company)}/{code.replace('-', '')}"
    return f"https://www.sec.gov/Archives/edgar/data/{folder}/{code}-index.htm"


DEBUT = Debut("1", date(2026, 6, 12), filing_page())


def arrival(company: str = "1", **changes: object) -> Arrival:
    """Une société entrée en bourse, qui grandit et qui gagne de l'argent."""
    base = Arrival(
        company=company,
        name="Alpha Robotics Inc.",
        isin="US0378331005",
        field=Field.TECHNOLOGY,
        day=date(2026, 6, 12),
        page=filing_page(company),
        currency="USD",
        accounts_end=date(2026, 9, 30),
        months=3,
        sales=209e6,
        growth=0.45,
        profit=10e6,
        cash_months=None,
        price=16.82,
        price_day=date(2026, 12, 23),
        price_to_sales=8.0,
        change=-0.15,
        change_since=date(2026, 6, 19),
        has_sheet=True,
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def raised(name: str = "Bravo Fusion Inc.", number: int = 1, **changes: object) -> PrivateCompany:
    """Une levée de fonds déclarée aux États-Unis."""
    base = PrivateCompany(
        name=name,
        country="United States",
        field=Field.ENERGY,
        founded=2022,
        amount=1.3e9,
        currency="USD",
        day=date(2026, 9, 9),
        page=filing_page("2", number),
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def aided(name: str = "Charlie Santé SAS", number: int = 1, **changes: object) -> PrivateCompany:
    """Une société choisie par l'Union européenne."""
    base = PrivateCompany(
        name=name,
        country="France",
        field=Field.HEALTH,
        founded=None,
        amount=2.5e6,
        currency="EUR",
        day=date(2026, 5, 30),
        page=f"https://cordis.europa.eu/project/id/{101_000_000 + number}",
    )
    return replace(base, **changes)  # type: ignore[arg-type]


def young_book(**changes: object) -> YoungBook:
    """Les trois listes, une société dans chacune."""
    base = YoungBook((arrival(),), (raised(),), RAISED_UNTIL, (aided(),), READ_ON)
    return replace(base, **changes)  # type: ignore[arg-type]
