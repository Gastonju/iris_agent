"""Devine à quoi sert un achat quand les mots de son libellé ne le disent pas.

« BAGELSTEIN » ne dit pas que c'est un restaurant : il faut le savoir. Un guide des commerces, livré
avec Iris et lu sur le PC, répond à partir du seul nom, ou dit qu'il ne sait pas. Il se trompe
environ une fois sur dix : ce qu'il devine se montre toujours comme deviné.
"""

from __future__ import annotations

import zlib
from collections.abc import Iterator, Mapping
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


class ShopGuide(Protocol):
    """Ce qui sait à quoi sert un commerce."""

    def category_of(self, words: tuple[str, ...]) -> Category | None:
        """Donne la catégorie d'un commerce, `None` dans le doute.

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
    known: dict[tuple[str, ...], Category | None] = {}
    guessed: dict[str, Category] = {}
    for operation in ledger.operations:
        is_unsorted = categories.get(operation.key) is Category.TO_SORT
        if not is_unsorted or not (words := _shop_words(operation)):
            continue
        if words not in known:
            known[words] = guide.category_of(words)
        if category := known[words]:
            guessed[operation.key] = category
    return guessed


def left_to_accept(ledger: Ledger, guessed: Mapping[str, Category]) -> dict[str, Category]:
    """Retire ce que la personne a déjà accepté : la même catégorie, chez le même commerce.

    Args:
        ledger: Le livre de la personne.
        guessed: Les catégories devinées, par numéro d'opération (voir `guess_shops`).
    """
    accepted = {(merchant_of(line.label), line.choice) for line in ledger.operations if line.choice}
    return {
        line.key: guessed[line.key]
        for line in ledger.operations
        if line.key in guessed and (merchant_of(line.label), guessed[line.key]) not in accepted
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


def _shop_words(operation: Operation) -> tuple[str, ...]:
    """Les mots qui nomment le commerce, aucun si ce n'est pas un achat."""
    # Une décision passe avant tout, même « À classer ».
    if operation.choice is not None:
        return ()
    label = read_label(operation.label)
    is_bought = operation.amount < 0 or not label.means.isdisjoint(_GIVEN_BACK)
    if not is_bought or not label.means.isdisjoint(_NOT_IN_A_SHOP):
        return ()
    words = tuple(label.words[place] for place in label.places)
    # « LYDIA MARTIN PAUL » : payé par carte, mais à une personne.
    return () if words[:1] and words[0] in CHARGED_BY_CARD else words
