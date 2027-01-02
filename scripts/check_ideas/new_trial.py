"""Essaie le tri de `new_search.py` contre des sociétés prises au hasard le même mois."""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date

from scripts.check_ideas.hypotheses import BEST_FIFTH, BEST_HALF, FEWEST_PURCHASES, Signal
from scripts.check_ideas.new_search import FEWEST_NEIGHBOURS, SECTOR_DIGITS, Choice
from scripts.check_ideas.replay import Moment
from scripts.check_ideas.trial import Trial, rank, weigh
from scripts.check_ideas.verdict import Result


def try_new_search(moments: Sequence[Moment], fund: Mapping[date, float]) -> list[Trial]:
    """Essaie la tendance du secteur, puis les deux recettes qui s'en servent.

    Args:
        moments: Toutes les sociétés lisibles, chaque mois. Celles qui ne se comparent pas aux
            autres, comme les banques, comptent dans la tendance de leur secteur.
        fund: Cours du fonds de comparaison, par jour.

    Returns:
        Un essai par choix dont au moins un achat est connu.
    """
    by_day: dict[date, list[Moment]] = defaultdict(list)
    for moment in moments:
        by_day[moment.day].append(moment)
    compared: list[Moment] = []
    # Pour chaque choix, les sociétés retenues et celles qu'il pouvait juger.
    chosen: dict[Choice, list[Moment]] = {choice: [] for choice in Choice}
    known: dict[Choice, list[Moment]] = {choice: [] for choice in Choice}
    for found in by_day.values():
        month = [moment for moment in found if moment.signals is not None]
        trends = sector_trends(found)
        sector = rank({m.cik: trends[m.cik] for m in month if m.cik in trends})
        reaction = rank(
            {
                m.cik: m.signals[Signal.RESULTS_REACTION]
                for m in month
                if m.signals and Signal.RESULTS_REACTION in m.signals
            }
        )
        compared += month
        followed = [m for m in month if m.cik in sector]
        # « Les mêmes chiffres connus » : secteur, réaction, et des comptes assez clairs.
        both = [m for m in followed if m.cik in reaction and m.is_sound is not None]
        confirmed = [
            m
            for m in both
            if m.is_sound and sector[m.cik] >= BEST_HALF and reaction[m.cik] >= BEST_HALF
        ]
        known[Choice.SECTOR_TREND] += followed
        chosen[Choice.SECTOR_TREND] += [m for m in followed if sector[m.cik] >= 1 - BEST_FIFTH]
        known[Choice.CONFIRMED] += both
        chosen[Choice.CONFIRMED] += confirmed
        known[Choice.CONFIRMED_GROWTH] += both
        chosen[Choice.CONFIRMED_GROWTH] += [m for m in confirmed if m.grew]
    trials = (weigh(choice, chosen[choice], known[choice], compared, fund) for choice in Choice)
    return [replace(trial, is_kept=succeeds(trial)) for trial in trials if trial]


def sector_trends(moments: Iterable[Moment]) -> dict[int, float]:
    """Tendance du secteur de chaque société, sans compter la société elle-même.

    Args:
        moments: Toutes les sociétés d'un même jour.

    Returns:
        L'évolution de l'action du milieu, pour les sociétés dont le métier en a assez d'autres.
    """
    sectors: dict[str, dict[int, float]] = defaultdict(dict)
    listed = list(moments)
    for moment in listed:
        if moment.half_year is not None:
            for digits in SECTOR_DIGITS:
                sectors[moment.sic[:digits]][moment.cik] = moment.half_year
    trends = {}
    for moment in listed:
        for digits in SECTOR_DIGITS:
            sector = sectors.get(moment.sic[:digits], {}) if moment.sic else {}
            others = [change for cik, change in sector.items() if cik != moment.cik]
            if len(others) >= FEWEST_NEIGHBOURS:
                trends[moment.cik] = statistics.median(others)
                break
    return trends


def without_best_year(result: Result) -> float | None:
    """Avance moyenne sans l'année qui a le plus apporté, `None` s'il n'y en a pas d'autre.

    Args:
        result: Résultat d'un groupe de sociétés.
    """
    brought = {year: lead * count for year, (lead, count) in result.by_year.items()}
    best = max(brought, key=brought.__getitem__)
    count = result.count - result.by_year[best][1]
    return (sum(brought.values()) - brought[best]) / count if count else None


def succeeds(trial: Trial) -> bool:
    """Vrai si les quatre conditions de `new_search.py` sont réunies.

    Args:
        trial: L'essai. Seul compte son résultat face aux sociétés jugées sur les mêmes chiffres.
    """
    judged = trial.judged
    if judged is None or judged.count < FEWEST_PURCHASES or judged.low <= 0:
        return False
    rest = without_best_year(judged)
    return (
        all(part is not None and part.lead > 0 for part in trial.judged_periods)
        and rest is not None
        and rest > 0
    )
