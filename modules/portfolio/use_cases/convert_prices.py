"""Passe des cours en dollars, pour chercher et suivre les idées dans cette devise aussi.

Chaque cours est converti au taux de son propre jour. Une baisse n'a donc pas la même taille dans
les deux devises, parce que le dollar a bougé lui aussi : les deux listes d'idées peuvent différer.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import date

from modules.portfolio.entities.idea import Candidate, TradedPrice
from modules.portfolio.use_cases.follow_prices import known_day


def convert_candidate(candidate: Candidate, dollars: Mapping[date, float]) -> Candidate:
    """Convertit les cours des titres d'une société. Ses comptes ne changent pas.

    Args:
        candidate: La société, avec des cours en euros.
        dollars: Dollars pour un euro, par jour ouvré.

    Returns:
        La même, sans les jours dont le taux n'est pas connu.
    """
    listings = (
        replace(
            listing,
            prices={
                day: TradedPrice(price.close * rate, price.turnover * rate)
                for day, price in listing.prices.items()
                if (rate := _rate(dollars, day)) is not None
            },
        )
        for listing in candidate.listings
    )
    return replace(candidate, listings=tuple(listings))


def convert_closes(
    closes: Mapping[date, float], dollars: Mapping[date, float]
) -> dict[date, float]:
    """Convertit une suite de cours en euros, sans les jours dont le taux n'est pas connu.

    Args:
        closes: Cours en euros, par jour.
        dollars: Dollars pour un euro, par jour ouvré.
    """
    return {
        day: close * rate
        for day, close in closes.items()
        if (rate := _rate(dollars, day)) is not None
    }


def _rate(dollars: Mapping[date, float], day: date) -> float | None:
    """Taux du jour, ou du dernier jour ouvré qui le précède."""
    known = known_day(dollars, day)
    return None if known is None else dollars[known]
