"""Relevés de banque en PDF, du fichier aux opérations : rien de perdu, rien d'inventé.

Tous sont inventés et dessinés mot par mot. Chaque montant attendu se vérifie à la main, sur le
relevé écrit juste au-dessus.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from modules.finance_tracker.entities.bank_statement import (
    BankStatement,
    FoundOperation,
)
from modules.finance_tracker.use_cases.read_statement import read_statement
from shared.table_file import read_table_file
from tests._finance import TODAY
from tests._pdf_files import table_row, write_pdf

# Le bord droit des deux colonnes d'argent, sous leurs intitulés.
_DEBIT, _CREDIT = -420, -520


def _read(tmp_path: Path, *rows: str) -> BankStatement:
    path = write_pdf(tmp_path / "releve.pdf", "\n".join(rows))
    return read_statement(read_table_file(path, TODAY), TODAY)


def _operations(tmp_path: Path, *rows: str) -> list[FoundOperation]:
    (part,) = _read(tmp_path, *rows).parts
    return list(part.operations)


def _days(operations: list[FoundOperation]) -> list[str]:
    return [str(operation.day) for operation in operations]


# ─── L'année d'un jour court ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "period",
    [
        "Statement 01 DEC 26 to 31 DEC 26",
        "Statement 1st Dec 26 - 31st Dec 26",
        "Releve du 1er dec. 26 au 31 dec. 26",
    ],
)
def test_the_year_of_a_period_in_two_digits(tmp_path: Path, period: str) -> None:
    operations = _operations(
        tmp_path,
        table_row(780, (40, period)),
        table_row(765, (40, "Rates effective 01/01/2026")),
        table_row(740, (40, "Date"), (130, "Details"), (-420, "Paid out"), (-520, "Paid in")),
        table_row(720, (40, "03 DEC"), (130, "SALARY"), (_CREDIT, "1,850.00")),
        table_row(700, (40, "14 DEC"), (130, "LANDLORD"), (_DEBIT, "650.00")),
    )

    assert _days(operations) == ["2026-12-03", "2026-12-14"]


def test_an_hour_after_a_day_is_not_its_year(tmp_path: Path) -> None:
    operations = _operations(
        tmp_path,
        table_row(780, (40, "Printed on 28 Dec 14:30, balances at 31/12/2026")),
        table_row(740, (40, "Date"), (130, "Details"), (-420, "Paid out"), (-520, "Paid in")),
        table_row(720, (40, "03 DEC"), (130, "SALARY"), (_CREDIT, "1,850.00")),
        table_row(700, (40, "14 DEC"), (130, "LANDLORD"), (_DEBIT, "650.00")),
    )

    assert _days(operations) == ["2026-12-03", "2026-12-14"]
