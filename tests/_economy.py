"""Chiffres de l'économie tout prêts, proches de ceux du 26 décembre 2026."""

from __future__ import annotations

from datetime import date

from modules.portfolio.entities.economy import (
    Country,
    EconomyBook,
    Inflation,
    Level,
    Position,
    Rates,
    Storage,
    Zone,
)
from modules.portfolio.entities.trend import Topic

RATES_DAY = date(2026, 12, 24)
MONTH = date(2026, 11, 30)
WEEK = date(2026, 12, 21)
STORAGE_DAY = date(2026, 12, 18)


def level(value: float, year_ago: float | None = None, day: date = RATES_DAY) -> Level:
    """Un taux, à une date récente."""
    return Level(day, value, year_ago)


def rates(zone: Zone = Zone.UNITED_STATES, **changes: Level | None) -> Rates:
    """Taux d'une zone, tels que la nuit les donne."""
    known: dict[str, Level | None] = {
        "policy": None,
        "short": level(0.0446, 0.0369),
        "two_years": level(0.0485, 0.0347),
        "ten_years": level(0.0504, 0.0415),
        "real": level(0.0287, 0.0191),
    }
    return Rates(zone, **{**known, **changes})  # type: ignore[arg-type]


def euro_rates() -> Rates:
    """Taux de la zone euro."""
    return rates(
        Zone.EURO_AREA,
        policy=level(0.0275, 0.02),
        short=level(0.0279, 0.0196),
        two_years=level(0.0303, 0.0212),
        ten_years=level(0.033, 0.0296),
        real=None,
    )


def position(topic: Topic = Topic.GAS, net: float = -0.14, rank: float = 0.03) -> Position:
    """Paris des fonds sur un sujet."""
    return Position(topic, WEEK, net, rank)


def economy_book() -> EconomyBook:
    """Un fichier complet."""
    return EconomyBook(
        rates=(euro_rates(), rates()),
        inflation=(
            Inflation("EA", level(0.037, 0.021, MONTH)),
            Inflation("US", level(0.0368, 0.0274, MONTH)),
        ),
        countries=(
            Country("US", 2025, 0.0216, 2024, 0.0295),
            Country("CN", 2025, 0.0496, 2025, 0.0006),
            Country("IN", 2025, 0.0782, None, None),
        ),
        positions=(
            position(),
            position(Topic.REAL, 0.16, 0.94),
            position(Topic.GOLD, 0.28, 0.46),
        ),
        gas=Storage(STORAGE_DAY, 0.0662),
        oil=Storage(STORAGE_DAY, -0.0249),
        oil_emergency=Storage(STORAGE_DAY, -0.3921),
    )
