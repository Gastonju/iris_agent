"""Compare les hypothèses d'un événement à ce que les prix ont fait depuis qu'il a commencé."""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping
from datetime import date, timedelta

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.news import Effect, Event, Move, Verdict
from modules.portfolio.entities.trend import Topic
from modules.portfolio.use_cases.event_recipes import EXPECTED
from modules.portfolio.use_cases.follow_prices import common_steps, measure_gain
from modules.portfolio.use_cases.measure_trends import Followed

_FEWEST_STEPS = 60
# En écarts-types de ce que ce prix fait d'habitude en autant de jours. Le hasard dépasse un
# écart-type une fois sur trois, et deux une fois sur vingt.
_LEANING, _CLEAR = 1.0, 2.0


def measure_effects(
    event: Event, since: date, followed: Mapping[Currency, Followed]
) -> tuple[Effect, ...]:
    """Mesure ce qu'a fait chaque sujet qu'un événement devrait toucher.

    Args:
        event: L'événement.
        since: Jour où il a commencé.
        followed: Prix des sujets, dans chaque devise. Vide si aucun cours n'a été lu.

    Returns:
        Toutes les hypothèses, y compris celles que les prix contredisent ou ne permettent pas de
        juger.
    """
    return tuple(
        Effect(topic, rises, _measure_moves(topic, rises, since, followed))
        for topic, rises in EXPECTED[event].items()
    )


def _measure_moves(
    topic: Topic, rises: bool, since: date, followed: Mapping[Currency, Followed]
) -> dict[Currency, Move]:
    found = {
        currency: _measure_move(known.topics[topic][1], known.world, rises, since)
        for currency, known in followed.items()
        if topic in known.topics
    }
    return {currency: move for currency, move in found.items() if move is not None}


def _measure_move(
    prices: Mapping[date, float], world: Mapping[date, float], rises: bool, since: date
) -> Move | None:
    last = max(prices)
    # Le cours du premier jour a déjà pu bouger : la mesure part de celui de la veille.
    eve = since - timedelta(days=1)
    ours, theirs = (measure_gain(known, (), eve, last) for known in (prices, world))
    steps = common_steps((prices, world))
    recent = common_steps(tuple(_from(known, eve) for known in (prices, world)))
    if ours is None or theirs is None or not recent or len(steps) < _FEWEST_STEPS:
        return None
    # Part de la bourse dans ce prix : une action monte quand tout monte, sans que l'événement y
    # soit pour rien.
    usual = statistics.linear_regression([w for _, w in steps], [own for own, _ in steps])
    noise = statistics.stdev(own - usual.slope * w for own, w in steps) * math.sqrt(len(recent))
    own_move = math.log1p(ours.value) - usual.slope * math.log1p(theirs.value)
    return Move(ours.value, theirs.value, _judge(own_move if rises else -own_move, noise))


def _judge(move: float, noise: float) -> Verdict:
    """Compare un mouvement, compté dans le sens attendu, à ce que ce prix fait d'habitude."""
    if not noise or abs(move) < _LEANING * noise:
        return Verdict.UNCLEAR
    if abs(move) < _CLEAR * noise:
        return Verdict.LEANS_EXPECTED if move > 0 else Verdict.LEANS_OPPOSITE
    return Verdict.AS_EXPECTED if move > 0 else Verdict.OPPOSITE


def _from(prices: Mapping[date, float], since: date) -> dict[date, float]:
    return {day: price for day, price in prices.items() if day >= since}
