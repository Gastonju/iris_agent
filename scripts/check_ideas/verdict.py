"""Compare ce qu'ont donné les idées du passé à un fonds, et à des sociétés prises au hasard."""

from __future__ import annotations

import random
import statistics
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from modules.portfolio.use_cases.follow_prices import measure_gain
from scripts.check_ideas.replay import Moment

# Achat et vente chez un courtier, écart de prix compris.
COSTS = 0.005
_FOLLOWED = timedelta(days=365)
_DRAWS = 5_000
_SEED = 20261227
_LOW, _HIGH = 0.05, 0.95


@dataclass(frozen=True)
class Result:
    """Résultat d'un groupe de sociétés, un an après, frais compris.

    Attributes:
        count: Achats comptés, un seul par société et par an.
        gain: Gain moyen.
        median: Gain du milieu : la moitié ont fait pire.
        lead: Avance moyenne sur le repère, un fonds ou le hasard, aux mêmes dates.
        low: Bas de la marge d'erreur de cette avance, neuf chances sur dix.
        high: Haut de cette marge.
        ahead: Part des achats qui ont battu ce repère.
        halved: Part de ceux qui ont perdu au moins la moitié.
        vanished: Part de ceux dont l'action a disparu avant un an.
        by_year: Avance moyenne et nombre d'achats, par année d'achat.
        chance: Part des tirages de la marge d'erreur où l'avance disparaît.
    """

    count: int
    gain: float
    median: float
    lead: float
    low: float
    high: float
    ahead: float
    halved: float
    vanished: float
    by_year: Mapping[int, tuple[float, int]]
    chance: float


def once_a_year(moments: Iterable[Moment]) -> list[Moment]:
    """Un achat par société et par an, comme dans l'application.

    Args:
        moments: Moments d'un même groupe, dans n'importe quel ordre.
    """
    last: dict[int, date] = {}
    kept = []
    for moment in sorted(moments, key=lambda moment: (moment.day, moment.cik)):
        if moment.cik in last and moment.day - last[moment.cik] < _FOLLOWED:
            continue
        last[moment.cik] = moment.day
        kept.append(moment)
    return kept


def judge(
    moments: Iterable[Moment], fund: Mapping[date, float], keep: Callable[[Moment], bool]
) -> Result | None:
    """Mesure un groupe de sociétés face à un fonds.

    Args:
        moments: Tous les moments rejoués.
        fund: Cours du fonds de comparaison, par jour.
        keep: Vrai pour un moment du groupe.

    Returns:
        Son résultat, `None` si aucun achat ne se compare au fonds.
    """
    return measure(once_a_year(filter(keep, moments)), against_fund(fund))


def against_fund(fund: Mapping[date, float]) -> Callable[[Moment], float | None]:
    """Repère d'un achat : ce que le fonds a fait entre les deux mêmes jours.

    Args:
        fund: Cours du fonds, par jour.
    """

    def expected(moment: Moment) -> float | None:
        world = measure_gain(fund, (), moment.bought, moment.sold)
        return world.value if world else None

    return expected


def measure(
    purchases: Iterable[Moment], expected: Callable[[Moment], float | None]
) -> Result | None:
    """Mesure des achats face à un repère.

    Args:
        purchases: Achats, déjà réduits à un par société et par an.
        expected: Ce que le repère a fait pendant un achat, `None` s'il est inconnu.

    Returns:
        Leur résultat, `None` si aucun ne se compare au repère.
    """
    gains, leads = [], []
    by_year: dict[int, list[float]] = defaultdict(list)
    halved = vanished = 0
    for moment in purchases:
        usual = expected(moment)
        if usual is None:
            continue
        gain = moment.gain - COSTS
        gains.append(gain)
        leads.append(gain - usual)
        by_year[moment.day.year].append(gain - usual)
        halved += gain <= -0.5
        vanished += moment.vanished
    if not gains:
        return None
    low, high, chance = _margin(list(by_year.values()))
    return Result(
        len(gains),
        statistics.fmean(gains),
        statistics.median(gains),
        statistics.fmean(leads),
        low,
        high,
        sum(lead > 0 for lead in leads) / len(leads),
        halved / len(gains),
        vanished / len(gains),
        {year: (statistics.fmean(found), len(found)) for year, found in sorted(by_year.items())},
        chance,
    )


def _margin(years: Sequence[Sequence[float]]) -> tuple[float, float, float]:
    """Marge d'erreur d'une avance moyenne, et part des tirages où elle disparaît.

    Des années entières sont tirées au sort. Deux achats de la même année subissent la même
    bourse : les tirer un par un ferait croire à une précision qui n'existe pas.
    """
    draw = random.Random(_SEED)  # noqa: S311  # Des tirages reproductibles, pas un secret.
    means = sorted(
        statistics.fmean(lead for year in draw.choices(years, k=len(years)) for lead in year)
        for _ in range(_DRAWS)
    )
    without_lead = bisect_right(means, 0.0) / _DRAWS
    return means[int(_LOW * _DRAWS)], means[int(_HIGH * _DRAWS)], without_lead
