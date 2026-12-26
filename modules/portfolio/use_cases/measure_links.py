"""Mesure si deux prix bougent vraiment ensemble, une fois retirée la bourse mondiale.

Une seule mesure ne suffit pas : elle peut tenir à quelques journées, à une moitié de l'année ou à
la devise choisie. Un lien n'est dit solide que s'il résiste à tout cela. Même alors, il ne dit ni
lequel des deux entraîne l'autre, ni ce qui viendra.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from datetime import date
from itertools import combinations

from modules.portfolio.entities.trend import KnownLink, LinkCheck, LinkState, Topic
from modules.portfolio.use_cases.follow_prices import common_steps

# Un an de pas de trois jours en compte environ 80.
FEWEST_STEPS = 60
# Avec 80 pas, le hasard seul donne moins de 0,2 dans neuf cas sur dix.
_CLEAR = 0.4
_CLEAR_IN_EACH_HALF = 0.25
# Plus sévère : deux sens et une douzaine de liens, donc beaucoup d'occasions de se tromper.
_CLEAR_AHEAD = 0.35
_NINETY_FIVE = 1.96
# Une corrélation où l'on retire un troisième prix perd quatre observations.
_LOST_STEPS = 4
# Le fonds Monde est fait aux deux tiers d'actions américaines : une fois sa part retirée, ce qui
# reste des États-Unis bouge forcément à l'envers de tout le reste.
_NEVER_LINKED = frozenset((Topic.UNITED_STATES,))
# Une corrélation de 1 aurait une marge d'erreur infinie.
_ALMOST_ONE = 0.999999

# Ce qu'on lit partout, et le sens annoncé : vrai si les deux sont censés monter ensemble. Une
# obligation baisse quand les taux montent : « l'or craint les taux » se lit donc « l'or monte avec
# les obligations ».
KNOWN_LINKS: Mapping[KnownLink, tuple[Topic, Topic, bool]] = {
    KnownLink.OIL_AND_CANADIAN_DOLLAR: (Topic.OIL, Topic.CANADIAN_DOLLAR, True),
    KnownLink.OIL_AND_NORWEGIAN_KRONE: (Topic.OIL, Topic.NORWEGIAN_KRONE, True),
    KnownLink.COPPER_AND_AUSTRALIAN_DOLLAR: (Topic.COPPER, Topic.AUSTRALIAN_DOLLAR, True),
    KnownLink.COPPER_AND_CHINA: (Topic.COPPER, Topic.CHINA, True),
    KnownLink.GOLD_AND_AMERICAN_BONDS: (Topic.GOLD, Topic.AMERICAN_BONDS, True),
    KnownLink.DOLLAR_AND_EMERGING: (Topic.DOLLAR, Topic.EMERGING, False),
    KnownLink.REAL_ESTATE_AND_BONDS: (Topic.REAL_ESTATE, Topic.EURO_BONDS, True),
    KnownLink.BANKS_AND_BONDS: (Topic.BANKS, Topic.EURO_BONDS, False),
    KnownLink.CHIPS_AND_INTELLIGENCE: (
        Topic.SEMICONDUCTORS,
        Topic.ARTIFICIAL_INTELLIGENCE,
        True,
    ),
    KnownLink.INTELLIGENCE_AND_GRIDS: (Topic.ARTIFICIAL_INTELLIGENCE, Topic.POWER_GRIDS, True),
    KnownLink.INTELLIGENCE_AND_URANIUM: (Topic.ARTIFICIAL_INTELLIGENCE, Topic.URANIUM, True),
    KnownLink.OIL_AND_ENERGY: (Topic.OIL, Topic.ENERGY, True),
}

_Prices = Mapping[date, float]
_Step = tuple[float, ...]


def find_clear_links(
    series: Mapping[Topic, _Prices], world: _Prices
) -> Mapping[frozenset[Topic], float]:
    """Cherche, parmi tous les sujets, ceux qui bougent nettement ensemble.

    Args:
        series: Prix de chaque sujet, dans une même devise.
        world: Ceux du fonds Monde.

    Returns:
        La force de chaque lien net sur l'année et dans chacune de ses deux moitiés.
    """
    found = {}
    for first, second in combinations([topic for topic in series if topic not in _NEVER_LINKED], 2):
        steps = common_steps((series[first], series[second], world))
        if len(steps) >= FEWEST_STEPS and _is_clear(steps):
            found[frozenset((first, second))] = _strength(steps)
    return found


def check_known_links(
    series: Mapping[Topic, _Prices],
    world: _Prices,
    elsewhere: tuple[Mapping[Topic, _Prices], _Prices],
) -> tuple[LinkCheck, ...]:
    """Vérifie les liens qu'on lit partout.

    Args:
        series: Prix de chaque sujet, dans la devise choisie.
        world: Ceux du fonds Monde, dans la même devise.
        elsewhere: La même chose dans une autre devise. Deux prix écrits en euros baissent
            ensemble quand l'euro monte : un vrai lien se voit aussi ailleurs.

    Returns:
        Les liens mesurables. Il manque ceux dont un sujet est la devise choisie.
    """
    found = (
        _check(link, _steps(link, series, world), _steps(link, *elsewhere)) for link in KNOWN_LINKS
    )
    return tuple(check for check in found if check is not None)


def _steps(link: KnownLink, series: Mapping[Topic, _Prices], world: _Prices) -> list[_Step]:
    first, second, _ = KNOWN_LINKS[link]
    if first not in series or second not in series:
        return []
    return common_steps((series[first], series[second], world))


def _check(link: KnownLink, steps: list[_Step], elsewhere: list[_Step]) -> LinkCheck | None:
    if len(steps) < FEWEST_STEPS:
        return None
    first, second, is_same_way = KNOWN_LINKS[link]
    strength, middle = _strength(steps), len(steps) // 2
    low, high = _interval(strength, len(steps))
    return LinkCheck(
        link=link,
        first=first,
        second=second,
        is_same_way=is_same_way,
        state=_state(steps, elsewhere, 1 if is_same_way else -1),
        strength=strength,
        low=low,
        high=high,
        by_rank=_strength(_ranked(steps)),
        half_year=_strength(steps[middle:]),
        quarter=_strength(steps[-(len(steps) // 4) :]),
        before=_strength(steps[:middle]),
        elsewhere=_strength(elsewhere) if len(elsewhere) >= FEWEST_STEPS else None,
        steps=len(steps),
        ahead=_ahead(steps, first, second),
    )


def _state(steps: list[_Step], elsewhere: list[_Step], sign: int) -> LinkState:
    """Ce qu'il faut retenir d'un lien, `sign` étant le sens que tout le monde lui prête."""
    whole, middle = _strength(steps) * sign, len(steps) // 2
    before, after = (_strength(half) * sign for half in (steps[:middle], steps[middle:]))
    low, high = _interval(whole, len(steps))
    if high < 0:
        return LinkState.OPPOSITE
    if _has_changed(before, after, middle):
        if after < _CLEAR <= before:
            return LinkState.BROKEN
        if before < _CLEAR <= after:
            return LinkState.RECENT
    if _is_clear(steps):
        is_known_elsewhere = len(elsewhere) >= FEWEST_STEPS
        if is_known_elsewhere and _strength(elsewhere) * sign < _CLEAR_IN_EACH_HALF:
            return LinkState.ONE_CURRENCY
        return LinkState.HOLDS
    return LinkState.WEAK if low > 0 else LinkState.ABSENT


def _is_clear(steps: Sequence[_Step]) -> bool:
    """Vrai si le lien se voit sur l'année, dans ses deux moitiés, et sans ses jours extrêmes."""
    whole, middle = _strength(steps), len(steps) // 2
    sign = math.copysign(1, whole)
    return min(abs(whole), _strength(_ranked(steps)) * sign) >= _CLEAR and all(
        _strength(half) * sign >= _CLEAR_IN_EACH_HALF for half in (steps[:middle], steps[middle:])
    )


