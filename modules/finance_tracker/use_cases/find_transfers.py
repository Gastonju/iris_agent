"""Retrouve les virements que la personne se fait d'un de ses comptes à l'autre.

Un virement entre deux comptes d'Iris y est écrit deux fois : une sortie, une entrée. Compté comme
une dépense et un revenu, il fausserait les deux.
"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import product

from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.operation import Operation
from modules.finance_tracker.use_cases.name_merchant import Label, Means

# L'argent arrive le jour même, ou après un week-end ; certaines banques datent l'entrée d'avant.
# 4 passe avant -3 : ce qui part chaque lundi et arrive le vendredi n'est pas le départ suivant.
_GAPS = (0, 1, -1, 2, -2, 3, 4, -3, -4)
# Au-delà, les entrées du même montant le même jour ne se distinguent plus : inutile de les voir.
_MOST_ALIKE = 20
# D'une devise à l'autre, les montants ne prouvent rien : la date compte davantage.
_MOST_DAYS_BETWEEN_CURRENCIES = 3
_NOT_TRANSFERS = frozenset({Means.CARD, Means.DEBIT, Means.PURCHASE, Means.CHEQUE, Means.REFUND})
# Recharger ces comptes par carte n'est pas un achat.
_CHARGED_BY_CARD = frozenset({"revolut", "lydia", "sumeria", "wise"})
_SHORTEST_NAME = 3
# Un libellé qui ne dit que cela, comme « COMPTE JOINT » ou « CHANGE EUR/USD », parle de virement.
_ACCOUNT_WORDS = frozenset(
    """
    compte courant joint commun perso personnel principal livret epargne konto girokonto
    gemeinschaftskonto cuenta corriente conto corrente rekening betaalrekening arvelduskonto
    account current checking main personal savings
    depuis euro euros dollar dollars sterling usd gbp chf devise devises currency
    change exchange exchanged conversion converted
    """.split()
)


@dataclass(frozen=True, slots=True)
class Movement:
    """Une opération qui peut être la moitié d'un virement entre deux comptes.

    Attributes:
        operation: L'opération.
        currency: Devise de son compte.
        names: Les noms écrits dans son libellé.
        is_transfer: Vrai si son libellé parle de virement.
        is_recognised: Vrai si ses mots disent déjà à quoi elle sert, comme « loyer ».
    """

    operation: Operation
    currency: str
    names: frozenset[str]
    is_transfer: bool
    is_recognised: bool


def read_movement(
    operation: Operation, currency: str, label: Label, category: Category | None
) -> Movement | None:
    """Prépare une opération pour `find_transfers`.

    Args:
        operation: L'opération.
        currency: Devise de son compte.
        label: Son libellé, lu.
        category: Ce que l'on sait déjà d'elle, `None` si l'on ne sait rien.

    Returns:
        `None` si elle ne peut pas être un virement : un achat, un chèque, un remboursement.
    """
    names = {label.words[place] for place in label.places}
    is_internal = category is Category.INTERNAL
    is_charge = Means.REFUND not in label.means and not _CHARGED_BY_CARD.isdisjoint(names)
    if not (is_internal or is_charge or _NOT_TRANSFERS.isdisjoint(label.means)):
        return None
    names_an_account = bool(names) and names <= _ACCOUNT_WORDS
    return Movement(
        operation,
        currency,
        names=frozenset(name for name in names if len(name) >= _SHORTEST_NAME),
        is_transfer=is_internal or is_charge or names_an_account or Means.TRANSFER in label.means,
        is_recognised=category is not None and not is_internal,
    )


def find_transfers(movements: Iterable[Movement]) -> frozenset[str]:
    """Trouve les sorties et les entrées qui sont un même virement entre deux comptes.

    Un nom commun aux deux libellés compte plus que la date ; ensuite, la plus proche l'emporte.

    Args:
        movements: Les opérations qui peuvent en être.

    Returns:
        Les numéros des opérations trouvées. Chacune ne sert qu'une fois.
    """
    outs: defaultdict[tuple[str, Decimal], list[Movement]] = defaultdict(list)
    backs: defaultdict[tuple[str, Decimal], list[Movement]] = defaultdict(list)
    for movement in movements:
        amount = movement.operation.amount
        if amount:
            (outs if amount < 0 else backs)[movement.currency, abs(amount)].append(movement)
    found = {
        key for amount in outs.keys() & backs.keys() for key in _pair(outs[amount], backs[amount])
    }
    alone = [
        movement
        for those in (*outs.values(), *backs.values())
        for movement in those
        if movement.operation.key not in found
    ]
    return frozenset(found.union(_find_exchanges(alone)))


def _pair(outs: Sequence[Movement], backs: Sequence[Movement]) -> dict[str, Movement]:
    """Chaque opération d'un même montant qui a sa moitié, et cette moitié."""
    by_day: defaultdict[int, list[Movement]] = defaultdict(list)
    for back in backs:
        by_day[back.operation.day.toordinal()].append(back)
    free = {day: those.copy() for day, those in by_day.items()}
    pairs: dict[str, Movement] = {}
    for is_same_name, gap in product((True, False), _GAPS):
        for out in outs:
            if out.operation.key in pairs:
                continue
            waiting = free.get(out.operation.day.toordinal() + gap, [])
            for back in waiting[:_MOST_ALIKE]:
                if _are_one(out, back, is_same_name):
                    waiting.remove(back)
                    pairs[out.operation.key], pairs[back.operation.key] = back, out
                    break
    if len(pairs) < 2 * min(len(outs), len(backs)):
        seen: set[str] = set()
        for out in outs:
            if out.operation.key not in pairs:
                _shift(out, by_day, pairs, seen)
    return pairs


