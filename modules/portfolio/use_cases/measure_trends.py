"""Mesure les tendances : ce qu'a fait chaque sujet, et ce qui bouge vraiment avec lui.

Un lien n'est jamais supposé : il est mesuré sur l'année écoulée, et doit tenir dans chacune de ses
deux moitiés. Presque tout monte et descend avec la bourse mondiale : cette part commune est
retirée, sinon tout semblerait lié à tout.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import combinations, pairwise

from modules.portfolio.entities.corporate_action import is_jump
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.trend import (
    Caveat,
    Gains,
    Link,
    Product,
    Topic,
    Trend,
    TrendBook,
    TrendKind,
)
from modules.portfolio.use_cases.convert_prices import convert_closes
from modules.portfolio.use_cases.follow_prices import (
    OLDEST_NEIGHBOUR,
    common_steps,
    measure_decline,
    measure_gain,
)
from modules.portfolio.use_cases.track_ideas import WORLD_FUND
from modules.portfolio.use_cases.trend_recipes import POPULAR_LINKS, RECIPES, Recipe

_YEAR, _HALF_YEAR, _MONTH = timedelta(days=365), timedelta(days=182), timedelta(days=30)
# Le premier cours d'une période peut tomber quelques jours plus tôt : un jour férié, un week-end.
HISTORY = _YEAR + OLDEST_NEIGHBOUR
# Une année compte environ 255 jours de bourse. Un produit qui s'échange peu en a moins.
_FEWEST_PRICES = 200
_FEWEST_STEPS = 60
# Avec 80 pas, le hasard seul donne moins de 0,2 dans neuf cas sur dix.
_CLEAR_LINK = 0.4
_CLEAR_LINK_IN_EACH_HALF = 0.25
_MOST_LINKS = 5
_BIG_RISE, _BIG_FALL = 0.5, -0.2
_BIG_SHAKE = 2.0
# Sous deux points d'écart, dire « moins bien » serait exagéré.
_CLEAR_LAG = 0.02
# Une devise ou un emprunt d'État n'ont pas à faire mieux que la bourse.
_COMPARED_WITH_WORLD = frozenset((TrendKind.RAW_MATERIAL, TrendKind.SECTOR, TrendKind.COUNTRY))
# Le fonds Monde est fait aux deux tiers d'actions américaines : une fois sa part retirée, ce qui
# reste des États-Unis bouge forcément à l'envers de tout le reste.
_NEVER_LINKED = frozenset((Topic.UNITED_STATES,))

_Prices = Mapping[date, float]
_Rates = Mapping[date, Mapping[str, float]]


@dataclass(frozen=True)
class Followed:
    """Prix comparables d'un bout à l'autre, dans une devise.

    Attributes:
        world: Ceux du fonds Monde.
        topics: Pour chaque sujet mesurable, le code du produit suivi, vide pour une devise, et ses
            prix.
    """

    world: _Prices
    topics: Mapping[Topic, tuple[str, _Prices]]


def follow_topics(prices: Mapping[str, _Prices], rates: _Rates, currency: Currency) -> Followed:
    """Choisit le prix qui suit chaque sujet, et le passe dans une devise.

    Args:
        prices: Cours en euros de chaque produit et du fonds Monde, par code ISIN et par jour.
        rates: Unités de chaque devise pour un euro, par jour. L'euro y est, à 1.
        currency: Devise voulue.

    Returns:
        Les sujets mesurables. Il manque la devise elle-même, et ce dont les cours sont absents,
        trop vieux, trop rares ou coupés par une division de parts.

    Raises:
        ValueError: Le fonds Monde n'a pas de cours utilisable : rien ne peut lui être comparé.
    """
    to_currency = {day: known[currency] for day, known in rates.items()}
    world = _recent(convert_closes(prices.get(WORLD_FUND, {}), to_currency))
    if not world or not _is_usable(world, max(world)):
        raise ValueError("cours du fonds Monde absents ou inutilisables")
    found = {
        topic: _follow(recipe, prices, rates, to_currency, max(world))
        for topic, recipe in RECIPES.items()
        if recipe.currency != currency
    }
    return Followed(world, {topic: known for topic, known in found.items() if known is not None})


def measure_trends(
    prices: Mapping[str, _Prices],
    rates: _Rates,
    fees: Mapping[str, float],
    currency: Currency,
) -> TrendBook:
    """Mesure tous les sujets dans une devise.

    Args:
        prices: Cours en euros de chaque produit et du fonds Monde, par code ISIN et par jour.
        rates: Unités de chaque devise pour un euro, par jour. L'euro y est, à 1.
        fees: Frais annuels connus, en part du montant, par code ISIN.
        currency: Devise où tout est mesuré.

    Returns:
        Les sujets mesurables (voir `follow_topics`).

    Raises:
        ValueError: Le fonds Monde n'a pas de cours utilisable : rien ne peut lui être comparé.
    """
    followed = follow_topics(prices, rates, currency)
    world, last = followed.world, max(followed.world)
    series = {topic: known for topic, (_, known) in followed.topics.items()}
    links = _measure_links(series, world)
    benchmark = _gains(world)
    # Un produit sans cours récent ne s'achète plus, ou presque : son fonds a pu fermer.
    alive = {isin for isin, known in prices.items() if known and _is_recent(known, last)}
    trends = (
        _describe(topic, isin, known, (world, benchmark), links, _products(topic, alive, fees))
        for topic, (isin, known) in followed.topics.items()
    )
    return TrendBook(last, benchmark, tuple(trend for trend in trends if trend is not None))


def _follow(
    recipe: Recipe,
    prices: Mapping[str, _Prices],
    rates: _Rates,
    to_currency: _Prices,
    last: date,
) -> tuple[str, _Prices] | None:
    """Prix d'un sujet, et le code du produit qui le donne."""
    if recipe.currency:
        known = {
            day: to_currency[day] / day_rates[recipe.currency]
            for day, day_rates in rates.items()
            if day <= last and recipe.currency in day_rates
        }
        candidates = [("", known)]
    else:
        candidates = [
            (isin, convert_closes(prices.get(isin, {}), to_currency)) for isin in recipe.products
        ]
    for isin, found in candidates:
        recent = _recent(found)
        if _is_usable(recent, last):
            return isin, recent
    return None


