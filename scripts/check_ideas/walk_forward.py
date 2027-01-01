"""Un tri qui n'apprend que du passé, écrit avant de regarder ce qu'il aurait donné.

Les essais d'avant choisissaient leurs critères une fois pour toutes. Celui-ci fait ce qu'une
personne aurait pu faire : au 1er janvier de chaque année, il garde les critères qui ont marché
jusque-là, puis s'en sert pendant un an. L'année jugée n'a donc jamais servi à choisir. Il a été
écrit et enregistré le 1er janvier 2027, avant son premier essai. Rien ne s'y ajoute et aucun seuil
n'y change après coup.

Les règles :

- **Critères possibles** : les huit signaux de `hypotheses.py` qu'une étude indépendante a
  retrouvés, et la tendance du secteur (S11). Leur sens est celui de l'étude.
- **Apprendre** : un critère est gardé pour une année si son meilleur cinquième était en avance, en
  moyenne, sur les sociétés pour lesquelles il est connu. Seuls comptent les achats dont le résultat
  d'un an était déjà connu de tous au 1er janvier.
- **Note d'une société** : moyenne de ses rangs pour les critères gardés. Un rang inconnu compte
  comme celui du milieu. Il en faut au moins la moitié de connus, sinon elle n'est pas jugée.
- **R5** : le meilleur cinquième des notes du mois. **R6** : les dix meilleures notes du mois, ce
  que l'application pourrait montrer et qu'une personne pourrait acheter.
- **Années jugées** : à partir de `FIRST_YEAR`, pour avoir de quoi apprendre avant.

Le reste suit les règles communes de `hypotheses.py`. Pour réussir, il faut les quatre conditions de
`new_search.py`, et une cinquième : l'avance doit rester sûre en comptant toutes les recettes déjà
essayées sur ce même passé. Avec sept recettes sans aucun effet, l'une d'elles paraît bonne une fois
sur trois. La chance mesurée est donc multipliée par `RECIPES_TRIED`.

Ce qui était déjà connu ce jour-là, et qui rend l'essai moins sévère qu'il n'en a l'air : ce que
chaque critère a donné sur ces années. Le choix de chaque année n'en sait rien, mais la personne qui
a écrit les règles, si.

Relu après l'essai : la cinquième condition est trop indulgente. La part des tirages où l'avance
disparaît est plus petite que la vraie chance, mesurée par `luck`. La règle n'a pas été changée, et
aucun verdict ne changerait : R5 et R6 échouent des deux façons.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from itertools import product

from scripts.check_ideas.hypotheses import BEST_FIFTH, BEST_HALF, HYPOTHESES
from scripts.check_ideas.new_search import Choice
from scripts.check_ideas.new_trial import sector_trends, succeeds
from scripts.check_ideas.replay import Moment
from scripts.check_ideas.trial import Trial, at_random, rank, rank_signals, weigh
from scripts.check_ideas.verdict import COSTS, Result, once_a_year

FIRST_YEAR = 2016
SHOWN = 10
CANDIDATES: tuple[str, ...] = (
    *(hypothesis.signal for hypothesis in HYPOTHESES if hypothesis.is_replicated),
    Choice.SECTOR_TREND,
)
# Ce qui a été essayé sur ce passé, essais ratés compris : de S1 à S11, et de R0 à R6.
SIGNALS_TRIED, RECIPES_TRIED = 11, 7
# Une avance est sûre si la chance ne la donne pas plus d'une fois sur vingt.
_LUCK_ALLOWED = 0.05
_MIDDLE_RANK = 0.5


class Learned(StrEnum):
    """Les deux façons d'acheter essayées."""

    BEST_FIFTH = "R5"
    TEN_BEST = "R6"


LEARNED: Mapping[Learned, str] = {
    Learned.BEST_FIFTH: "Tri qui apprend, meilleur cinquième : la note des critères gardés.",
    Learned.TEN_BEST: "Tri qui apprend, dix sociétés : les dix meilleures notes du mois.",
}


@dataclass(frozen=True)
class _Month:
    """Les sociétés comparées un même jour, leurs rangs, et le jour où leurs gains sont connus."""

    day: date
    moments: Sequence[Moment]
    ranks: Mapping[str, Mapping[int, float]]
    settled: date


