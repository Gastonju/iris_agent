"""Mesure le risque d'un portefeuille à partir des cours de chaque semaine.

On rejoue la composition d'aujourd'hui sur les derniers mois. Des cours de fin de semaine, parce que
les bourses ne ferment pas à la même heure : au jour le jour, deux fonds presque identiques
sembleraient indépendants. Ces mesures décrivent le passé, elles ne prédisent rien.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from itertools import pairwise

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.holding import Line, Valuation
from modules.portfolio.entities.price_history import HistoryBook, PriceHistory
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.entities.risk import Fall, Light, Reward, Risk, RiskLine
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.use_cases.track_ideas import WORLD_FUND

# Un an : en dessous, un seul bon ou mauvais trimestre déciderait de tout.
FEWEST_WEEKS = 52
_WEEKS_A_YEAR = 52
# Un titre peu échangé garde son dernier cours deux semaines, pas plus.
_LONGEST_GAP = 2
# Mesurer moins de la moitié de l'argent ne dirait rien de l'ensemble.
LEAST_COVERED = 0.5
_BAD_WEEKS = 0.05
_NINETY_FIVE = 1.96
# Deux séries identiques ne diffèrent que par les arrondis du calcul.
_ROUNDING = 1e-9

# Part du risque portée par une seule société. Un fonds en contient des dizaines : il ne compte pas.
CROWDED_LINE, TOO_CROWDED_LINE = 0.25, 0.4
FEW_BETS, TOO_FEW_BETS = 3.0, 2.0
# Un portefeuille qui suit d'aussi près la bourse mondiale est aussi varié qu'elle.
AS_WIDE_AS_WORLD = 0.9
STRONG_MOVES, TOO_STRONG_MOVES = 1.1, 1.5

_Returns = Sequence[float]
_Matrix = list[list[float]]


@dataclass(frozen=True)
class _Measured:
    """Une ligne mesurable : son premier cours continu, et sa valeur chaque semaine."""

    line: Line
    start: int
    values: tuple[float, ...]


def measure_risk(
    valuation: Valuation, prices: HistoryBook, rates: RateBook, risk_free: float | None
) -> Risk | None:
    """Mesure tout ce qui peut l'être.

    Args:
        valuation: Le portefeuille, chiffré.
        prices: Cours de chaque semaine, en euros.
        rates: Taux de change.
        risk_free: Ce que rapporte l'argent sans risque sur un an dans cette devise, `None` si Iris
            ne le suit pas.

    Returns:
        `None` si moins d'un an de cours est connu pour plus de la moitié de l'argent.
    """
    currency = Currency(valuation.currency)
    changes = weekly_changes(prices, rates, currency)
    world = _long_enough(prices.histories.get(WORLD_FUND), changes)
    if world is None:
        return None
    priced = [line for line in valuation.lines if line.weight]
    measured: list[_Measured] = []
    for line in priced:
        found = _long_enough(prices.histories.get(line.isin), changes)
        if found is not None:
            measured.append(_Measured(line, *found))
    covered = sum(known.line.weight or 0.0 for known in measured)
    if covered < LEAST_COVERED:
        return None
    start = max(world[0], *(known.start for known in measured))
    weeks = prices.weeks[start : prices.full_weeks]
    returns = [weekly_steps(known.values[start - known.start :]) for known in measured]
    world_returns = weekly_steps(world[1][start - world[0] :])
    weights = [(known.line.weight or 0.0) / covered for known in measured]
    total = [
        sum(weight * own for weight, own in zip(weights, week, strict=True))
        for week in zip(*returns, strict=True)
    ]
    spread = _steady_covariance(returns)
    shares, bets = _split_risk(weights, spread)
    lines = sorted(
        (
            RiskLine(known.line.isin, known.line.name, weight, share)
            for known, weight, share in zip(measured, weights, shares, strict=True)
        ),
        key=lambda line: -line.share,
    )
    companies = {known.line.isin for known in measured if known.line.kind is not SecurityKind.FUND}
    in_funds = 1 - sum(line.weight for line in lines if line.isin in companies)
    beta, world_share = _follow_world(total, world_returns)
    worst = sorted(total)[: math.ceil(_BAD_WEEKS * len(total))]
    kept = {known.line.isin for known in measured}
    return Risk(
        since=weeks[0],
        until=weeks[-1],
        weeks=len(total),
        covered=covered,
        left_out=tuple(line.name for line in valuation.lines if line.isin not in kept),
        lines=tuple(lines),
        bets=bets,
        volatility=yearly_volatility(total),
        bad_week=max(0.0, -worst[-1]),
        awful_week=max(0.0, -statistics.fmean(worst)),
        bad_weeks=len(worst),
        fall=_worst_fall(total, weeks),
        beta=beta,
        world_share=world_share,
        reward=None if risk_free is None else _reward(total, world_returns, risk_free),
        concentration=_light(
            max((line.share for line in lines if line.isin in companies), default=0.0),
            CROWDED_LINE,
            TOO_CROWDED_LINE,
        ),
        diversification=_bets_light(bets, in_funds, world_share),
        movement=_light(beta, STRONG_MOVES, TOO_STRONG_MOVES),
    )


def weekly_changes(
    prices: HistoryBook, rates: RateBook, currency: Currency
) -> tuple[float | None, ...]:
    """Valeur d'un euro chaque vendredi, semaines finies seulement.

    Args:
        prices: Cours de chaque semaine, en euros.
        rates: Taux de change.
        currency: Devise voulue.
    """
    return tuple(
        rates.change(Currency.EURO, currency, week) for week in prices.weeks[: prices.full_weeks]
    )


def weekly_values(
    known: PriceHistory, changes: Sequence[float | None]
) -> tuple[int, tuple[float, ...]]:
    """Valeur d'un titre chaque semaine, depuis la première où il n'y a plus de trou.

    Args:
        known: Ses cours, en euros.
        changes: Valeur d'un euro chacune de ces semaines (voir `weekly_changes`).

    Returns:
        L'index de cette semaine et les valeurs, vides s'il ne s'échange plus.
    """
    values: list[float] = []
    last, gap, start = None, 0, 0
    for index, change in enumerate(changes):
        close = known.closes[index]
        last, gap = (close, 0) if close is not None else (last, gap + 1)
        if last is None or change is None or gap > _LONGEST_GAP:
            values, last, start = [], None, index + 1
            continue
        values.append(last * change)
    return start, tuple(values)


def weekly_steps(values: Sequence[float]) -> list[float]:
    """Variation d'une semaine à la suivante.

    Args:
        values: Valeurs de chaque semaine.
    """
    return [after / before - 1 for before, after in pairwise(values)]


def yearly_volatility(steps: Sequence[float]) -> float:
    """Ampleur habituelle des mouvements sur un an.

    Args:
        steps: Variations de chaque semaine, deux au moins.
    """
    return statistics.stdev(steps) * math.sqrt(_WEEKS_A_YEAR)


def _long_enough(
    known: PriceHistory | None, changes: Sequence[float | None]
) -> tuple[int, tuple[float, ...]] | None:
    """Valeurs de chaque semaine, `None` s'il y en a trop peu pour mesurer un risque."""
    if known is None:
        return None
    found = weekly_values(known, changes)
    return found if len(found[1]) > FEWEST_WEEKS else None


