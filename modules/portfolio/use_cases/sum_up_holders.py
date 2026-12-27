"""Combien de grands gérants détiennent une société, lesquels, et ce qui a changé en un trimestre.

Leurs listes sont remplies à la main ou par des logiciels très différents : certaines donnent les
montants en milliers de dollars, d'autres écrivent un montant à la place d'un nombre d'actions. Le
prix qui s'en déduit est le même pour tout le monde : une ligne qui en donne un autre est écartée.

Une société a parfois plusieurs sortes d'actions, comme Alphabet. Elles n'ont pas toutes le même
prix : ce sont donc leurs montants qui s'additionnent, jamais leurs nombres.
"""

from __future__ import annotations

import heapq
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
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
# Par gérant : ce que valent ses actions, au prix du dernier trimestre.
_Worth = Mapping[int, float]


@dataclass(frozen=True)
class _Title:
    """Une sorte d'action. `before` : `None` si les deux dates ne se comparent pas."""

    now: _Worth
    before: _Worth | None


def sum_up_holders(
    titles: Iterable[tuple[Positions, Positions]],
    both: Collection[int],
    names: Mapping[int, str],
) -> CompanyHolders | None:
    """Résume ce que les gérants déclarent d'une société.

    Args:
        titles: Pour chaque sorte d'action, la position de chaque gérant, par numéro : maintenant,
            puis un trimestre plus tôt.
        both: Gérants qui ont donné leur liste aux deux dates. Les autres ne sont pas comparés : une
            liste absente ne dit pas que l'action a été vendue.
        names: Nom de chaque gérant.

    Returns:
        `None` s'ils sont trop peu nombreux pour que les erreurs se voient.
    """
    known = [title for now, before in titles if (title := _read_title(now, before, both))]
    if not known:
        return None
    worth = _added([title.now for title in known])
    largest = heapq.nlargest(_LARGEST, worth, key=lambda manager: (worth[manager], -manager))
    return CompanyHolders(
        managers=len(worth),
        value=round(sum(worth.values())),
        largest=tuple(BigHolder(names[m], round(worth[m])) for m in largest),
        moves=_compare(known, both),
    )


def _read_title(now: Positions, before: Positions, both: Collection[int]) -> _Title | None:
    price, shares = _agree(now)
    if len(shares) < FEWEST_MANAGERS:
        return None
    _, earlier = _agree(before)
    worth, old = (
        {manager: price * count for manager, count in held.items()} for held in (shares, earlier)
    )
    return _Title(worth, old if _are_comparable(_only(worth, both), _only(old, both)) else None)


def _added(parts: Iterable[_Worth]) -> _Worth:
    total: defaultdict[int, float] = defaultdict(float)
    for part in parts:
        for manager, worth in part.items():
            total[manager] += worth
    return total


def _only(worth: _Worth, managers: Collection[int]) -> _Worth:
    return {manager: amount for manager, amount in worth.items() if manager in managers}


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


def _are_comparable(now: _Worth, before: _Worth) -> bool:
    """Faux si l'action a été divisée, ou a changé de numéro, entre les deux dates."""
    ratios = [now[manager] / before[manager] for manager in now.keys() & before.keys()]
    lowest, highest = _USUAL_RATIO
    fewest, most = sorted((len(now), len(before)))
    return bool(ratios) and lowest < median(ratios) < highest and most <= _MOST_ARRIVALS * fewest


def _compare(titles: Sequence[_Title], both: Collection[int]) -> HolderMoves | None:
    """Ce qui a changé, `None` si la principale sorte d'action ne se compare pas."""
    if max(titles, key=lambda title: sum(title.now.values())).before is None:
        return None
    pairs = [(title.now, title.before) for title in titles if title.before is not None]
    new = _only(_added(now for now, _ in pairs), both)
    old = _only(_added(before for _, before in pairs), both)
    gaps = [new.get(manager, 0) - old.get(manager, 0) for manager in new.keys() | old.keys()]
    return HolderMoves(
        more=sum(gap > 0 for gap in gaps),
        fewer=sum(gap < 0 for gap in gaps),
        change=sum(new.values()) / sum(old.values()) - 1,
    )