def _shift(
    alone: Movement,
    by_day: Mapping[int, Sequence[Movement]],
    pairs: dict[str, Movement],
    seen: set[str],
) -> None:
    """Trouve une entrée à cette sortie, quitte à décaler des paires déjà faites.

    Quand le même virement revient souvent, l'entrée la plus proche est parfois celle du départ
    suivant : la première sortie et la dernière entrée resteraient seules.

    Args:
        alone: La sortie.
        by_day: Toutes les entrées du même montant.
        pairs: Les paires déjà faites, à compléter.
        seen: Les entrées qui n'ont mené à rien, à compléter.
    """
    came_from: dict[str, Movement] = {}
    waiting = deque([alone])
    while waiting:
        out = waiting.popleft()
        day = out.operation.day.toordinal()
        for back in (back for gap in _GAPS for back in by_day.get(day + gap, ())[:_MOST_ALIKE]):
            key = back.operation.key
            if key in seen or not (_are_one(out, back, True) or _are_one(out, back, False)):
                continue
            seen.add(key)
            came_from[key] = out
            if key in pairs:
                waiting.append(pairs[key])
                continue
            # Libre : chaque sortie du chemin prend l'entrée où il est passé, et laisse la sienne.
            step: Movement | None = back
            while step is not None:
                out = came_from[step.operation.key]
                left = pairs.get(out.operation.key)
                pairs[out.operation.key], pairs[step.operation.key] = step, out
                step = left
            seen.clear()
            return


def _find_exchanges(alone: Sequence[Movement]) -> Iterator[str]:
    """Numéros des virements d'une devise à l'autre, seulement quand rien d'autre ne correspond."""
    by_day: defaultdict[int, list[Movement]] = defaultdict(list)
    for movement in alone:
        if movement.is_transfer and not movement.is_recognised:
            by_day[movement.operation.day.toordinal()].append(movement)

    def answers(one: Movement) -> list[Movement]:
        day = one.operation.day.toordinal()
        days = range(day - _MOST_DAYS_BETWEEN_CURRENCIES, day + _MOST_DAYS_BETWEEN_CURRENCIES + 1)
        return [
            other
            for around in days
            for other in by_day.get(around, ())[:_MOST_ALIKE]
            if _may_be_exchanged(one, other)
        ]

    for one in [one for those in by_day.values() for one in those]:
        found = answers(one)
        if len(found) == 1 and len(answers(found[0])) == 1:
            yield one.operation.key


def _may_be_exchanged(one: Movement, other: Movement) -> bool:
    """Vrai si ces deux virements de devises différentes peuvent être un seul.

    Un ami payé en euros et un client qui paie en dollars le même jour se ressemblent autant : il
    faut le même nom et prénom des deux côtés, ou deux libellés qui ne parlent que de comptes ou de
    change.
    """
    if one.currency == other.currency or one.operation.amount * other.operation.amount > 0:
        return False
    names, others = one.names - _ACCOUNT_WORDS, other.names - _ACCOUNT_WORDS
    if names or others:
        return len(names & others) > 1
    return bool(one.names and other.names)


def _are_one(out: Movement, back: Movement, is_same_name: bool) -> bool:
    """Vrai si cette sortie et cette entrée, de même montant, peuvent être un seul virement."""
    if out.operation.account == back.operation.account:
        return False
    if out.is_recognised or back.is_recognised:
        # « VIR LOYER » des deux côtés : la personne approvisionne son compte commun. Mais un
        # salaire reçu n'est pas le virement du même montant qu'elle envoie ailleurs.
        return is_same_name and out.is_transfer and back.is_transfer and out.names == back.names
    if is_same_name:
        return (out.is_transfer or back.is_transfer) and not out.names.isdisjoint(back.names)
    # Une sortie qui ne parle pas de virement est un achat : 20 € au restaurant et 20 € reçus d'un
    # ami ne vont pas ensemble.
    return out.is_transfer
