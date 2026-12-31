"""Dit quelles opérations d'un relevé sont déjà enregistrées.

Deux relevés d'un même compte se recouvrent presque toujours. Une opération comptée deux fois fausse
le budget, une opération oubliée aussi, et celle-là ne se voit pas : dans le doute, la personne
tranche.
"""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from functools import partial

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
        amounts: Ses montants possibles, et leurs opposés si le relevé ne dit pas le sens.
        label: Son libellé, prêt à être comparé.
        reference: Sa référence, vide si elle n'est pas unique.
    """

    at: int
    day: int
    amounts: tuple[Decimal, ...] = field(repr=False)
    label: str = field(repr=False)
    reference: str = field(repr=False)

    def places(self, days_apart: int) -> Iterator[tuple[int, Decimal]]:
        """Les jours et les montants où chercher, à tant de jours de là, avant ou après."""
        for amount in self.amounts:
            yield self.day - days_apart, amount
            yield self.day + days_apart, amount


def match_operations(
    saved: Sequence[Operation],
    found: Sequence[FoundOperation],
    refused: Sequence[Operation] = (),
) -> tuple[Match, ...]:
    """Compare les opérations d'un relevé à celles d'un compte.

    Chaque opération enregistrée n'en reconnaît qu'une : deux cafés identiques le même jour restent
    deux cafés, et le troisième est nouveau. Les rapprochements exacts passent avant les autres.

    Args:
        saved: Les opérations du compte.
        found: Celles du relevé.
        refused: Celles de ce compte que la personne a écartées.

    Returns:
        Une réponse par opération lue, dans l'ordre. Une opération illisible est nouvelle.
    """
    known = _KnownOperations(saved, refused)
    exactly, *nearly = (
        partial(known.like, days_apart=days_apart, has_same_label=has_same_label)
        for has_same_label in (True, False)
        for days_apart in range(_MOST_DAYS_APART + 1)
    )
    looks: tuple[Callable[[_Wanted], Match | None], ...] = (
        known.with_its_reference,
        exactly,
        known.with_only_its_reference,
        *nearly,
        known.near_a_doubtful_one,
        known.with_only_its_label,
    )
    matches = [Match(Known.NEW)] * len(found)
    left = _all_wanted(found)
    for look in looks:
        waiting, left = left, []
        for wanted in waiting:
            if (match := look(wanted)) is None:
                left.append(wanted)
            else:
                matches[wanted.at] = match
    return tuple(matches)


def _all_wanted(found: Sequence[FoundOperation]) -> list[_Wanted]:
    count = Counter(operation.reference for operation in found)
    wanted = []
    # Les lignes sûres d'abord : une douteuse prendrait la place de sa jumelle déjà enregistrée.
    for at, operation in sorted(enumerate(found), key=lambda pair: bool(pair[1].doubts)):
        day, amounts, reference = operation.day, operation.amounts, operation.reference
        if day is None or not amounts:
            continue
        if LineDoubt.NO_SIGN in operation.doubts:
            # La personne a peut-être corrigé le sens la fois d'avant.
            amounts = (*amounts, *(-amount for amount in amounts))
        reference = reference if count[reference] == 1 else ""
        label = comparable(operation.label)
        wanted.append(_Wanted(at, day.toordinal(), amounts, label, reference))
    return wanted


class _KnownOperations:
    """Les opérations d'un compte, et ce que chacune a déjà reconnu."""

    def __init__(self, saved: Sequence[Operation], refused: Sequence[Operation]) -> None:
        self._operations = (*saved, *refused)
        self._saved = range(len(saved))
        self._answers: dict[int, Known] = {}
        self._by_reference: defaultdict[str, list[int]] = defaultdict(list)
        # Par jour, montant et libellé. `None` : quel que soit le libellé.
        self._alike: defaultdict[tuple[int, Decimal, str | None], deque[int]] = defaultdict(deque)
        # Par jour, sens et libellé.
        self._same_label: defaultdict[tuple[int, bool, str], deque[int]] = defaultdict(deque)
        # Par jour et montant, celles qui n'ont peut-être pas reconnu la bonne ligne.
        self._doubtful: dict[tuple[int, Decimal], int] = {}
        for at, operation in enumerate(self._operations):
            day, amount = operation.day.toordinal(), operation.amount
            label = comparable(operation.label)
            self._by_reference[operation.reference].append(at)
            self._alike[day, amount, label].append(at)
            self._alike[day, amount, None].append(at)
            if at in self._saved:
                self._same_label[day, amount < 0, label].append(at)

    def with_its_reference(self, wanted: _Wanted) -> Match | None:
        """Même référence et même montant, à un jour proche : c'est elle."""
        at = self._referenced(wanted, _MOST_DAYS_APART)
        if at is None or self._operations[at].amount not in wanted.amounts:
            return None
        return self._use(at, Known.SAVED)

    def with_only_its_reference(self, wanted: _Wanted) -> Match | None:
        """Même référence, mais un autre montant, ou bien des jours plus tard."""
        at = self._referenced(wanted, _MOST_DAYS_BY_REFERENCE)
        if at is None:
            return None
        if self._operations[at].amount in wanted.amounts:
            return self._use(at, Known.MAYBE)
        return Match(Known.CHANGED, self._operations[at].key) if at in self._saved else None

    def like(self, wanted: _Wanted, days_apart: int, has_same_label: bool) -> Match | None:
        """La première du même montant, à tant de jours de là.

        Args:
            wanted: L'opération lue.
            days_apart: Écart, avant ou après.
            has_same_label: Faux si tous les libellés conviennent.
        """
        answer = Known.SAVED if has_same_label and not days_apart else Known.MAYBE
        label = wanted.label if has_same_label else None
        for day, amount in wanted.places(days_apart):
            alike = self._alike.get((day, amount, label))
            while alike:
                if (match := self._use(alike.popleft(), answer)) is not None:
                    return match
        return None

    def near_a_doubtful_one(self, wanted: _Wanted) -> Match | None:
        """À côté d'une ligne peut-être déjà enregistrée : c'est peut-être celle-ci qui l'est."""
        for days_apart in range(_MOST_DAYS_APART + 1):
            for place in wanted.places(days_apart):
                if (at := self._doubtful.get(place)) is not None:
                    return Match(Known.MAYBE, self._operations[at].key)
        return None

    def with_only_its_label(self, wanted: _Wanted) -> Match | None:
        """Même jour, même libellé et même sens qu'une autre dont le relevé ne parle plus."""
        for amount in wanted.amounts if wanted.label else ():
            same = self._same_label.get((wanted.day, amount < 0, wanted.label))
            while same and self._answers.get(same[0]) is Known.SAVED:
                same.popleft()
            if same:
                return Match(Known.CHANGED, self._operations[same[0]].key)
        return None

    def _referenced(self, wanted: _Wanted, most_days: int) -> int | None:
        """Rang de la seule qui a cette référence, `None` si elle est d'une autre époque.

        Des banques réutilisent leurs références : sans cela, une opération nouvelle passerait pour
        enregistrée, sans que rien le montre.
        """
        same = self._by_reference.get(wanted.reference, []) if wanted.reference else []
        if len(same) != 1:
            return None
        days_apart = abs(self._operations[same[0]].day.toordinal() - wanted.day)
        return same[0] if days_apart <= most_days else None

    def _use(self, at: int, answer: Known) -> Match | None:
        """Chacune n'en reconnaît qu'une : `None` si c'est déjà fait."""
        if at in self._answers:
            return None
        self._answers[at] = answer
        operation = self._operations[at]
        if answer is Known.MAYBE:
            self._doubtful[operation.day.toordinal(), operation.amount] = at
        elif at not in self._saved:
            answer = Known.REFUSED
        return Match(answer, operation.key)
