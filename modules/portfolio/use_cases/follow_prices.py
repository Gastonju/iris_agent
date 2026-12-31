"""Ce que disent les cours d'une action : sa chute, son évolution, et avec qui elle bouge.

Tout passe par les prix corrigés des divisions d'actions. Un saut que rien n'explique rend la
réponse impossible : elle est alors absente, jamais approchée. Une seule exception, `measure_gain` :
se taire y cacherait un effondrement.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from modules.portfolio.entities.corporate_action import PriceJump, is_jump
from modules.portfolio.use_cases.adjust_prices import (
    adjust_prices,
    is_real_move,
    put_on_one_scale,
)

_HIGH_WINDOW = timedelta(days=183)
_FEWEST_PRICES = 60
# Un prix voisin d'un jour férié convient ; plus vieux, il ne dit plus la même chose.
OLDEST_NEIGHBOUR = timedelta(days=7)
_BET_WINDOW = timedelta(days=365)
# Trois jours à la fois : en Europe, une action américaine ne s'échange pas tous les jours.
STEP_DAYS = 3
# Au-delà de ce lien, deux actions ne font qu'un seul pari.
SAME_BET = 0.4
_LONGEST_STEP = timedelta(days=12)
_FEWEST_STEPS = 30

# Cours bruts d'une action, par jour, et ses sauts de prix.
SharePrices = tuple[Mapping[date, float], Collection[PriceJump]]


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
    """Évolution d'un prix jusqu'à ce jour : 0,1 pour une hausse de 10 %.

    `is_worst_case` est vrai si un saut inexpliqué a été lu de la façon la moins favorable.
    """

    day: date
    value: float
    is_worst_case: bool = False


def measure_decline(
    prices: Mapping[date, float],
    jumps: Collection[PriceJump],
    window: timedelta = _HIGH_WINDOW,
) -> Decline | None:
    """Compare le dernier cours au plus haut récent.

    Le plus haut est celui de la médiane de trois jours qui se suivent : un seul prix aberrant ne
    doit pas inventer une chute.

    Args:
        prices: Cours bruts, par jour.
        jumps: Sauts de prix du titre.
        window: Durée où chercher le plus haut.

    Returns:
        La comparaison, `None` s'il y a trop peu de cours ou un saut inexpliqué.
    """
    known = _comparable(prices, jumps, window)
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

    Un saut inexpliqué est lu au pire : une chute compte, une hausse ne compte pas. Mesuré sur un an
    de vrais cours, 135 des 147 grosses chutes expliquées en étaient de vraies, et 12 des divisions.

    Args:
        prices: Cours bruts, par jour.
        jumps: Sauts de prix du titre.
        start: Jour de départ.
        end: Jour d'arrivée.

    Returns:
        L'évolution, `None` si un des deux cours manque.
    """
    first, last = (known_day(prices, day) for day in (start, end))
    if first is None or last is None:
        return None
    known = [
        (day, price)
        for day, price in put_on_one_scale(prices, jumps).items()
        if first <= day <= last and price is not None
    ]
    if not known or known[0][0] != first:
        return None
    growth, is_worst_case = known[-1][1] / known[0][1], False
    for (before, old), (after, new) in zip(known, known[1:], strict=False):
        if is_jump(old, new) and not is_real_move(before, after, jumps):
            is_worst_case = True
            growth /= max(new / old, 1.0)
    return Gain(known[-1][0], growth - 1, is_worst_case)


def known_day(prices: Mapping[date, float], day: date) -> date | None:
    """Dernier jour connu à cette date, `None` s'il est trop ancien.

    Args:
        prices: Cours, ou taux de change, par jour.
        day: Le jour voulu.
    """
    recent = (day - timedelta(back) for back in range(OLDEST_NEIGHBOUR.days + 1))
    return next((known for known in recent if known in prices), None)


def moves_together(first: SharePrices, second: SharePrices, skipped: int = 0) -> float | None:
    """Corrélation de deux actions sur un an : 1 si elles bougent toujours ensemble, 0 sans lien.

    Args:
        first: Cours bruts et sauts de prix de la première.
        second: Ceux de la seconde.
        skipped: Voir `common_steps`.

    Returns:
        La corrélation, `None` s'il y a trop peu de jours communs ou un saut inexpliqué.
    """
    steps = recent_moves((first, second), skipped)
    if steps is None:
        return None
    try:
        return statistics.correlation(*zip(*steps, strict=True))
    except statistics.StatisticsError:  # Une action qui ne bouge jamais.
        return None


def recent_moves(shares: Sequence[SharePrices], skipped: int = 0) -> list[tuple[float, ...]] | None:
    """Variations de plusieurs actions sur un an, toujours entre les mêmes jours.

    Args:
        shares: Cours bruts et sauts de prix de chacune.
        skipped: Voir `common_steps`.

    Returns:
        Pour chaque pas de trois jours connus de toutes, la variation de chacune. `None` s'il y a
        trop peu de jours communs ou un saut inexpliqué.
    """
    series = [dict(known) for share in shares if (known := _comparable(*share, _BET_WINDOW))]
    if len(series) < len(shares):
        return None
    steps = common_steps(series, skipped)
    return steps if len(steps) >= _FEWEST_STEPS else None


def common_steps(
    series: Sequence[Mapping[date, float]], skipped: int = 0
) -> list[tuple[float, ...]]:
    """Variations de plusieurs prix entre les mêmes jours, du plus ancien au plus récent.

    Args:
        series: Prix comparables d'un bout à l'autre, par jour.
        skipped: Derniers jours laissés de côté. Il y a `STEP_DAYS` façons de découper la même
            période, de 0 à `STEP_DAYS - 1`.

    Returns:
        Pour chaque pas de trois jours connus de tous, la variation de chacun.
    """
    common = sorted(set.intersection(*(set(prices) for prices in series)), reverse=True)
    days = common[skipped::STEP_DAYS][::-1]
    return [
        tuple(math.log(prices[after] / prices[before]) for prices in series)
        for before, after in zip(days, days[1:], strict=False)
        if after - before <= _LONGEST_STEP
    ]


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
