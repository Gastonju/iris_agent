"""Ce que disent les cours d'une action : sa chute, son évolution, et avec qui elle bouge.

Tout passe par les prix corrigés des divisions d'actions. Un saut que rien n'explique rend la
réponse impossible : elle est alors absente, jamais approchée.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from modules.portfolio.entities.corporate_action import PriceJump
from modules.portfolio.use_cases.adjust_prices import adjust_prices

_HIGH_WINDOW = timedelta(days=183)
_FEWEST_PRICES = 60
# Un prix voisin d'un jour férié convient ; plus vieux, il ne dit plus la même chose.
_OLDEST_NEIGHBOUR = timedelta(days=7)
_BET_WINDOW = timedelta(days=365)
# Trois jours à la fois : en Europe, une action américaine ne s'échange pas tous les jours.
_STEP_DAYS = 3
_LONGEST_STEP = timedelta(days=12)
_FEWEST_STEPS = 30


@dataclass(frozen=True)
class Decline:
    """Dernier cours d'une action, et le plus haut des six mois qui le précèdent."""

    day: date
    price: float
    high_day: date
    high: float

    @property
    def fall(self) -> float:
        """Écart entre les deux : -0,4 pour une chute de 40 %."""
        return self.price / self.high - 1


@dataclass(frozen=True)
class Gain:
    """Évolution d'un prix jusqu'à ce jour : 0,1 pour une hausse de 10 %."""

    day: date
    value: float


def measure_decline(prices: Mapping[date, float], jumps: Collection[PriceJump]) -> Decline | None:
    """Compare le dernier cours au plus haut récent.

    Le plus haut est celui de la médiane de trois jours qui se suivent : un seul prix aberrant ne
    doit pas inventer une chute.

    Args:
        prices: Cours bruts, par jour.
        jumps: Sauts de prix du titre.

    Returns:
        La comparaison, `None` s'il y a trop peu de cours ou un saut inexpliqué.
    """
    known = _comparable(prices, jumps, _HIGH_WINDOW)
    if known is None or len(known) < _FEWEST_PRICES:
        return None
    middles = [
        sorted(known[index : index + 3], key=lambda item: item[1])[1]
        for index in range(len(known) - 2)
    ]
    high_day, high = max(middles, key=lambda item: item[1])
    day, price = known[-1]
    return Decline(day, price, high_day, max(high, price))


def measure_gain(
    prices: Mapping[date, float], jumps: Collection[PriceJump], start: date, end: date
) -> Gain | None:
    """Mesure ce qu'une action a gagné ou perdu entre deux jours, sans les dividendes.

    Args:
        prices: Cours bruts, par jour.
        jumps: Sauts de prix du titre.
        start: Jour de départ.
        end: Jour d'arrivée.

    Returns:
        L'évolution, `None` si un des deux cours manque ou si un saut est inexpliqué.
    """
    first, last = (_known_day(prices, day) for day in (start, end))
    if first is None or last is None:
        return None
    between = {day: price for day, price in prices.items() if first <= day <= last}
    known = _comparable(between, jumps, last - first)
    return Gain(last, known[-1][1] / known[0][1] - 1) if known else None


def moves_together(
    first: tuple[Mapping[date, float], Collection[PriceJump]],
    second: tuple[Mapping[date, float], Collection[PriceJump]],
) -> float | None:
    """Corrélation de deux actions sur un an : 1 si elles bougent toujours ensemble, 0 sans lien.

    Args:
        first: Cours bruts et sauts de prix de la première.
        second: Ceux de la seconde.

    Returns:
        La corrélation, `None` s'il y a trop peu de jours communs ou un saut inexpliqué.
    """
    left, right = (_comparable(*listing, _BET_WINDOW) for listing in (first, second))
    if left is None or right is None:
        return None
    ours, theirs = dict(left), dict(right)
    days = sorted(ours.keys() & theirs.keys())[::-1][::_STEP_DAYS][::-1]
    steps = [
        (math.log(ours[after] / ours[before]), math.log(theirs[after] / theirs[before]))
        for before, after in zip(days, days[1:], strict=False)
        if after - before <= _LONGEST_STEP
    ]
    if len(steps) < _FEWEST_STEPS:
        return None
    try:
        return statistics.correlation(*zip(*steps, strict=True))
    except statistics.StatisticsError:  # Une action qui ne bouge jamais.
        return None


def _known_day(prices: Mapping[date, float], day: date) -> date | None:
    """Dernier jour connu à cette date, `None` s'il est trop ancien."""
    return max((known for known in prices if day - _OLDEST_NEIGHBOUR <= known <= day), default=None)


def _comparable(
    prices: Mapping[date, float], jumps: Collection[PriceJump], window: timedelta
) -> Sequence[tuple[date, float]] | None:
    """Prix de la période, à l'échelle du dernier, du plus ancien au plus récent."""
    if not prices:
        return None
    oldest = max(prices) - window
    found = adjust_prices({day: p for day, p in prices.items() if day >= oldest}, jumps, None)
    known = [
        (price.day, price.close_split_adjusted)
        for price in found
        if price.close_split_adjusted is not None
    ]
    return known if len(known) == len(found) else None
