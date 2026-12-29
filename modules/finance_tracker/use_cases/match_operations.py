"""Dit quelles opérations d'un relevé sont déjà enregistrées.

Deux relevés d'un même compte se recouvrent presque toujours. Une opération comptée deux fois fausse
le budget, une opération oubliée aussi, et celle-là ne se voit pas : dans le doute, la personne
tranche.
"""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from modules.finance_tracker.entities.bank_statement import (
    FoundOperation,
    Known,
    LineDoubt,
    Match,
)
from modules.finance_tracker.entities.operation import Operation
from modules.finance_tracker.use_cases.statement_cells import comparable

# Le jour de l'achat ou celui du débit : un week-end les sépare parfois.
_MOST_DAYS_APART = 3
# Un prélèvement garde souvent la même référence d'un mois à l'autre.
_MOST_DAYS_BY_REFERENCE = 20


@dataclass(frozen=True)
class _Wanted:
    """Une opération lue, dont on cherche la jumelle.

    Attributes:
        at: Son rang dans le relevé.
        day: Son jour, compté depuis l'an 1.
        amounts: Son montant, et son opposé si le relevé ne dit pas le sens.
        label: Son libellé, prêt à être comparé.
        reference: Sa référence, vide si elle n'est pas unique.
    """

    at: int
    day: int
    amounts: tuple[Decimal, ...] = field(repr=False)
    label: str = field(repr=False)
    reference: str = field(repr=False)


def match_operations(
    saved: Sequence[Operation], found: Sequence[FoundOperation]
) -> tuple[Match, ...]:
    """Compare les opérations d'un relevé à celles d'un compte.

    Chaque opération enregistrée n'en reconnaît qu'une : deux cafés identiques le même jour restent
    deux cafés, et le troisième est nouveau. Les rapprochements exacts passent avant les autres.

    Args:
        saved: Les opérations du compte.
        found: Celles du relevé.

    Returns:
        Une réponse par opération lue, dans l'ordre. Une opération illisible est nouvelle.
    """
    free = _FreeOperations(saved)
    matches = [Match(Known.NEW)] * len(found)
    left = []
    for wanted in _all_wanted(found):
        if (same := free.with_its_reference(wanted)) is not None:
            matches[wanted.at] = Match(Known.SAVED, same.key)
        else:
            left.append(wanted)
    for has_same_label in (True, False):
        for days_apart in range(_MOST_DAYS_APART + 1):
            is_exact = has_same_label and days_apart == 0
            waiting, left = left, []
            for wanted in waiting:
                if (same := free.like(wanted, days_apart, has_same_label)) is not None:
                    matches[wanted.at] = Match(Known.SAVED if is_exact else Known.MAYBE, same.key)
                else:
                    left.append(wanted)
    return tuple(matches)


def _all_wanted(found: Sequence[FoundOperation]) -> list[_Wanted]:
    count = Counter(operation.reference for operation in found)
    wanted = []
    for at, operation in enumerate(found):
        day, amount, reference = operation.day, operation.amount, operation.reference
        if day is None or amount is None:
            continue
        # La personne a peut-être corrigé le sens la fois d'avant.
        amounts = (amount, -amount) if LineDoubt.NO_SIGN in operation.doubts else (amount,)
        reference = reference if count[reference] == 1 else ""
        label = comparable(operation.label)
        wanted.append(_Wanted(at, day.toordinal(), amounts, label, reference))
    return wanted


class _FreeOperations:
    """Les opérations enregistrées qui n'en ont encore reconnu aucune."""

    def __init__(self, operations: Sequence[Operation]) -> None:
        self._operations = operations
        self._is_used = [False] * len(operations)
        self._by_reference: defaultdict[str, list[int]] = defaultdict(list)
        # Par jour, montant et libellé. `None` : quel que soit le libellé.
        self._alike: defaultdict[tuple[int, Decimal, str | None], deque[int]] = defaultdict(deque)
        for at, operation in enumerate(operations):
            day, amount = operation.day.toordinal(), operation.amount
            self._by_reference[operation.reference].append(at)
            self._alike[day, amount, comparable(operation.label)].append(at)
            self._alike[day, amount, None].append(at)

    def with_its_reference(self, wanted: _Wanted) -> Operation | None:
        """Celle qui a la même référence.

        Des banques réutilisent leurs références : le montant et l'époque doivent s'accorder aussi,
        sinon une opération nouvelle passerait pour enregistrée, sans que rien le montre.
        """
        same = self._by_reference.get(wanted.reference, []) if wanted.reference else []
        if len(same) != 1:
            return None
        operation = self._operations[same[0]]
        is_near = abs(operation.day.toordinal() - wanted.day) <= _MOST_DAYS_BY_REFERENCE
        return self._use(same[0]) if is_near and operation.amount in wanted.amounts else None

    def like(self, wanted: _Wanted, days_apart: int, has_same_label: bool) -> Operation | None:
        """La première du même montant, à tant de jours de là.

        Args:
            wanted: L'opération lue.
            days_apart: Écart, avant ou après.
            has_same_label: Faux si tous les libellés conviennent.
        """
        label = wanted.label if has_same_label else None
        for amount in wanted.amounts:
            for day in (wanted.day - days_apart, wanted.day + days_apart):
                alike = self._alike.get((day, amount, label))
                while alike:
                    if (operation := self._use(alike.popleft())) is not None:
                        return operation
        return None

    def _use(self, at: int) -> Operation | None:
        if self._is_used[at]:
            return None
        self._is_used[at] = True
        return self._operations[at]