def _steady_covariance(returns: Sequence[_Returns]) -> _Matrix:
    """Mouvements communs, ramenés vers un lien moyen (Ledoit et Wolf, 2004).

    Avec peu de semaines, le hasard crée de faux liens et de fausses indépendances. Plus le bruit
    est grand, plus chaque lien est rapproché de la moyenne de tous.
    """
    count, weeks = len(returns), len(returns[0])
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
    pull = min(1.0, max(0.0, (own_noise - shared_noise) / distance / weeks))
    return [
        [pull * target[i][j] + (1 - pull) * raw[i][j] for j in range(count)] for i in range(count)
    ]


def _split_risk(weights: Sequence[float], spread: _Matrix) -> tuple[list[float], float]:
    """Part de chaque ligne dans le risque (Euler), et nombre de paris différents (Choueifaty)."""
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


def _follow_world(total: _Returns, world: _Returns) -> tuple[float, float]:
    """Pente et part expliquée face au fonds Monde."""
    try:
        slope = statistics.linear_regression(world, total).slope
        return slope, statistics.correlation(world, total) ** 2
    except statistics.StatisticsError:  # L'un des deux n'a pas bougé.
        return 0.0, 0.0


def _worst_fall(total: _Returns, weeks: Sequence[date]) -> Fall | None:
    levels = [1.0]
    for step in total:
        levels.append(levels[-1] * (1 + step))
    top = start = end = 0
    worst = 0.0
    for index, level in enumerate(levels):
        if level >= levels[top]:
            top = index
        elif 1 - level / levels[top] > worst:
            worst, start, end = 1 - level / levels[top], top, index
    if not worst:
        return None
    recovered = next(
        (
            week
            for week, level in zip(weeks[end:], levels[end:], strict=True)
            if level >= levels[start]
        ),
        None,
    )
    return Fall(worst, weeks[start], weeks[end], recovered)


def _reward(total: _Returns, world: _Returns, risk_free: float) -> Reward | None:
    """Ratio de Sharpe sur un an, sa marge d'erreur (Lo, 2002), et son écart avec le fonds Monde.

    Les deux ratios bougent souvent ensemble : leur écart a sa propre marge (Memmel, 2003). La
    fourchette de l'un ne suffit pas, l'autre a aussi sa part de hasard.

    Ces deux formules supposent des semaines indépendantes et sans excès de très mauvaises : la
    vraie marge est plutôt plus large, et la page le dit.
    """
    known = [_weekly_reward(own, risk_free) for own in (total, world)]
    own, other = known
    if own is None or other is None:
        return None
    margin = _NINETY_FIVE * math.sqrt((1 + own**2 / 2) / len(total))
    year, link = math.sqrt(_WEEKS_A_YEAR), statistics.correlation(total, world)
    doubt = 2 - 2 * link + (own**2 + other**2 - 2 * own * other * link**2) / 2
    return Reward(
        value=own * year,
        low=(own - margin) * year,
        high=(own + margin) * year,
        world=other * year,
        is_clear=abs(own - other)
        > _NINETY_FIVE * math.sqrt(max(0.0, doubt) / len(total)) + _ROUNDING,
    )


def _weekly_reward(returns: _Returns, risk_free: float) -> float | None:
    spread = statistics.stdev(returns)
    return (statistics.fmean(returns) - risk_free / _WEEKS_A_YEAR) / spread if spread else None


def _light(value: float, amber: float, red: float) -> Light:
    if value <= amber:
        return Light.GREEN
    return Light.AMBER if value <= red else Light.RED


def _bets_light(bets: float, in_funds: float, world_share: float) -> Light:
    """Un fonds est déjà un panier : un seul fonds Monde ne fait qu'un pari, mais un pari large."""
    if bets >= FEW_BETS or (in_funds > LEAST_COVERED and world_share >= AS_WIDE_AS_WORLD):
        return Light.GREEN
    return Light.AMBER if bets >= TOO_FEW_BETS or in_funds > LEAST_COVERED else Light.RED
