"""Contrôle un relevé au centime : solde de départ + opérations = solde d'arrivée ?

Les opérations sont reçues dans l'ordre du relevé, qui va parfois du plus récent au plus ancien :
les soldes disent eux-mêmes dans quel sens il se lit.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from itertools import groupby, pairwise

from modules.finance_tracker.entities.bank_statement import BalanceCheck

# Deux lignes peuvent se suivre par hasard, pas quatre.
_LEAST_TO_PROVE = 4


@dataclass(frozen=True)
class Step:
    """Une opération du relevé.

    Attributes:
        amount: Son montant, `None` s'il est illisible.
        balance: Le solde écrit à côté, `None` s'il n'y en a pas.
        day: Son jour, `None` s'il est illisible.
    """

    amount: Decimal | None = field(repr=False)
    balance: Decimal | None = field(default=None, repr=False)
    day: date | None = None


@dataclass(frozen=True)
class Verdict:
    """Ce que les soldes prouvent.

    Attributes:
        check: Le contrôle.
        gap: De combien il est faux, toujours positif, `None` sinon.
        closing: Solde d'arrivée, `None` si rien ne le dit : le dernier écrit. Les opérations plus
            récentes, qui n'en ont pas, n'y sont pas encore comptées.
        is_newest_first: Le relevé commence par la fin. `None` si les soldes ne le disent pas.
    """

    check: BalanceCheck = BalanceCheck.IMPOSSIBLE
    gap: Decimal | None = field(default=None, repr=False)
    closing: Decimal | None = field(default=None, repr=False)
    is_newest_first: bool | None = None


@dataclass(frozen=True)
class _Reading:
    """Le relevé lu dans un sens."""

    is_newest_first: bool
    closing: Decimal
    gap: Decimal
    # Lignes dont le solde découle de la précédente.
    links: int

    @property
    def strength(self) -> tuple[bool, int]:
        """De quoi comparer deux sens."""
        return not self.gap, self.links


def check_each_line(steps: Sequence[Step], seems_newest_first: bool) -> Verdict:
    """Contrôle avec le solde écrit après chaque opération.

    Args:
        steps: Les opérations, dans l'ordre du relevé.
        seems_newest_first: Ce que disent les dates, quand les soldes ne tranchent pas.
    """
    steps = _whole_days(steps)
    known = [step.balance for step in steps if step.balance is not None]
    if len(known) > 1 and len(set(known)) == 1 and sum(bool(step.amount) for step in steps) > 1:
        # Le même solde partout alors que l'argent bouge : c'est celui du jour où la personne a
        # téléchargé son relevé.
        return Verdict(closing=known[0])
    ways = (_read(steps, way) for way in (seems_newest_first, not seems_newest_first))
    readings = [reading for reading in ways if reading is not None]
    if not readings:
        return Verdict(closing=steps[0 if seems_newest_first else -1].balance if steps else None)
    best = max(readings, key=lambda reading: reading.strength)
    if best.gap and (closing := _closing_of_any_order(steps)) is not None:
        return Verdict(BalanceCheck.RIGHT, closing=closing)
    is_proven = sum(reading.strength == best.strength for reading in readings) == 1
    return Verdict(
        BalanceCheck.WRONG if best.gap else BalanceCheck.RIGHT,
        best.gap or None,
        best.closing,
        best.is_newest_first if is_proven else None,
    )


def follow_each_other(steps: Sequence[Step]) -> bool:
    """Vrai si chaque solde est le précédent plus l'opération, sans une exception.

    Deux colonnes de nombres qui se suivent ainsi sont, à coup sûr, les montants et les soldes.

    Args:
        steps: Les opérations, dans un ordre ou dans l'autre.
    """
    balances = [step.balance for step in steps]
    if len(steps) < _LEAST_TO_PROVE or None in balances or len(set(balances)) == 1:
        return False
    readings = (_read(steps, way) for way in (False, True))
    return any(reading is not None and reading.links == len(steps) - 1 for reading in readings)


def move_like_amounts(steps: Sequence[Step]) -> bool:
    """Vrai si chaque solde s'éloigne du précédent d'exactement le montant, sans signe.

    Args:
        steps: Les opérations, dans un ordre ou dans l'autre.
    """
    if len(steps) < _LEAST_TO_PROVE or any(None in (one.amount, one.balance) for one in steps):
        return False
    return any(
        all(
            abs((after.balance or 0) - (before.balance or 0)) == abs(after.amount or 0) != 0
            for before, after in pairwise(way)
        )
        for way in (steps, steps[::-1])
    )


def count_links(steps: Sequence[Step]) -> int:
    """Nombre de soldes qui découlent du précédent : le bon relevé est celui qui en a le plus.

    Args:
        steps: Les opérations, dans un ordre ou dans l'autre.

    Returns:
        Ce nombre, sans compter ceux qui partent de zéro : un autre compte, tout neuf, le fait
        aussi.
    """
    steps = _whole_days(steps)
    return max(
        sum(follows and bool(before) for before, follows in _links(way))
        for way in (steps, steps[::-1])
    )


def find_signs(steps: Sequence[Step], seems_newest_first: bool) -> Sequence[int]:
    """Dit si l'argent entre ou sort, là où aucun signe n'est écrit.

    Un solde qui bouge d'exactement ce montant le prouve, dans toutes les langues.

    Args:
        steps: Les opérations, dans l'ordre du relevé.
        seems_newest_first: Ce que disent les dates, quand les soldes ne tranchent pas.

    Returns:
        1 si le solde monte, -1 s'il descend, 0 si rien ne le prouve. C'est toujours le cas de la
        plus ancienne : aucun solde ne la précède.
    """
    ways = (_signs(steps, way) for way in (seems_newest_first, not seems_newest_first))
    return max(ways, key=lambda signs: sum(map(abs, signs)))


def check_both_ends(
    amounts: Sequence[Decimal | None], opening: Decimal | None, closing: Decimal | None
) -> Verdict:
    """Contrôle avec les seuls soldes de départ et d'arrivée.

    Args:
        amounts: Les montants.
        opening: Solde de départ, `None` si le relevé ne le dit pas.
        closing: Solde d'arrivée, `None` si le relevé ne le dit pas.
    """
    if opening is None or closing is None:
        return Verdict(closing=closing)
    gap = abs(closing - opening - _total(amounts))
    if gap:
        return Verdict(BalanceCheck.WRONG, gap, closing)
    return Verdict(BalanceCheck.RIGHT, closing=closing)


def _signs(steps: Sequence[Step], is_newest_first: bool) -> Sequence[int]:
    signs = [0] * len(steps)
    ranks = range(len(steps))
    for before, after in pairwise(ranks[::-1] if is_newest_first else ranks):
        amount, old, new = steps[after].amount, steps[before].balance, steps[after].balance
        if amount and old is not None and new is not None and abs(new - old) == abs(amount):
            signs[after] = 1 if new > old else -1
    return signs


def _whole_days(steps: Sequence[Step]) -> Sequence[Step]:
    """Une seule opération par jour, si la banque répète le solde du soir sur toutes ses lignes."""
    days = [tuple(day) for _, day in groupby(steps, key=lambda step: step.day)]
    is_repeated = all(len({step.balance for step in day}) == 1 for day in days)
    if not is_repeated or all(sum(bool(step.amount) for step in day) < 2 for day in days):
        return steps
    return [Step(_total([step.amount for step in day]), day[0].balance, day[0].day) for day in days]


def _total(amounts: Sequence[Decimal | None]) -> Decimal:
    return sum((amount for amount in amounts if amount is not None), Decimal(0))


def _read(steps: Sequence[Step], is_newest_first: bool) -> _Reading | None:
    """Suit les soldes du plus ancien au plus récent.

    Returns:
        `None` si trop d'opérations ne sont couvertes par aucun : celles d'avant le premier solde ne
        se comparent à rien, celles d'après le dernier non plus.
    """
    steps = steps[::-1] if is_newest_first else steps
    known = [at for at, step in enumerate(steps) if step.balance is not None]
    if not known or 2 * (len(steps) - known[-1] + known[0]) > len(steps):
        return None
    steps = steps[: known[-1] + 1]
    amounts = [step.amount for step in steps]
    balances = [step.balance or Decimal(0) for step in steps]
    opening = balances[known[0]] - _total(amounts[: known[0] + 1])
    links = sum(follows for _, follows in _links(steps))
    gap = abs(balances[-1] - opening - _total(amounts))
    return _Reading(is_newest_first, balances[-1], gap, links)


def _links(steps: Sequence[Step]) -> Iterator[tuple[Decimal, bool]]:
    """Chaque solde écrit, et si le suivant en découle."""
    known = [(at, step.balance) for at, step in enumerate(steps) if step.balance is not None]
    for (before, old), (after, new) in pairwise(known):
        moved = _total([step.amount for step in steps[before + 1 : after + 1]])
        yield old, old + moved == new


def _closing_of_any_order(steps: Sequence[Step]) -> Decimal | None:
    """Solde d'arrivée d'un relevé juste, mais dont les lignes d'un même jour sont mélangées.

    Chaque solde d'arrivée d'une opération est le solde de départ d'une autre, sauf un.
    """
    before: Counter[Decimal] = Counter()
    after: Counter[Decimal] = Counter()
    known = [at for at, step in enumerate(steps) if step.balance is not None]
    for step in steps[known[0] : known[-1] + 1]:
        if step.amount is None or step.balance is None:
            return None
        before[step.balance - step.amount] += 1
        after[step.balance] += 1
    first, last = before - after, after - before
    return next(iter(last)) if first.total() == last.total() == 1 else None
