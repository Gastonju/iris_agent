"""Devine à quoi sert un achat quand les mots de son libellé ne le disent pas.

« BAGELSTEIN » ne dit pas que c'est un restaurant : il faut le savoir. Un guide des commerces, livré
avec Iris et lu sur le PC, répond à partir du seul nom, ou dit qu'il ne sait pas. Il se trompe
environ une fois sur dix : ce qu'il devine se montre toujours comme deviné.

Le reste n'est que proposé, et ne compte pas avant un oui : une idée du guide, fausse une fois sur
trois, ou un virement, dont le libellé dit à qui il va mais pas pourquoi.
"""

from __future__ import annotations

import re
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping
from functools import lru_cache
from typing import Protocol

from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.entities.operation import Operation
from modules.finance_tracker.use_cases.find_transfers import CHARGED_BY_CARD
from modules.finance_tracker.use_cases.name_merchant import Means, merchant_of, read_label

# Les banques coupent les noms, rarement avant : au-delà, deux longueurs feraient deux commerces.
_KEPT_LETTERS = 18
# Un virement ou un chèque va souvent à une personne, un prélèvement à un organisme. Le guide ne
# connaît que des commerces.
_NOT_IN_A_SHOP = frozenset({Means.TRANSFER, Means.CHEQUE, Means.DEBIT})
# Reçu ainsi, l'argent vient d'un achat rendu.
_GIVEN_BACK = frozenset({Means.CARD, Means.REFUND})
# « ZTL*CHEZ LULU » : celui qui encaisse, puis le commerce. Derrière PayPal, c'est parfois un ami.
_GO_BETWEEN = re.compile(r"(?<!payp)[^\W_]{2}\s?\*\s?(?=[^\W\d_]{2})", re.IGNORECASE)


class ShopGuide(Protocol):
    """Ce qui sait à quoi sert un commerce."""

    def category_of(self, words: tuple[str, ...]) -> Category | None:
        """Donne la catégorie d'un commerce, `None` dans le doute.

        Args:
            words: Les mots de son nom, en minuscules et sans accent.
        """
        ...

    def idea_of(self, words: tuple[str, ...]) -> Category | None:
        """Donne sa meilleure idée d'un commerce dont il doute, `None` si elle ne vaut rien.

        Args:
            words: Les mots de son nom, en minuscules et sans accent.
        """
        ...


def guess_shops(
    ledger: Ledger, categories: Mapping[str, Category], guide: ShopGuide
) -> dict[str, Category]:
    """Devine la catégorie des achats qu'Iris n'a pas su classer.

    Args:
        ledger: Le livre de la personne.
        categories: La catégorie de chaque opération, par numéro (voir `classify`).
        guide: Le guide des commerces.

    Returns:
        Les catégories devinées, par numéro d'opération, et rien pour les autres.
    """
    ask = lru_cache(maxsize=None)(guide.category_of)
    return {
        operation.key: category
        for operation in _open_operations(ledger, categories)
        if (category := _first_answer(ask, _shop_names(operation)))
    }


def propose(
    ledger: Ledger, categories: Mapping[str, Category], guide: ShopGuide | None
) -> dict[str, Category]:
    """Propose une catégorie pour ce qui reste à classer, sans rien en compter.

    Args:
        ledger: Le livre de la personne.
        categories: La catégorie de chaque opération, par numéro, celles devinées comprises.
        guide: Le guide des commerces, `None` s'il n'est pas lu.

    Returns:
        Les catégories proposées, par numéro d'opération, et rien pour les autres.
    """
    ask = lru_cache(maxsize=None)(guide.idea_of) if guide else None
    shops = {
        merchant_of(operation.label)
        for operation in ledger.operations
        if operation.amount < 0 and not _is_transfer(operation)
    }
    ideas: dict[str, Category] = {}
    for operation in _open_operations(ledger, categories):
        if not _is_transfer(operation):
            idea = _first_answer(ask, reversed(_shop_names(operation))) if ask else None
        elif operation.amount < 0:
            idea = Category.TRANSFERS
        else:
            # Reçu d'un magasin où l'on achète : un remboursement, pas un revenu.
            merchant = merchant_of(operation.label)
            idea = None if merchant and merchant in shops else Category.INCOME
        if idea:
            ideas[operation.key] = idea
    return ideas


def left_to_accept(ledger: Ledger, guessed: Mapping[str, Category]) -> dict[str, Category]:
    """Retire ce que la personne a déjà accepté : la même catégorie, chez le même commerce.

    Un virement se redemande toujours : le même nom peut être un ami, un loyer ou un employeur.

    Args:
        ledger: Le livre de la personne.
        guessed: Les catégories devinées ou proposées, par numéro d'opération.
    """
    accepted = {
        (merchant_of(line.label), line.choice)
        for line in ledger.operations
        if line.choice and not _is_transfer(line)
    }
    return {
        line.key: guessed[line.key]
        for line in ledger.operations
        if line.key in guessed
        and (_is_transfer(line) or (merchant_of(line.label), guessed[line.key]) not in accepted)
    }


def name_key(words: tuple[str, ...]) -> int:
    """Numéro sous lequel le guide range un nom, quels que soient ses espaces et sa coupure.

    Args:
        words: Les mots du nom, en minuscules et sans accent.
    """
    return zlib.crc32("".join(words)[:_KEPT_LETTERS].encode())


def name_pieces(words: tuple[str, ...]) -> Iterator[int]:
    """Numéros des morceaux d'un nom : ce que le modèle a appris à reconnaître.

    Args:
        words: Les mots du nom, en minuscules et sans accent.
    """
    pieces = {f"p:{words[0]}"} if words else set()
    for place, word in enumerate(words):
        pieces.add(f"m:{word}")
        if place:
            pieces.add(f"d:{words[place - 1]} {word}")
        framed = f"<{word}>"
        for size in (3, 4, 5):
            pieces.update(framed[at : at + size] for at in range(len(framed) - size + 1))
    return (zlib.crc32(piece.encode()) for piece in pieces)


def _open_operations(ledger: Ledger, categories: Mapping[str, Category]) -> Iterator[Operation]:
    """Celles à classer. Une décision passe avant tout, même « À classer »."""
    for operation in ledger.operations:
        if operation.choice is None and categories.get(operation.key) is Category.TO_SORT:
            yield operation


def _first_answer(
    ask: Callable[[tuple[str, ...]], Category | None], names: Iterable[tuple[str, ...]]
) -> Category | None:
    return next((category for name in names if (category := ask(name))), None)


def _is_transfer(operation: Operation) -> bool:
    """Vrai si le libellé ne parle que de virement : ni remboursement, ni carte, ni chèque."""
    return read_label(operation.label).means == {Means.TRANSFER}


def _shop_names(operation: Operation) -> tuple[tuple[str, ...], ...]:
    """Le nom du commerce, puis sans celui qui encaisse pour lui. Vide si ce n'est pas un achat."""
    label = read_label(operation.label)
    is_bought = operation.amount < 0 or not label.means.isdisjoint(_GIVEN_BACK)
    if not is_bought or not label.means.isdisjoint(_NOT_IN_A_SHOP):
        return ()
    names = [tuple(label.merchant.split())]
    # « LYDIA MARTIN PAUL » : payé par carte, mais à une personne.
    if not names[0] or names[0][0] in CHARGED_BY_CARD:
        return ()
    if found := _GO_BETWEEN.search(operation.label):
        names.append(tuple(merchant_of(operation.label[found.end() :]).split()))
    return tuple(name for name in dict.fromkeys(names) if name)
