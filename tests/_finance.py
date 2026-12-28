"""Comptes inventés, dont chaque chiffre se vérifie à la main. Jamais un vrai relevé."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.entities.operation import Account, Operation

# Un mardi. Le module reçoit toujours cette date, jamais l'horloge.
TODAY = date(2026, 12, 29)
MAIN = Account("main", "Compte courant", "EUR", Decimal("1250.40"), date(2026, 12, 28))
SAVINGS = Account("savings", "Livret", "EUR")


def operation(
    day: date, label: str, amount: str, account: str = "main", **changes: object
) -> Operation:
    """Une opération. Son numéro se déduit du reste, sauf s'il est donné."""
    known = {"key": f"{account}-{day}-{label}-{amount}", **changes}
    return Operation(account=account, day=day, label=label, amount=Decimal(amount), **known)  # type: ignore[arg-type]


def ledger(*operations: Operation, **changes: object) -> Ledger:
    """Un livre avec un compte courant et un livret."""
    return Ledger(**{"accounts": (MAIN, SAVINGS), "operations": operations, **changes})  # type: ignore[arg-type]
