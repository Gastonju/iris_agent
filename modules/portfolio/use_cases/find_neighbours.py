"""Ce qu'ont fait les actions qui bougeaient comme une autre, pendant que celle-ci chutait.

Elles sont choisies sur les cours d'avant la chute : choisies après, elles le seraient parce
qu'elles ont chuté avec elle, et la comparaison tournerait en rond.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable
from datetime import date

from modules.portfolio.use_cases.follow_prices import SharePrices, measure_gain, moves_together

NEIGHBOURS = 15


def measure_neighbours(
    own: SharePrices, others: Iterable[SharePrices], since: date, until: date
) -> float | None:
    """Mesure l'évolution du milieu des quinze actions qui bougeaient le plus comme celle-ci.

    Args:
        own: Cours bruts et sauts de prix de l'action.
        others: Ceux des autres sociétés, sans la sienne.
        since: Jour de son plus haut. Seuls les cours jusqu'à ce jour choisissent les voisines.
        until: Jour de son dernier cours.

    Returns:
        -0,28 si celle du milieu a perdu 28 % entre ces deux jours. `None` si moins de quinze
        actions se comparent à elle.
    """
    before = _until(own, since)
    known = []
    for other in others:
        gain = measure_gain(*other, since, until)
        link = moves_together(before, _until(other, since)) if gain else None
        if gain is not None and link is not None:
            known.append((link, gain.value))
    if len(known) < NEIGHBOURS:
        return None
    closest = sorted(known, reverse=True)[:NEIGHBOURS]
    return statistics.median(change for _, change in closest)


def _until(share: SharePrices, last: date) -> SharePrices:
    prices, jumps = share
    return {day: price for day, price in prices.items() if day <= last}, jumps