def try_walk_forward(moments: Iterable[Moment], fund: Mapping[date, float]) -> list[Trial]:
    """Essaie le tri qui apprend, sur les années qu'il n'a pas vues.

    Args:
        moments: Toutes les sociétés lisibles, chaque mois.
        fund: Cours du fonds de comparaison, par jour.

    Returns:
        Un essai par façon d'acheter dont au moins un achat est connu.
    """
    months = _by_month(moments)
    criteria = _learn(months)
    compared: list[Moment] = []
    judged: list[Moment] = []
    chosen: dict[Learned, list[Moment]] = {way: [] for way in Learned}
    for month in months:
        if month.day.year not in criteria:
            continue
        compared += month.moments
        scores = _score(month, criteria[month.day.year])
        ranks = rank(scores)
        ten = set(sorted(scores, key=lambda cik: (-scores[cik], cik))[:SHOWN])
        followed = [m for m in month.moments if m.cik in scores]
        judged += followed
        chosen[Learned.BEST_FIFTH] += [m for m in followed if ranks[m.cik] >= 1 - BEST_FIFTH]
        chosen[Learned.TEN_BEST] += [m for m in followed if m.cik in ten]
    trials = (weigh(way, chosen[way], judged, compared, fund) for way in Learned)
    return [replace(trial, is_kept=is_beyond_luck(trial)) for trial in trials if trial]


def learn(moments: Iterable[Moment]) -> dict[int, tuple[str, ...]]:
    """Critères gardés pour chaque année, d'après les seuls achats déjà terminés avant elle.

    Args:
        moments: Toutes les sociétés lisibles, chaque mois.
    """
    return _learn(_by_month(moments))


def is_beyond_luck(trial: Trial) -> bool:
    """Vrai si les cinq conditions écrites en tête sont réunies.

    Args:
        trial: L'essai d'une recette.
    """
    return (
        trial.judged is not None
        and succeeds(trial)
        and after_all_tries(trial.name, trial.judged.chance) < _LUCK_ALLOWED
    )


def after_all_tries(name: str, share: float) -> float:
    """La même part, en comptant tous les essais de cette sorte.

    Args:
        name: Un signal (« S… ») ou une recette (« R… »).
        share: Sa part, mesurée comme s'il était le seul essayé.
    """
    return min(1.0, share * (SIGNALS_TRIED if name.startswith("S") else RECIPES_TRIED))


def luck(result: Result) -> float:
    """Chance qu'un essai sans aucun effet paraisse aussi bon.

    Sans effet, chaque année aurait pu donner aussi bien l'avance contraire. Toutes les combinaisons
    sont comptées.

    Args:
        result: Résultat de l'essai.
    """
    brought = [lead * count for lead, count in result.by_year.values()]
    others = [sum(signed) for signed in product(*((lead, -lead) for lead in brought))]
    return statistics.fmean(total >= sum(brought) for total in others)


def _by_month(moments: Iterable[Moment]) -> list[_Month]:
    by_day: dict[date, list[Moment]] = defaultdict(list)
    for moment in moments:
        by_day[moment.day].append(moment)
    months = []
    for day, found in sorted(by_day.items()):
        compared = [moment for moment in found if moment.signals is not None]
        if not compared:
            continue
        # Une banque compte dans la tendance de son secteur, mais ne s'achète pas.
        trends = sector_trends(found)
        sector = rank({m.cik: trends[m.cik] for m in compared if m.cik in trends})
        ranks = {name.value: found for name, found in rank_signals(compared).items()}
        ranks[Choice.SECTOR_TREND.value] = sector
        months.append(_Month(day, compared, ranks, max(m.sold for m in compared)))
    return months


def _learn(months: Sequence[_Month]) -> dict[int, tuple[str, ...]]:
    settled = {month.day: month.settled for month in months}
    leads = {
        signal: [(settled[bought.day], lead) for bought, lead in _past_leads(signal, months)]
        for signal in CANDIDATES
    }
    kept = {}
    for year in range(FIRST_YEAR, max((month.day.year for month in months), default=0) + 1):
        start = date(year, 1, 1)
        known = {
            name: [lead for day, lead in found if day < start] for name, found in leads.items()
        }
        kept[year] = tuple(
            name for name, found in known.items() if found and statistics.fmean(found) > 0
        )
    return kept


def _past_leads(signal: str, months: Iterable[_Month]) -> list[tuple[Moment, float]]:
    """Avance de chaque achat d'un critère, sur les sociétés pour lesquelles il est connu."""
    known: list[Moment] = []
    best: list[Moment] = []
    for month in months:
        ranks = month.ranks[signal]
        followed = [m for m in month.moments if m.cik in ranks]
        known += followed
        best += [m for m in followed if ranks[m.cik] >= 1 - BEST_FIFTH]
    usual = at_random(known)
    return [(moment, moment.gain - COSTS - usual(moment)) for moment in once_a_year(best)]


def _score(month: _Month, criteria: Sequence[str]) -> dict[int, float]:
    """Note de chaque société dont au moins la moitié des critères gardés sont connus."""
    scores = {}
    for moment in month.moments:
        ranks = [month.ranks[name].get(moment.cik) for name in criteria]
        known = sum(found is not None for found in ranks)
        if known and known >= BEST_HALF * len(criteria):
            scores[moment.cik] = statistics.fmean(
                _MIDDLE_RANK if found is None else found for found in ranks
            )
    return scores
