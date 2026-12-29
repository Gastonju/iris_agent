"""Compte les paris vraiment différents que font plusieurs titres.

Dix actions qui montent et baissent ensemble n'en font qu'un. Sert au portefeuille de la personne
et à la liste des sociétés à étudier.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence

from modules.portfolio.use_cases.follow_prices import STEP_DAYS, SharePrices, recent_moves

_Matrix = list[list[float]]


def count_bets(shares: Sequence[SharePrices]) -> float | None:
    """Compte les paris différents d'un même montant mis sur chaque action, sur un an.

    L'année se découpe en pas de trois jours de trois façons, qui comptent autant : avec une seule,
    le chiffre sauterait d'un jour à l'autre sans que rien n'ait changé.

    Args:
        shares: Cours bruts et sauts de prix de chacune.

    Returns:
        1 si elles bougent toujours ensemble, leur nombre si rien ne les lie. `None` s'il y en a
        moins de deux, ou si leurs cours ne se comparent pas.
    """
    if len(shares) < 2:
        return None
    cuts = [recent_moves(shares, skipped) for skipped in range(STEP_DAYS)]
    spreads = [steady_covariance([*zip(*moves, strict=True)]) for moves in cuts if moves]
    if len(spreads) < len(cuts):
        return None
    spread = [
        [statistics.fmean(cells) for cells in zip(*rows, strict=True)]
        for rows in zip(*spreads, strict=True)
    ]
    return split_risk([1 / len(shares)] * len(shares), spread)[1]


def steady_covariance(returns: Sequence[Sequence[float]]) -> _Matrix:
    """Mouvements communs, ramenés vers un lien moyen (Ledoit et Wolf, 2004).

    Avec peu de mesures, le hasard crée de faux liens et de fausses indépendances. Plus le bruit
    est grand, plus chaque lien est rapproché de la moyenne de tous.

    Args:
        returns: Variations de chaque titre, sur les mêmes périodes.
    """
    count, periods = len(returns), len(returns[0])
    means = [statistics.fmean(own) for own in returns]
    moves = [[value - mean for value in own] for own, mean in zip(returns, means, strict=True)]
    products = {
        (i, j): [a * b for a, b in zip(moves[i], moves[j], strict=True)]
        for i in range(count)
        for j in range(i, count)
    }
    products |= {(j, i): product for (i, j), product in products.items()}
    raw = [[statistics.fmean(products[i, j]) for j in range(count)] for i in range(count)]
    sizes = [math.sqrt(raw[i][i]) for i in range(count)]
    if count == 1 or not all(sizes):
        return raw
    pairs = [(i, j) for i in range(count) for j in range(count) if i != j]
    link = statistics.fmean(raw[i][j] / (sizes[i] * sizes[j]) for i, j in pairs)
    target = [
        [raw[i][i] if i == j else link * sizes[i] * sizes[j] for j in range(count)]
        for i in range(count)
    ]
    distance = sum((target[i][j] - raw[i][j]) ** 2 for i, j in pairs)
    if distance <= math.ulp(max(sizes) ** 4):
        return raw

    def noise(first: tuple[int, int], second: tuple[int, int]) -> float:
        return statistics.fmean(
            (a - raw[first[0]][first[1]]) * (b - raw[second[0]][second[1]])
            for a, b in zip(products[first], products[second], strict=True)
        )

    own_noise = sum(noise((i, j), (i, j)) for i, j in pairs)
    shared_noise = sum(
        link
        / 2
        * (
            sizes[j] / sizes[i] * noise((i, i), (i, j))
            + sizes[i] / sizes[j] * noise((j, j), (i, j))
        )
        for i, j in pairs
    )
    pull = min(1.0, max(0.0, (own_noise - shared_noise) / distance / periods))
    return [
        [pull * target[i][j] + (1 - pull) * raw[i][j] for j in range(count)] for i in range(count)
    ]


def split_risk(weights: Sequence[float], spread: _Matrix) -> tuple[list[float], float]:
    """Part de chaque ligne dans le risque (Euler), et nombre de paris différents (Choueifaty).

    Args:
        weights: Part de chaque ligne dans l'argent.
        spread: Leurs mouvements communs, voir `steady_covariance`.
    """
    together = [
        sum(weight * value for weight, value in zip(weights, row, strict=True)) for row in spread
    ]
    total = sum(weight * value for weight, value in zip(weights, together, strict=True))
    if total <= 0:
        return list(weights), 1.0
    alone = sum(weight * math.sqrt(spread[i][i]) for i, weight in enumerate(weights))
    shares = [weight * value / total for weight, value in zip(weights, together, strict=True)]
    # Arrondi comme à l'écran : « 3,0 paris » doit avoir la couleur de 3.
    return shares, round(min(float(len(weights)), alone**2 / total), 1)