def _recent(prices: _Prices) -> _Prices:
    if not prices:
        return {}
    first = max(prices) - HISTORY
    return {day: price for day, price in prices.items() if day >= first}


def _is_usable(prices: _Prices, last: date) -> bool:
    """Vrai si les cours sont récents, assez nombreux, et sans saut.

    Un fonds divise parfois ses parts par cent. Le vrai mouvement de ce jour-là s'y perd : plutôt
    que de l'estimer, Iris prend le produit suivant.
    """
    if len(prices) < _FEWEST_PRICES or not _is_recent(prices, last):
        return False
    return not any(is_jump(prices[a], prices[b]) for a, b in pairwise(sorted(prices)))


def _is_recent(prices: _Prices, last: date) -> bool:
    return last - max(prices) <= OLDEST_NEIGHBOUR


def _gains(prices: _Prices) -> Gains:
    last = max(prices)

    def since(period: timedelta) -> float | None:
        gain = measure_gain(prices, (), last - period, last)
        return None if gain is None else gain.value

    return Gains(since(_MONTH), since(_HALF_YEAR), since(_YEAR))


def _measure_links(
    series: Mapping[Topic, _Prices], world: _Prices
) -> Mapping[frozenset[Topic], tuple[float, bool]]:
    """Force du lien entre deux sujets, et s'il est net."""
    found = {}
    for first, second in combinations([topic for topic in series if topic not in _NEVER_LINKED], 2):
        steps = common_steps((series[first], series[second], world))
        if len(steps) >= _FEWEST_STEPS:
            found[frozenset((first, second))] = _link(steps)
    return found


