"""Retrouve les virements que la personne se fait d'un de ses comptes à l'autre.

Un virement entre deux comptes d'Iris y est écrit deux fois : une sortie, une entrée. Compté comme
une dépense et un revenu, il fausserait les deux.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from itertools import product

from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.operation import Operation
from modules.finance_tracker.use_cases.name_merchant import Label, Means

# L'argent arrive le jour même, ou après un week-end ; certaines banques datent l'entrée d'avant.
_GAPS = (0, 1, -1, 2, -2, 3, -3, 4, -4)
# Au-delà, les entrées du même montant le même jour ne se distinguent plus : inutile de les voir.
_MOST_ALIKE = 20
_NOT_TRANSFERS = frozenset({Means.CARD, Means.DEBIT, Means.PURCHASE, Means.CHEQUE, Means.REFUND})
# Recharger ces comptes par carte n'est pas un achat.
_CHARGED_BY_CARD = frozenset({"revolut", "lydia", "sumeria", "wise"})
_SHORTEST_NAME = 3
# Un libellé qui ne dit que cela, comme « COMPTE JOINT », parle de virement.
_ACCOUNT_WORDS = frozenset(
    """
    compte courant joint commun perso personnel principal livret epargne konto girokonto
    gemeinschaftskonto cuenta corriente conto corrente rekening betaalrekening arvelduskonto
    account current checking main personal savings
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
    departures: list[Movement] = []
    arrivals: defaultdict[tuple[str, Decimal, int], list[Movement]] = defaultdict(list)
    for movement in movements:
        operation = movement.operation
        if operation.amount < 0:
            departures.append(movement)
        elif operation.amount > 0:
            place = (movement.currency, operation.amount, operation.day.toordinal())
            arrivals[place].append(movement)
    amounts = {(currency, amount) for currency, amount, _ in arrivals}
    departures = [out for out in departures if (out.currency, -out.operation.amount) in amounts]

    found: set[str] = set()
    for is_same_name, gap in product((True, False), _GAPS):
        for out in departures:
            if out.operation.key in found:
                continue
            place = (out.currency, -out.operation.amount, out.operation.day.toordinal() + gap)
            waiting = arrivals.get(place, [])
            for back in waiting[:_MOST_ALIKE]:
                if _are_one(out, back, is_same_name):
                    waiting.remove(back)
                    found.update((out.operation.key, back.operation.key))
                    break
    return frozenset(found)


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
