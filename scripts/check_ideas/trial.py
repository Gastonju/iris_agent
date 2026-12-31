"""Essaie chaque signal et chaque recette contre des sociétés prises au hasard le même mois."""

from __future__ import annotations

import statistics
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from scripts.check_ideas.hypotheses import (
    BEST_FIFTH,
    BEST_HALF,
    FEWEST_PURCHASES,
    HYPOTHESES,
    PERIODS,
    REPLICATED_RECIPES,
    Better,
    Recipe,
    Signal,
)
from scripts.check_ideas.replay import Moment
from scripts.check_ideas.verdict import COSTS, Result, against_fund, measure, once_a_year

_SOLID = (Signal.CASH_YIELD, Signal.GROSS_PROFIT, Signal.NEW_SHARES)
_GUARDS = (Signal.CASH_YIELD, Signal.GROSS_PROFIT)

# Rang de chaque société d'un mois, de 0 (à éviter) à 1 (à acheter), pour chaque signal connu.
_Ranks = dict[Signal, dict[int, float]]


@dataclass(frozen=True)
class Trial:
    """Ce qu'a donné un signal ou une recette.

    Attributes:
        name: Son code, `S1` ou `R1`.
        known: Part des sociétés comparées pour lesquelles il est connu.
        whole: Résultat face aux sociétés prises au hasard.
        periods: Le même, pour chaque période de `PERIODS`. `None` sans aucun achat.
        judged: Les mêmes achats, face aux seules sociétés pour lesquelles il est connu, le même
            jour : ce qu'il apporte vraiment, sans ce que l'on gagne à avoir des comptes complets.
            Ne décide de rien, pour ne pas changer la règle écrite d'avance.
        judged_periods: Le même, pour chaque période.
        fund: Le même, face au fonds.
        is_kept: Vrai si les trois conditions sont réunies.
    """

    name: str
    known: float
    whole: Result
    periods: tuple[Result | None, ...]
    judged: Result | None
    judged_periods: tuple[Result | None, ...]
    fund: Result | None
    is_kept: bool


def try_all(moments: Iterable[Moment], fund: Mapping[date, float]) -> list[Trial]:
    """Essaie les signaux puis les recettes.

    Args:
        moments: Toutes les sociétés lisibles, chaque mois, et pas seulement celles en chute.
        fund: Cours du fonds de comparaison, par jour.

    Returns:
        Un essai par signal ou recette dont au moins un achat est connu.
    """
    compared = [moment for moment in moments if moment.signals is not None]
    by_day: dict[date, list[Moment]] = defaultdict(list)
    for moment in compared:
        by_day[moment.day].append(moment)
    ranks = {day: _rank_signals(found) for day, found in by_day.items()}

    by_chance = _at_random(compared)

    def attempt(name: str, chosen: list[Moment], known: list[Moment], replicated: bool) -> None:
        bought = once_a_year(chosen)
        whole = measure(bought, by_chance)
        if whole is None:
            return
        among_known = _at_random(known)
        periods = _by_period(bought, by_chance)
        ahead = whole.lead > 0 and all(result and result.lead > 0 for result in periods)
        trials.append(
            Trial(
                name,
                len(known) / len(compared),
                whole,
                periods,
                measure(bought, among_known),
                _by_period(bought, among_known),
                measure(bought, against_fund(fund)),
                replicated and ahead,
            )
        )

    trials: list[Trial] = []
    for hypothesis in HYPOTHESES:
        signal = hypothesis.signal
        known = [m for m in compared if m.signals and signal in m.signals]
        least = 0.0 if hypothesis.better is Better.YES else 1 - BEST_FIFTH
        chosen = [m for m in known if ranks[m.day][signal].get(m.cik, -1.0) >= least]
        attempt(signal, chosen, known, hypothesis.is_replicated)
    for recipe, (chosen, known) in _follow_recipes(compared, ranks).items():
        enough = len(once_a_year(chosen)) >= FEWEST_PURCHASES
        attempt(recipe, chosen, known, recipe in REPLICATED_RECIPES and enough)
    return trials


def _at_random(moments: Iterable[Moment]) -> Callable[[Moment], float]:
    """Repère : ce qu'ont rapporté en moyenne ces sociétés, achetées le même jour."""
    gains: dict[date, list[float]] = defaultdict(list)
    for moment in moments:
        gains[moment.day].append(moment.gain)
    usual = {day: statistics.fmean(found) - COSTS for day, found in gains.items()}
    return lambda moment: usual[moment.day]


def _by_period(
    bought: Sequence[Moment], expected: Callable[[Moment], float]
) -> tuple[Result | None, ...]:
    return tuple(
        measure([m for m in bought if first <= m.day.year <= last], expected)
        for first, last in PERIODS
    )


def _rank_signals(moments: Sequence[Moment]) -> _Ranks:
    """Classe les sociétés d'un même mois. Un signal « oui ou non » ne garde que les « oui »."""
    ranks: _Ranks = {}
    for hypothesis in HYPOTHESES:
        signal = hypothesis.signal
        known = {m.cik: m.signals[signal] for m in moments if m.signals and signal in m.signals}
        if hypothesis.better is Better.YES:
            ranks[signal] = {cik: 1.0 for cik, value in known.items() if value}
        else:
            sign = 1 if hypothesis.better is Better.HIGH else -1
            ranks[signal] = rank({cik: sign * value for cik, value in known.items()})
    return ranks


def rank(values: Mapping[int, float]) -> dict[int, float]:
    """Place chaque société entre 0 et 1 : la part de celles qu'elle dépasse.

    À égalité, toutes ont le rang du milieu de leur groupe.

    Args:
        values: Valeur de chaque société, la plus grande étant la meilleure.
    """
    ordered = sorted(values.values())
    return {
        cik: (bisect_left(ordered, value) + bisect_right(ordered, value)) / 2 / len(ordered)
        for cik, value in values.items()
    }


def _follow_recipes(
    compared: Sequence[Moment], ranks: Mapping[date, _Ranks]
) -> dict[Recipe, tuple[list[Moment], list[Moment]]]:
    """Pour chaque recette, les sociétés choisies et celles qu'elle pouvait juger."""
    ideas = [moment for moment in compared if moment.is_idea]
    solid = {day: _solid(found) for day, found in ranks.items()}
    judged = _keep(compared, lambda m: m.cik in solid[m.day])
    guarded = _keep(ideas, lambda m: all(m.cik in ranks[m.day][s] for s in _GUARDS))
    return {
        Recipe.TODAY: (ideas, list(compared)),
        Recipe.SOLID: (_keep(judged, lambda m: solid[m.day][m.cik] >= 1 - BEST_FIFTH), judged),
        Recipe.GUARDED: (
            _keep(guarded, lambda m: all(ranks[m.day][s][m.cik] >= BEST_HALF for s in _GUARDS)),
            _keep(compared, lambda m: all(m.cik in ranks[m.day][s] for s in _GUARDS)),
        ),
    }


def _keep(moments: Iterable[Moment], wanted: Callable[[Moment], bool]) -> list[Moment]:
    return [moment for moment in moments if wanted(moment)]


def _solid(ranks: _Ranks) -> dict[int, float]:
    """Rang de la moyenne des trois rangs, pour les sociétés qui les ont tous."""
    judged = set.intersection(*(set(ranks[signal]) for signal in _SOLID))
    return rank({cik: statistics.fmean(ranks[signal][cik] for signal in _SOLID) for cik in judged})
