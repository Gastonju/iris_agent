"""Classe les opérations sur le PC, sans intelligence artificielle."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from decimal import Decimal

from modules.finance_tracker.entities.category import Category
from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.entities.operation import Operation
from modules.finance_tracker.use_cases.category_rules import recognise
from modules.finance_tracker.use_cases.find_transfers import find_transfers, read_movement
from modules.finance_tracker.use_cases.name_merchant import (
    merchant_of,
    read_label,
    readable_name,
)
from shared.bookkeeping import UnsortedMerchant


def classify(ledger: Ledger) -> dict[str, Category]:
    """Trouve la catégorie de chaque opération.

    Ce que la personne a décidé passe d'abord : pour cette ligne, puis pour ce marchand. Viennent
    ensuite les virements entre ses comptes, puis les mots du libellé.

    Args:
        ledger: Le livre de la personne.

    Returns:
        La catégorie de chaque opération, par numéro. `TO_SORT` quand Iris ne sait pas.
    """
    currencies = {account.key: account.currency for account in ledger.accounts}
    learned = {
        (known.merchant, known.category is Category.INCOME): known.category
        for known in ledger.corrections
        if known.merchant
    }
    categories: dict[str, Category] = {}
    movements = []
    for operation in ledger.operations:
        label = read_label(operation.label)
        decided = _decided(operation, label.merchant, learned)
        category = decided or recognise(label, operation.amount)
        categories[operation.key] = category or Category.TO_SORT
        is_open = decided is None or decided is Category.INTERNAL
        if is_open and operation.account in currencies:
            movement = read_movement(operation, currencies[operation.account], label, category)
            if movement:
                movements.append(movement)
    return categories | dict.fromkeys(find_transfers(movements), Category.INTERNAL)


def list_unsorted(
    ledger: Ledger, categories: Mapping[str, Category], currency: str
) -> tuple[UnsortedMerchant, ...]:
    """Liste ce qui reste à classer, une ligne par marchand.

    Args:
        ledger: Le livre de la personne.
        categories: La catégorie de chaque opération, par numéro.
        currency: Devise des comptes à regarder.

    Returns:
        Les marchands, ceux qui pèsent le plus en premier. Un libellé qui ne nomme personne a sa
        propre ligne : rien ne dit qu'il ressemble à un autre.
    """
    accounts = {account.key for account in ledger.accounts if account.currency == currency}
    merchants: defaultdict[tuple[str, str], list[Operation]] = defaultdict(list)
    for operation in ledger.operations:
        is_unsorted = categories.get(operation.key, Category.TO_SORT) is Category.TO_SORT
        if is_unsorted and operation.account in accounts:
            merchant = merchant_of(operation.label)
            merchants[merchant, "" if merchant else operation.key].append(operation)
    lines = [_unsorted(operations, currency) for operations in merchants.values()]
    return tuple(sorted(lines, key=lambda line: (-abs(line.amount), -line.count, line.key)))


def _decided(
    operation: Operation, merchant: str, learned: Mapping[tuple[str, bool], Category]
) -> Category | None:
    """Ce que la personne a décidé, pour cette ligne ou pour ce marchand."""
    if operation.choice is not None:
        return operation.choice
    # Un revenu appris ne vaut que pour l'argent reçu.
    is_income = operation.amount > 0 and (merchant, True) in learned
    return learned.get((merchant, is_income))


def _unsorted(operations: list[Operation], currency: str) -> UnsortedMerchant:
    # `max` garde le premier en cas d'égalité : à l'envers, c'est le dernier ajouté ce jour-là.
    # L'argent reçu d'abord : « Revenus », choisi pour ce marchand, ne vaudra que pour lui.
    last = max(reversed(operations), key=lambda operation: (operation.amount > 0, operation.day))
    amount = sum((operation.amount for operation in operations), Decimal(0))
    name = readable_name(last.label) or last.label
    return UnsortedMerchant(last.key, name, len(operations), amount, currency)
