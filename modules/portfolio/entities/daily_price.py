"""Cours de clôture d'un titre, un jour, sur une bourse."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class DailyPrice:
    """Dernier cours du jour dans le carnet d'ordres.

    Attributes:
        isin: Code du titre.
        day: Jour de bourse.
        close: Dernier cours, dans `currency`.
        currency: Devise, en trois lettres.
        venue: Code de la bourse (MIC).
        turnover: Argent échangé ce jour-là dans le carnet d'ordres, dans `currency`.
    """

    isin: str
    day: date
    close: float
    currency: str
    venue: str
    turnover: float


def most_active(prices: list[DailyPrice]) -> list[DailyPrice]:
    """Garde une seule bourse par titre, devise et jour : celle où il s'échange le plus d'argent.

    Args:
        prices: Cours venant de plusieurs bourses.

    Returns:
        Les cours gardés, triés par code ISIN puis par devise.
    """
    best: dict[tuple[str, str, date], DailyPrice] = {}
    for price in prices:
        key = (price.isin, price.currency, price.day)
        if key not in best or price.turnover > best[key].turnover:
            best[key] = price
    return [best[key] for key in sorted(best)]
