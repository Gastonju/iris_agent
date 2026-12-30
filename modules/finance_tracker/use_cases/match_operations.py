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
# L'achat, puis le débit : lequel est la seule date que donne une source ?
_PURCHASE, _DEBIT = 0, -1
# Un jour et un montant. Faux si c'est le jour du débit d'une opération qui a deux dates.
_Place = tuple[bool, int, Decimal]
# Les jours, le montant et le libellé : tout ce qu'une banque dit toujours d'une opération.
_Kind = tuple[tuple[int, ...], Decimal, str]


@dataclass(frozen=True)
class _Wanted:
    """Une opération lue, dont on cherche la jumelle.

    Attributes:
        at: Son rang dans le relevé.
        days: Son jour, ou celui de l'achat puis celui du débit, comptés depuis l'an 1.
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

        Jamais le débit de l'une contre celui de l'autre : pour une carte à débit différé, tous
        les achats du mois ont le même.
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
    matches = [Match(Known.NEW)] * len(found)
    left = _all_wanted(found)

    def look(*ways: Callable[[_Wanted], Match | None]) -> None:
        nonlocal left
        for way in ways:
            waiting, left = left, []
            for wanted in waiting:
                if (match := way(wanted)) is None:
                    left.append(wanted)
                else:
                    matches[wanted.at] = match

    look(known.with_its_reference, known.on_the_same_days)
    known.compare_single_days(left)
    look(known.on_a_common_day, known.with_only_its_reference, *nearly)
    look(known.near_a_doubtful_one, known.with_only_its_label)
    return tuple(matches)


def _all_wanted(found: Sequence[FoundOperation]) -> list[_Wanted]:
    count = Counter(operation.reference for operation in found)
    wanted = []
    # Les lignes sûres d'abord : une douteuse prendrait la place de sa jumelle déjà enregistrée.
    # Puis de la plus ancienne à la plus récente : l'ordre du relevé ne change pas la réponse.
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
    """L'achat puis le débit, quel que soit celui que la source écrit d'abord."""
    return tuple(sorted({day.toordinal(), (other or day).toordinal()}))


class _KnownOperations:
    """Les opérations d'un compte, et ce que chacune a déjà reconnu."""

    def __init__(self, saved: Sequence[Operation], refused: Sequence[Operation]) -> None:
        self._operations = (*saved, *refused)
        self._saved = range(len(saved))
        self._answers: dict[int, Known] = {}
        self._kinds: list[_Kind] = [
            (_days(one.day, one.other_day), one.amount, comparable(one.label))
            for one in self._operations
        ]
        self._by_reference: defaultdict[str, list[int]] = defaultdict(list)
        self._same: defaultdict[_Kind, deque[int]] = defaultdict(deque)
        # Par place et libellé. `None` : quel que soit le libellé.
        self._alike: defaultdict[tuple[_Place, str | None], deque[int]] = defaultdict(deque)
        # Par jour, sens et libellé.
        self._same_label: defaultdict[tuple[bool, int, bool, str], deque[int]] = defaultdict(deque)
        # Par place, celles qui n'ont peut-être pas reconnu la bonne ligne.
        self._doubtful: dict[_Place, int] = {}
        # Par ligne du relevé, sa jumelle (voir `compare_single_days`) : sûre, puis possible.
        self._twins: dict[int, int] = {}
        self._maybe_twins: dict[int, int] = {}
        for at, kind in enumerate(self._kinds):
            _, amount, label = kind
            self._by_reference[self._operations[at].reference].append(at)
            self._same[kind].append(at)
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
        for amount in wanted.amounts:
            at = self._first_free(self._same.get((wanted.days, amount, wanted.label)))
            if at is not None:
                return self._use(at, Known.SAVED)
        return None

    def compare_single_days(self, waiting: Sequence[_Wanted]) -> None:
        """Une source donne l'achat et le débit, l'autre une seule date : laquelle des deux ?

        Pour un achat isolé, peu importe : une date en commun suffit. Mais pour le même repas chaque
        jour, celui de lundi, débité mardi, a aussi la date de celui de mardi : s'y tromper en perd
        un, ou en compte un de trop. La réponse vaut pour tout le relevé : les achats isolés la
        donnent. Sans eux, la personne tranche.

        Args:
            waiting: Les opérations lues qui n'ont pas encore leur jumelle.
        """
        by_debit = self._find_twins(waiting, _DEBIT)
        by_purchase = self._find_twins(waiting, _PURCHASE)
        repeated = self._find_repeated(waiting)
        proofs = len(by_debit.keys() - by_purchase.keys() - repeated)
        proofs -= len(by_purchase.keys() - by_debit.keys() - repeated)
        likely, other = by_debit, by_purchase
        if (proofs or len(by_debit) - len(by_purchase)) < 0:
            likely, other = by_purchase, by_debit
        self._twins = {line: at for line, at in other.items() if line not in repeated} | likely
        if proofs:
            return
        unsure = (by_debit.keys() ^ by_purchase.keys()) & repeated
        self._maybe_twins = {line: at for line, at in (other | likely).items() if line in unsure}
        # Celles-ci ont leur ligne d'une façon ou de l'autre : elles n'en cherchent pas une de plus.
        explained = {other[line] for line in likely.keys() & other.keys()} - {*likely.values()}
        self._answers.update(dict.fromkeys(explained, Known.SAVED))

    def on_a_common_day(self, wanted: _Wanted) -> Match | None:
        """Même montant, même libellé et une date en commun, si l'une des deux n'en a qu'une."""
        if (at := self._maybe_twins.get(wanted.at)) is not None:
            self._answers.setdefault(at, Known.MAYBE)
            return Match(Known.MAYBE, self._operations[at].key)
        at = self._twins.get(wanted.at)
        return None if at is None else self._use(at, Known.SAVED)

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
        pairs = product(enumerate(self._kinds[same[0]][0]), enumerate(wanted.days))
        # Deux débits ne se comparent pas (voir `places`).
        days_apart = min(abs(day - other) for (i, day), (j, other) in pairs if not (i and j))
        return same[0] if days_apart <= most_days else None

    def _find_twins(self, waiting: Sequence[_Wanted], rank: int) -> dict[int, int]:
        """La jumelle de chaque ligne, si la date seule est l'achat, ou bien si c'est le débit."""
        free: defaultdict[tuple[bool, int, Decimal, str], deque[int]] = defaultdict(deque)
        for at, (days, amount, label) in enumerate(self._kinds):
            if at not in self._answers:
                free[len(days) == 1, days[rank], amount, label].append(at)
        twins = {}
        for wanted in waiting:
            for amount in wanted.amounts:
                # Une seule date d'un côté, deux de l'autre.
                same = free.get((len(wanted.days) > 1, wanted.days[rank], amount, wanted.label))
                if same:
                    twins[wanted.at] = same.popleft()
                    break
        return twins

    def _find_repeated(self, waiting: Sequence[_Wanted]) -> set[int]:
        """Les lignes dont le même achat revient à quelques jours de là."""
        purchases: defaultdict[tuple[Decimal, str], list[int]] = defaultdict(list)
        for at, (days, amount, label) in enumerate(self._kinds):
            if at not in self._answers:
                purchases[amount, label].append(days[0])
        lines = [(wanted, amount) for wanted in waiting for amount in wanted.amounts]
        for wanted, amount in lines:
            purchases[amount, wanted.label].append(wanted.days[0])
        repeated = set()
        for wanted, amount in lines:
            near = (
                abs(day - wanted.days[0]) <= _MOST_DAYS_APART
                for day in purchases[amount, wanted.label]
            )
            # La ligne et sa jumelle en font deux.
            if sum(near) > 2:
                repeated.add(wanted.at)
        return repeated

    def _places(self, at: int) -> Iterator[_Place]:
        """Où une opération enregistrée se cherche."""
        days, amount, _ = self._kinds[at]
        for rank, day in enumerate(days):
            yield rank == 0, day, amount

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
