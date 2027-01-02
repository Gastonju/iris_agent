"""Lit un relevé en PDF, dans un petit programme à part (voir `pdf_program.py`)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from threading import Event
from typing import Any

from shared.pdf_program import PdfQuestion, ask_pdf_program
from shared.pdf_text.pdf_file import PdfError, PdfProblem
from shared.table_problem import FileProblem, TableFileError

# Mesuré : 60 pages de 90 opérations prennent 36 s.
_LONGEST_S = 120.0
_PROBLEMS = {
    PdfProblem.PROTECTED: FileProblem.PROTECTED,
    PdfProblem.TOO_LONG: FileProblem.TOO_LONG,
    PdfProblem.NO_READER: FileProblem.NO_READER,
}


@dataclass(frozen=True)
class PdfStatement:
    """Ce qu'un relevé en PDF contient."""

    rows: list[list[str]] = field(repr=False)
    # Pages faites d'une image, à partir de 1 : leurs opérations manquent dans `rows`.
    unread_pages: tuple[int, ...] = ()


def read_pdf_statement(
    path: Path, today: date | None, cancelled: Event | None = None
) -> PdfStatement:
    """Lit un relevé en PDF. Bloquant, deux minutes au plus : jamais sur le fil Qt.

    Args:
        path: Le PDF.
        today: Pour un relevé de compte, la date du jour : ses colonnes sont retrouvées, et ses
            pages illisibles nommées. Sans elle, chaque ligne est un seul texte.
        cancelled: Arrête la lecture.

    Raises:
        TableFileError: Il est trop long, protégé, abîmé, fait d'images ou piégé, il manque à Iris
            de quoi le lire, ou la lecture est abandonnée.
    """
    try:
        return ask_pdf_program(
            PdfQuestion.STATEMENT,
            path,
            _statement_of,
            longest_s=_LONGEST_S,
            cancelled=cancelled,
            today=None if today is None else today.isoformat(),
        )
    except PdfError as error:
        raise TableFileError(_PROBLEMS.get(error.problem, FileProblem.UNREADABLE)) from error


def _statement_of(found: Any) -> PdfStatement:
    rows = [[str(cell) for cell in row] for row in found["rows"]]
    return PdfStatement(rows, tuple(int(page) for page in found["unread_pages"]))
