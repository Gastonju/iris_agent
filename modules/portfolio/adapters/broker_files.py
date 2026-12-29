"""Ouvre le fichier exporté par un courtier : CSV, Excel ou PDF.

Un fichier reçu d'ailleurs n'est jamais sûr : sa taille est bornée avant d'être lue, et un classeur
passe par `workbook.py`, qui refuse les pièges. Rien n'y est exécuté, rien n'en est gardé. Un
fichier trop long est refusé en entier : sans ses dernières lignes, des ventes manqueraient.
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from modules.portfolio.adapters.workbook import Limits, all_rows, read_workbook
from modules.portfolio.entities.broker_statement import BrokerFileError, FileProblem
from modules.portfolio.use_cases.read_cells import Cell
from shared.pdf_text.pdf_file import PdfError, PdfProblem, read_pdf

SUFFIXES = (".csv", ".txt", ".tsv", ".xlsx", ".pdf")
_LARGEST_FILE = 20_000_000
_LARGEST_WORKBOOK = 50_000_000
_MOST_ROWS = 50_000
# Un classeur de 30 Ko peut se déplier en millions de cellules vides.
_MOST_CELLS = 1_000_000
_MOST_PARTS_OF_A_ROW = 100_000
_MOST_PAGES = 60
_DELIMITERS = (";", "\t", ",", "|")


def read_broker_file(path: Path) -> list[list[Cell]]:
    """Lit les lignes d'un fichier. Bloquant : jamais sur le fil Qt.

    Args:
        path: Fichier choisi par la personne.

    Raises:
        BrokerFileError: Il est trop gros, trop long, protégé, abîmé ou d'une autre sorte.
    """
    suffix = path.suffix.lower()
    if suffix not in SUFFIXES:
        raise BrokerFileError(FileProblem.UNSUPPORTED)
    try:
        if path.stat().st_size > _LARGEST_FILE:
            raise BrokerFileError(FileProblem.TOO_BIG)
        if suffix == ".pdf":
            return _read_pdf(path)
        if suffix == ".xlsx":
            return _read_workbook(path)
        return _read_text(path.read_bytes())
    except OSError as error:
        raise BrokerFileError(FileProblem.UNREADABLE) from error


def _read_text(data: bytes) -> list[list[Cell]]:
    """Lit un CSV, quel que soit son séparateur."""
    text = _decode(data)
    tables = []
    for delimiter in _DELIMITERS:
        try:
            rows = all_rows(csv.reader(text.splitlines(), delimiter=delimiter), _MOST_ROWS)
        except csv.Error:
            continue
        widths = Counter(len(row) for row in rows if len(row) > 1)
        width, count = max(widths.items(), key=lambda item: item[0] * item[1], default=(0, 0))
        tables.append((width * count, rows))
    if not tables:
        raise BrokerFileError(FileProblem.UNREADABLE)
    best = max(tables, key=lambda table: table[0])[1]
    return [list(row) for row in best]


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _read_pdf(path: Path) -> list[list[Cell]]:
    try:
        pages = read_pdf(path, with_formulas=False, max_pages=_MOST_PAGES + 1)
    except PdfError as error:
        is_locked = error.problem is PdfProblem.PROTECTED
        problem = FileProblem.PROTECTED if is_locked else FileProblem.UNREADABLE
        raise BrokerFileError(problem) from error
    if len(pages) > _MOST_PAGES:
        raise BrokerFileError(FileProblem.TOO_LONG)
    return [[line] for page in pages for line in page.splitlines() if line.strip()]


def _read_workbook(path: Path) -> list[list[Cell]]:
    """Lit toutes les feuilles d'un classeur Excel, l'une après l'autre."""
    limits = Limits(_LARGEST_WORKBOOK, _MOST_ROWS, _MOST_CELLS, _MOST_PARTS_OF_A_ROW)
    return read_workbook(path, limits)
