"""Dit quelles opérations d'un relevé sont déjà enregistrées.

Deux relevés d'un même compte se recouvrent presque toujours. Une opération comptée deux fois fausse
le budget, une opération oubliée aussi, et celle-là ne se voit pas : dans le doute, la personne
tranche.
"""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import partial
from itertools import product

from modules.finance_tracker.entities.bank_statement import (
    FoundOperation,
    Known,
    LineDoubt,
    Match,
)
from modules.finance_tracker.entities.operation import Operation
from modules.finance_tracker.use_cases.statement_cells import comparable

# Le jour de l'achat ou celui du débit : un week-end prolongé les sépare parfois.
_MOST_DAYS_APART = 5
# Au-delà, une même référence ne suffit plus pour répondre sans demander.
_MOST_SURE_DAYS_APART = 3
# Un prélèvement garde souvent la même référence d'un mois à l'autre.
_MOST_DAYS_BY_REFERENCE = 20
# Un jour et un montant. Vrai si c'est le jour principal de l'opération enregistrée, faux si
# c'est son autre date.
_Place = tuple[bool, int, Decimal]


@dataclass(frozen=True)
class _Wanted:
    """Une opération lue, dont on cherche la jumelle.

    Attributes:
        at: Son rang dans le relevé.
        days: Son jour, puis son autre date si elle en a une, comptés depuis l'an 1.
        amounts: Ses montants possibles, et leurs opposés si le relevé ne dit pas le sens.
        label: Son libellé, prêt à être comparé.
        reference: Sa référence, vide si elle n'est pas unique.
    """

    at: int
    days: tuple[int, ...]
    amounts: tuple[Decimal, ...] = field(repr=False)
    label: str = field(repr=False)
    reference: str = field(repr=False)

    def places(self, days_apart: int) -> Iterator[_Place]:
        """Où chercher, à tant de jours de là, avant ou après.

        Jamais l'autre date de l'une contre l'autre date de l'autre : pour une carte à débit
        différé, tous les achats du mois ont la même.
        """
        day, *others = self.days
        for amount in self.amounts:
            for is_main, around in ((True, day), (False, day), *((True, day) for day in others)):
                yield is_main, around - days_apart, amount
                yield is_main, around + days_apart, amount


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
    nearly = (
        partial(known.like, days_apart=days_apart, has_same_label=has_same_label)
        for has_same_label in (True, False)
        for days_apart in range(_MOST_DAYS_APART + 1)
    )
    looks: tuple[Callable[[_Wanted], Match | None], ...] = (
        known.with_its_reference,
        known.on_the_same_days,
        known.on_a_common_day,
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
    # Puis de la plus ancienne à la plus récente (voir `on_a_common_day`).
    for at, operation in sorted(
        enumerate(found), key=lambda pair: (bool(pair[1].doubts), pair[1].day or date.min)
    ):
        day, amounts, reference = operation.day, operation.amounts, operation.reference
        if day is None or not amounts:
            continue
        if LineDoubt.NO_SIGN in operation.doubts:
            # La personne a peut-être corrigé le sens la fois d'avant.
            amounts = (*amounts, *(-amount for amount in amounts))
        reference = reference if count[reference] == 1 else ""
        label = comparable(operation.label)
        wanted.append(_Wanted(at, _days(day, operation.other_day), amounts, label, reference))
    return wanted


def _days(day: date, other: date | None) -> tuple[int, ...]:
    return (day.toordinal(),) if other in (None, day) else (day.toordinal(), other.toordinal())


class _KnownOperations:
    """Les opérations d'un compte, et ce que chacune a déjà reconnu."""

    def __init__(self, saved: Sequence[Operation], refused: Sequence[Operation]) -> None:
        self._operations = (*saved, *refused)
        self._saved = range(len(saved))
        self._answers: dict[int, Known] = {}
        self._days = [_days(one.day, one.other_day) for one in self._operations]
        self._by_reference: defaultdict[str, list[int]] = defaultdict(list)
        # Par jours, montant et libellé.
        self._same: defaultdict[tuple[frozenset[int], Decimal, str], deque[int]] = defaultdict(
            deque
        )
        # Par place et libellé. `None` : quel que soit le libellé.
        self._alike: defaultdict[tuple[_Place, str | None], deque[int]] = defaultdict(deque)
        # Par jour, sens et libellé.
        self._same_label: defaultdict[tuple[bool, int, bool, str], deque[int]] = defaultdict(deque)
        # Par place, celles qui n'ont peut-être pas reconnu la bonne ligne.
        self._doubtful: dict[_Place, int] = {}
        # De la plus ancienne à la plus récente (voir `on_a_common_day`).
        for at in sorted(range(len(self._operations)), key=self._days.__getitem__):
            operation = self._operations[at]
            amount, label = operation.amount, comparable(operation.label)
            self._by_reference[operation.reference].append(at)
            self._same[frozenset(self._days[at]), amount, label].append(at)
            for is_main, day, _ in self._places(at):
                self._alike[(is_main, day, amount), label].append(at)
                self._alike[(is_main, day, amount), None].append(at)
                if at in self._saved:
                    self._same_label[is_main, day, amount < 0, label].append(at)

    def with_its_reference(self, wanted: _Wanted) -> Match | None:
        """Même référence et même montant, à un jour proche : c'est elle."""
        at = self._referenced(wanted, _MOST_SURE_DAYS_APART)
        if at is None or self._operations[at].amount not in wanted.amounts:
            return None
        return self._use(at, Known.SAVED)

    def on_the_same_days(self, wanted: _Wanted) -> Match | None:
        """Mêmes jours, même montant et même libellé : c'est elle."""
        days = frozenset(wanted.days)
        for amount in wanted.amounts:
            at = self._first_free(self._same.get((days, amount, wanted.label)))
            if at is not None:
                return self._use(at, Known.SAVED)
        return None

    def on_a_common_day(self, wanted: _Wanted) -> Match | None:
        """Même montant, même libellé, et le même jour : c'est elle.

        Une source donne parfois les deux dates, et l'autre une seule : l'une ou l'autre convient.
        Si chacune en a deux, ce doit être le même jour principal : le café de lundi, débité
        mardi, n'est pas celui de mardi, débité mercredi. Pour un même café chaque jour, la plus
        ancienne d'abord : aucune ne reste alors sans la sienne.
        """
        day, *others = wanted.days
        for amount in wanted.amounts:
            alike = [self._alike.get(((True, day, amount), wanted.label))]
            if others:
                alike.append(self._same.get((frozenset(others), amount, wanted.label)))
            else:
                alike.append(self._alike.get(((False, day, amount), wanted.label)))
            free = [at for each in alike if (at := self._first_free(each)) is not None]
            if free:
                return self._use(min(free, key=self._days.__getitem__), Known.SAVED)
        return None

    def with_only_its_reference(self, wanted: _Wanted) -> Match | None:
        """Même référence, mais un autre montant, ou bien des jours plus tard."""
        at = self._referenced(wanted, _MOST_DAYS_BY_REFERENCE)
        if at is None:
            return None
        if self._operations[at].amount in wanted.amounts:
            return self._use(at, Known.MAYBE)
        return Match(Known.CHANGED, self._operations[at].key) if at in self._saved else None

    def like(self, wanted: _Wanted, days_apart: int, has_same_label: bool) -> Match | None:
        """La première du même montant, à tant de jours de là : c'est peut-être elle.

        Args:
            wanted: L'opération lue.
            days_apart: Écart, avant ou après.
            has_same_label: Faux si tous les libellés conviennent.
        """
        label = wanted.label if has_same_label else None
        for place in wanted.places(days_apart):
            if (at := self._first_free(self._alike.get((place, label)))) is not None:
                return self._use(at, Known.MAYBE)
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
        for is_main, day, amount in wanted.places(0) if wanted.label else ():
            same = self._same_label.get((is_main, day, amount < 0, wanted.label))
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
        pairs = product(enumerate(self._days[same[0]]), enumerate(wanted.days))
        # Deux autres dates ne se comparent pas (voir `places`).
        days_apart = min(abs(day - other) for (i, day), (j, other) in pairs if not (i and j))
        return same[0] if days_apart <= most_days else None

    def _places(self, at: int) -> Iterator[_Place]:
        """Où une opération enregistrée se cherche."""
        for rank, day in enumerate(self._days[at]):
            yield rank == 0, day, self._operations[at].amount

    def _first_free(self, alike: deque[int] | None) -> int | None:
        """La première qui n'a encore reconnu aucune ligne."""
        while alike and alike[0] in self._answers:
            alike.popleft()
        return alike[0] if alike else None

    def _use(self, at: int, answer: Known) -> Match | None:
        """Chacune n'en reconnaît qu'une : `None` si c'est déjà fait."""
        if at in self._answers:
            return None
        self._answers[at] = answer
        if answer is Known.MAYBE:
            self._doubtful.update(dict.fromkeys(self._places(at), at))
        elif at not in self._saved:
            answer = Known.REFUSED
        return Match(answer, self._operations[at].key)