def _link(steps: Sequence[tuple[float, ...]]) -> tuple[float, bool]:
    middle = len(steps) // 2
    whole, *halves = (_without_world(part) for part in (steps, steps[:middle], steps[middle:]))
    is_clear = abs(whole) >= _CLEAR_LINK and all(
        half * math.copysign(1, whole) >= _CLEAR_LINK_IN_EACH_HALF for half in halves
    )
    return whole, is_clear


def _without_world(steps: Sequence[tuple[float, ...]]) -> float:
    """Corrélation partielle de deux sujets, une fois retiré ce qu'ils doivent au fonds Monde."""
    first, second, world = zip(*steps, strict=True)
    try:
        together = statistics.correlation(first, second)
        ours, theirs = (statistics.correlation(one, world) for one in (first, second))
    except statistics.StatisticsError:  # Un prix qui ne bouge jamais.
        return 0.0
    rest = (1 - ours**2) * (1 - theirs**2)
    # Un sujet qui n'est rien d'autre que le fonds Monde n'a plus rien à comparer.
    return max(-1.0, min(1.0, (together - ours * theirs) / math.sqrt(rest))) if rest > 0 else 0.0


def _products(
    topic: Topic, alive: Collection[str], fees: Mapping[str, float]
) -> tuple[Product, ...]:
    """Produits encore échangés, le moins cher en premier. Sans frais connus, ils sont derniers."""
    found = [
        Product(isin, name, fees.get(isin))
        for isin, name in RECIPES[topic].products.items()
        if isin in alive
    ]
    return tuple(
        sorted(found, key=lambda product: math.inf if product.fee is None else product.fee)
    )


def _describe(
    topic: Topic,
    isin: str,
    prices: _Prices,
    benchmark: tuple[_Prices, Gains],
    links: Mapping[frozenset[Topic], tuple[float, bool]],
    products: tuple[Product, ...],
) -> Trend | None:
    recipe = RECIPES[topic]
    world, world_gains = benchmark
    decline = measure_decline(prices, ())
    steps = common_steps((prices, world))
    if decline is None or len(steps) < _FEWEST_STEPS:
        return None
    ours, theirs = (statistics.stdev(moves) for moves in zip(*steps, strict=True))
    gains, shake = _gains(prices), ours / theirs
    clear = [
        Link(other, strength)
        for pair, (strength, is_clear) in links.items()
        if is_clear and topic in pair
        for other in pair - {topic}
    ]
    absent = [
        Link(other, links[pair][0])
        for pair in map(frozenset, POPULAR_LINKS)
        if topic in pair and pair in links and not links[pair][1]
        for other in pair - {topic}
    ]
    return Trend(
        topic=topic,
        kind=recipe.kind,
        price_day=max(prices),
        measured_with=isin,
        gains=gains,
        fall=decline.fall,
        shake=shake,
        links=tuple(sorted(clear, key=lambda link: -abs(link.strength))[:_MOST_LINKS]),
        absent_links=tuple(absent),
        caveats=(
            *_measured_caveats(recipe.kind, gains, world_gains, decline.fall, shake),
            *recipe.caveats,
        ),
        products=products,
    )


def _measured_caveats(
    kind: TrendKind, gains: Gains, world: Gains, fall: float, shake: float
) -> list[Caveat]:
    """Raisons de se méfier que les cours montrent, la plus forte en premier."""
    found = []
    if gains.year is not None and gains.year >= _BIG_RISE:
        found.append(Caveat.ALREADY_UP)
    if fall <= _BIG_FALL:
        found.append(Caveat.TURNED)
    if (
        kind in _COMPARED_WITH_WORLD
        and gains.year is not None
        and world.year is not None
        and world.year - gains.year >= _CLEAR_LAG
    ):
        found.append(Caveat.BEHIND_WORLD)
    if shake >= _BIG_SHAKE:
        found.append(Caveat.SHAKY)
    return found
