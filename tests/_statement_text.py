"""Lit un relevé écrit dans un essai, et dit ce qui en a été compris."""

from __future__ import annotations

from datetime import date

from modules.finance_tracker.entities.bank_statement import (
    BankStatement,
    LineDoubt,
    StatementPart,
)
from modules.finance_tracker.use_cases.read_statement import read_statement
from tests._finance import TODAY


def read(text: str, today: date = TODAY, **choices: object) -> BankStatement:
    """Lit un relevé écrit dans le test, une colonne après chaque point-virgule."""
    rows = [line.split(";") for line in text.strip("\n").splitlines()]
    return read_statement(rows, today, **choices)  # type: ignore[arg-type]


def only_part(text: str, **choices: object) -> StatementPart:
    """Le seul compte d'un relevé."""
    (part,) = read(text, **choices).parts  # type: ignore[arg-type]
    return part


def days(part: StatementPart) -> list[str]:
    """Les jours lus, du plus ancien au plus récent."""
    return [str(operation.day) for operation in part.operations]


def amounts(part: StatementPart) -> list[str]:
    """Les montants lus, avec leur signe."""
    return [str(operation.amount) for operation in part.operations]


def labels(part: StatementPart) -> list[str]:
    """Les libellés lus."""
    return [operation.label for operation in part.operations]


def doubts(part: StatementPart) -> list[tuple[LineDoubt, ...]]:
    """Ce que la personne doit vérifier, ligne par ligne."""
    return [operation.doubts for operation in part.operations]
