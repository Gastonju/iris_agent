"""Combien de grands gérants détiennent une action, lesquels, et ce qui a changé en un trimestre.

Leurs listes sont remplies à la main ou par des logiciels très différents : certaines donnent les
montants en milliers de dollars, d'autres écrivent un montant à la place d'un nombre d'actions. Le
prix qui s'en déduit est le même pour tout le monde : une ligne qui en donne un autre est écartée.
"""

from __future__ import annotations

import heapq
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from statistics import median

from modules.portfolio.entities.big_holder import BigHolder, CompanyHolders, HolderMoves

# Avec moins de gérants, une seule liste mal remplie fausserait tout.
FEWEST_MANAGERS = 10
_LARGEST = 3
_THOUSAND = 1_000
# Un gérant peut retenir un autre cours que celui de la bourse, jamais le double.
_PRICE_GAP = 2.0
# D'ordinaire, le gérant du milieu garde presque le même nombre d'actions. S'il en a la moitié de
# plus, c'est que l'action a été divisée.
_USUAL_RATIO = (0.75, 1.33)
# Une fusion donne un nouveau numéro à l'action : presque personne ne semble l'avoir eue avant.
_MOST_ARRIVALS = 2


@dataclass(frozen=True, slots=True)
class Position:
    """Ce qu'un gérant déclare d'une action.

    Attributes:
        shares: Nombre d'actions.
        value: Leur montant, en dollars ou en milliers de dollars.
    """

    shares: float
    value: float


Positions = Mapping[int, Position]


def sum_up_holders(
    now: Positions, before: Positions, both: Collection[int], names: Mapping[int, str]
) -> CompanyHolders | None:
    """Résume ce que les gérants déclarent d'une action.

    Args:
        now: Position de chaque gérant, par numéro.
        before: Les mêmes, un trimestre plus tôt.
        both: Gérants qui ont donné leur liste aux deux dates. Les autres ne sont pas comparés : une
            liste absente ne dit pas que l'action a été vendue.
        names: Nom de chaque gérant.

    Returns:
        `None` s'ils sont trop peu nombreux pour que les erreurs se voient.
    """
    price, shares = _agree(now)
    if len(shares) < FEWEST_MANAGERS:
        return None
    largest = heapq.nlargest(_LARGEST, shares, key=lambda manager: (shares[manager], -manager))
    return CompanyHolders(
        managers=len(shares),
        value=round(price * sum(shares.values())),
        largest=tuple(BigHolder(names[m], round(price * shares[m])) for m in largest),
        moves=_compare(shares, _agree(before)[1], both),
    )


def _agree(positions: Positions) -> tuple[float, dict[int, float]]:
    """Prix sur lequel les gérants s'accordent, et les actions de ceux qui le confirment."""
    prices = {
        manager: position.value / position.shares
        for manager, position in positions.items()
        if position.shares > 0 and position.value > 0
    }
    if not prices:
        return 0.0, {}
    price = median(prices.values())
    kept = {
        manager: positions[manager].shares
        for manager, found in prices.items()
        if any(1 / _PRICE_GAP < found * unit / price < _PRICE_GAP for unit in (1, _THOUSAND))
    }
    return price, kept


def _compare(
    now: Mapping[int, float], before: Mapping[int, float], both: Collection[int]
) -> HolderMoves | None:
    old = {manager: shares for manager, shares in before.items() if manager in both}
    new = {manager: shares for manager, shares in now.items() if manager in both}
    ratios = [new[manager] / old[manager] for manager in new.keys() & old.keys()]
    lowest, highest = _USUAL_RATIO
    is_same = ratios and lowest < median(ratios) < highest
    if not is_same or max(len(old), len(new)) > _MOST_ARRIVALS * min(len(old), len(new)):
        return None
    gaps = [new.get(manager, 0) - old.get(manager, 0) for manager in new.keys() | old.keys()]
    return HolderMoves(
        more=sum(gap > 0 for gap in gaps),
        fewer=sum(gap < 0 for gap in gaps),
        change=sum(new.values()) / sum(old.values()) - 1,
    )
