"""Portefeuilles inventés, dont chaque chiffre se vérifie à la main."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.holding import Purchase
from modules.portfolio.entities.price_history import HistoryBook, PriceHistory, friday_of
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.entities.security import SecurityKind

APPLE, MICROSOFT, NVIDIA = "US0378331005", "US5949181045", "US67066G1040"
LVMH, TOTAL, ASML = "FR0000121014", "FR0000120271", "NL0010273215"
WORLD = "IE00B4L5Y983"
SP500, SP500_HEDGED = "IE00B5BMR087", "IE00B3ZW0K18"
WORLD_NAME = "iShares Core MSCI World UCITS ETF USD (Acc)"
SP500_NAME = "iShares Core S&P 500 UCITS ETF USD (Acc)"
SP500_HEDGED_NAME = "iShares S&P 500 EUR Hedged UCITS ETF (Acc)"
# Un vendredi : toutes les semaines du livre sont donc finies.
UNTIL = date(2026, 12, 18)
FIRST_RATE = date(2025, 9, 1)
FULL_YEAR = 64


class FakeVault:
    """Coffre à mots de passe en mémoire."""

    def __init__(self) -> None:
        self.secrets: dict[str, str] = {}
        self.is_answering = True

    def read(self, name: str) -> str | None:
        return self.secrets.get(name) if self.is_answering else None

    def write(self, name: str, value: str) -> bool:
        if self.is_answering:
            self.secrets[name] = value
        return self.is_answering

    def delete(self, name: str) -> bool:
        if self.is_answering:
            self.secrets.pop(name, None)
        return self.is_answering


Closes = Sequence[float | None]
Rate = float | Callable[[date], float | None]


def purchase(
    isin: str = LVMH, quantity: float = 1.0, price: float = 100.0, **changes: object
) -> Purchase:
    """Un achat en euros, fait le vendredi 19 décembre 2025, sauf pour ce qui est changé."""
    known: dict[str, object] = {
        "key": f"{isin}-{quantity}-{price}",
        "isin": isin,
        "name": isin,
        "kind": SecurityKind.SHARE,
        "quantity": quantity,
        "price": price,
        "currency": "EUR",
        "day": date(2025, 12, 19),
        "entered_on": UNTIL,
        **changes,
    }
    return Purchase(**known)  # type: ignore[arg-type]


def fund(isin: str = WORLD, name: str = WORLD_NAME, **changes: object) -> Purchase:
    """Un achat de fonds."""
    return purchase(isin, name=name, kind=SecurityKind.FUND, **changes)  # type: ignore[arg-type]


def wave(number: int, size: float = 0.01, weeks: int = FULL_YEAR) -> list[float]:
    """Variations de `size`, en plus ou en moins. Deux ondes différentes n'ont aucun lien.

    Ce sont les fonctions de Walsh : sur 64 semaines, leur corrélation vaut exactement zéro.
    """
    return [size if (number & week).bit_count() % 2 == 0 else -size for week in range(weeks)]


def closes(steps: Sequence[float], start: float = 100.0) -> list[float]:
    """Cours qui font ces variations."""
    found = [start]
    for step in steps:
        found.append(found[-1] * (1 + step))
    return found


def price_book(series: Mapping[str, Closes], until: date = UNTIL) -> HistoryBook:
    """Livre de cours : le dernier de chaque série est celui de la semaine de `until`."""
    count = max(map(len, series.values()))
    weeks = tuple(friday_of(until) - timedelta(weeks=n) for n in reversed(range(count)))
    histories = {}
    for isin, known in series.items():
        rank = max(n for n, close in enumerate(known) if close is not None)
        day = min(until, weeks[count - len(known) + rank])
        price = known[rank]
        assert price is not None
        histories[isin] = PriceHistory(day, price, (*[None] * (count - len(known)), *known))
    return HistoryBook(until, weeks, histories)


def rate_book(until: date = UNTIL, first: date = FIRST_RATE, **rates: Rate) -> RateBook:
    """Taux de chaque jour : unités de la devise pour un euro. Un nombre seul ne bouge jamais."""
    days = tuple(first + timedelta(days=n) for n in range((until - first).days + 1))
    known: dict[str, Rate] = {"USD": 1.0, "GBP": 0.8, **rates}
    others = {name: 1.0 for name in Currency if name != Currency.EURO and name not in known}
    return RateBook(
        days,
        {
            name: tuple(rate(day) if callable(rate) else rate for day in days)
            for name, rate in {**others, **known}.items()
        },
    )
