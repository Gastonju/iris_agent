"""Ce qu'ont fait les actions qui bougeaient comme une autre, pendant que celle-ci chutait.

Elles sont choisies sur les cours d'avant la chute : choisies après, elles le seraient parce
qu'elles ont chuté avec elle, et la comparaison tournerait en rond.

L'année se découpe en pas de trois jours de trois façons, qui ne donnent pas tout à fait les mêmes
voisines. Les trois comptent : avec une seule, le chiffre sauterait d'un jour à l'autre.
"""

from __future__ import annotations

import statistics
from collections.abc import Iterable
from datetime import date

from modules.portfolio.entities.idea import ChangeRange
from modules.portfolio.use_cases.follow_prices import (
    SAME_BET,
    STEP_DAYS,
    SharePrices,
    measure_gain,
    moves_together,
)

NEIGHBOURS = 15


def measure_neighbours(
    own: SharePrices, others: Iterable[SharePrices], since: date, until: date
) -> ChangeRange | None:
    """Mesure l'évolution du milieu des quinze actions qui bougeaient le plus comme celle-ci.

    Args:
        own: Cours bruts et sauts de prix de l'action.
        others: Ceux des autres sociétés, sans la sienne.
        since: Jour de son plus haut. Seuls les cours jusqu'à ce jour choisissent les voisines.
        until: Jour de son dernier cours.

    Returns:
        Ce que celle du milieu a fait entre ces deux jours, au moins et au plus selon le découpage.
        `None` si, pour l'un d'eux, moins de quinze actions se comparent à elle, ou si la moitié des
        quinze ne bougeaient pas vraiment comme elle.
    """
    before = _until(own, since)
    linked: list[list[tuple[float, float]]] = [[] for _ in range(STEP_DAYS)]
    for other in others:
        gain, past = measure_gain(*other, since, until), _until(other, since)
        if gain is None:
            continue
        for skipped, known in enumerate(linked):
            link = moves_together(before, past, skipped)
            if link is not None:
                known.append((link, gain.value))
    changes = [change for known in linked if (change := _middle(known)) is not None]
    return ChangeRange(min(changes), max(changes)) if len(changes) == STEP_DAYS else None


def _middle(known: Iterable[tuple[float, float]]) -> float | None:
    """Évolution du milieu des quinze actions les plus liées, si ce lien n'est pas un hasard."""
    closest = sorted(known, reverse=True)[:NEIGHBOURS]
    if len(closest) < NEIGHBOURS or statistics.median(link for link, _ in closest) <= SAME_BET:
        return None
    return statistics.median(change for _, change in closest)


def _until(share: SharePrices, last: date) -> SharePrices:
    prices, jumps = share
    return {day: price for day, price in prices.items() if day <= last}, jumps