def _strength(steps: Sequence[_Step]) -> float:
    """Corrélation partielle de deux sujets, une fois retiré ce qu'ils doivent au fonds Monde."""
    first, second, world = zip(*steps, strict=True)
    together = _correlation(first, second)
    ours, theirs = (_correlation(one, world) for one in (first, second))
    rest = (1 - ours**2) * (1 - theirs**2)
    # Un sujet qui n'est rien d'autre que le fonds Monde n'a plus rien à comparer.
    return max(-1.0, min(1.0, (together - ours * theirs) / math.sqrt(rest))) if rest > 0 else 0.0


def _correlation(first: Sequence[float], second: Sequence[float]) -> float:
    try:
        return statistics.correlation(first, second)
    except statistics.StatisticsError:  # Un prix qui ne bouge jamais.
        return 0.0


def _ranked(steps: Sequence[_Step]) -> list[_Step]:
    """Remplace chaque variation par sa place parmi les autres (corrélation de Spearman).

    Une journée de krach ne compte alors pas plus que la deuxième plus forte baisse.
    """
    return list(zip(*(_places(moves) for moves in zip(*steps, strict=True)), strict=True))


def _places(moves: Sequence[float]) -> list[float]:
    """Place de chaque valeur. Des valeurs égales se partagent la même."""
    ordered = sorted(moves)
    first_place = {move: place for place, move in reversed(list(enumerate(ordered)))}
    count = {move: 0 for move in ordered}
    for move in ordered:
        count[move] += 1
    return [first_place[move] + (count[move] - 1) / 2 for move in moves]


def _interval(strength: float, steps: int) -> tuple[float, float]:
    """Où se trouve la vraie force, dans 95 cas sur 100 (méthode de Fisher)."""
    middle, width = _stretched(strength), _NINETY_FIVE / math.sqrt(steps - _LOST_STEPS)
    return math.tanh(middle - width), math.tanh(middle + width)


def _has_changed(before: float, after: float, steps: int) -> bool:
    """Vrai si l'écart entre deux moitiés de `steps` pas dépasse ce que donne le hasard."""
    gap = abs(_stretched(before) - _stretched(after))
    return gap > _NINETY_FIVE * math.sqrt(2 / (steps - _LOST_STEPS))


def _stretched(strength: float) -> float:
    return math.atanh(max(-_ALMOST_ONE, min(_ALMOST_ONE, strength)))


def _ahead(steps: Sequence[_Step], first: Topic, second: Topic) -> Topic | None:
    """Sujet qui bouge avant l'autre : trouvé sur une moitié de l'année, vérifié sur la suivante."""
    ours, theirs, _ = zip(*steps, strict=True)
    middle = len(steps) // 2
    for topic, early, late in ((first, ours, theirs), (second, theirs, ours)):
        found, checked = (
            _correlation(early[start:end][:-1], late[start:end][1:])
            for start, end in ((0, middle), (middle, len(steps)))
        )
        if min(abs(found), checked * math.copysign(1, found)) >= _CLEAR_AHEAD:
            return topic
    return None
