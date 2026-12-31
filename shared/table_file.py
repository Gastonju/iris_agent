"""Ouvre un tableau exporté par une banque ou un courtier : CSV, Excel ou PDF.

Un fichier reçu d'ailleurs n'est jamais sûr : sa taille est bornée avant d'être lue, et un classeur
passe par `workbook.py`, qui refuse les pièges. Rien n'y est exécuté, rien n'en est gardé. Un
fichier trop long est refusé en entier : sans ses dernières lignes, des opérations manqueraient.
"""

from __future__ import annotations

import codecs
import csv
import io
import locale
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import date
from pathlib import Path

from shared.pdf_text.pdf_file import PdfError, PdfProblem, read_pdf
from shared.pdf_text.pdf_table import read_pdf_table
from shared.pdf_text.pdf_words import TooManyPagesError
from shared.table_cells import Cell, Habits
from shared.table_problem import FileProblem, TableFileError
from shared.workbook import MOST_COLUMNS, Limits, all_rows, read_workbook

SUFFIXES = (".csv", ".txt", ".tsv", ".xls", ".xlsx", ".pdf")
# Début d'un classeur d'avant 2007, qu'Iris ne lit pas, et d'un classeur récent. Des banques donnent
# le nom d'un vieux classeur à un simple texte.
_OLD_WORKBOOK, _WORKBOOK = b"\xd0\xcf\x11\xe0", b"PK\x03\x04"
_LARGEST_FILE = 20_000_000
# Un classeur entier, une fois déplié.
_LARGEST_BOOK = 50_000_000
_MOST_ROWS = 50_000
# Un classeur de 30 Ko peut se déplier en millions de cellules vides.
_MOST_CELLS = 1_000_000
_MOST_PARTS_OF_A_ROW = 100_000
_MOST_PAGES = 60
_DELIMITERS = (";", "\t", ",", "|")
# Assez de lignes pour reconnaître le séparateur, et de signes pour écrire un jour.
_ROWS_SEEN = 300
_LONGEST_DAY = 40
_OTHER_CELLS = re.compile(r"[;\t|]")
# Les accents d'Europe de l'Ouest et d'Amérique, sur un PC.
_WESTERN = "cp1252"


def read_table_file(path: Path, today: date | None = None) -> list[list[Cell]]:
    """Lit les lignes d'un fichier. Bloquant : jamais sur le fil Qt.

    Args:
        path: Fichier choisi par la personne.
        today: Pour un relevé de compte, la date du jour : les colonnes d'un PDF sont retrouvées, et
            ses dates sans année reçoivent la leur ; le nom de chaque feuille d'un classeur est
            écrit au-dessus d'elle ; les accents d'un vieux CSV sont ceux du pays de ce PC.
            Sans elle, une ligne d'un PDF est un seul texte.

    Raises:
        TableFileError: Il est trop gros, trop long, protégé, abîmé ou d'une autre sorte.
    """
    suffix = path.suffix.lower()
    if suffix not in SUFFIXES:
        raise TableFileError(FileProblem.UNSUPPORTED)
    try:
        if path.stat().st_size > _LARGEST_FILE:
            raise TableFileError(FileProblem.TOO_BIG)
        if suffix == ".pdf":
            return _read_pdf(path, today)
        data = path.read_bytes()
        if data.startswith(_OLD_WORKBOOK):
            # Excel range un classeur récent dans un ancien pour le protéger par un mot de passe.
            is_locked = suffix == ".xlsx"
            raise TableFileError(FileProblem.PROTECTED if is_locked else FileProblem.UNSUPPORTED)
        if suffix == ".xlsx" or data.startswith(_WORKBOOK):
            return _read_workbook(path, with_names=today is not None)
        text = _decode(data, is_from_here=today is not None)
        if suffix == ".xls" and text.lstrip().startswith("<"):
            # Une page web, sous le nom d'un vieux classeur : seul un tableur sait l'ouvrir.
            raise TableFileError(FileProblem.UNSUPPORTED)
        return _read_text(text)
    except OSError as error:
        raise TableFileError(FileProblem.UNREADABLE) from error


def _read_text(text: str) -> list[list[Cell]]:
    """Lit un CSV, quel que soit son séparateur."""
    # Un saut de page sépare deux lignes, lui aussi.
    text = text.replace("\f", "\n")
    tables = [_split(text, delimiter) for delimiter in _DELIMITERS]
    return [list(row) for row in max(tables, key=_likeness)]


def _split(text: str, delimiter: str) -> list[list[str]]:
    """Lignes et cellules d'un texte, avec ce séparateur."""
    if text.count(delimiter) > _MOST_CELLS:
        raise TableFileError(FileProblem.TOO_LONG)
    # Un libellé entre guillemets peut tenir sur plusieurs lignes : le texte est donné entier, sinon
    # ses mots seraient collés.
    try:
        rows = _cut(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    except csv.Error:
        rows = []
    holds_lines = any("\n" in cell and delimiter in cell for row in rows for cell in row)
    if (rows and not holds_lines) or _are_quotes_closed(text, delimiter):
        return rows
    # Un guillemet jamais refermé avale les lignes du dessous, jusqu'au guillemet suivant.
    lines = io.StringIO(text, newline="")
    unquoted = _cut(csv.reader(lines, delimiter=delimiter, quoting=csv.QUOTE_NONE))
    return max(rows, [[cell.strip('"') for cell in row] for row in unquoted], key=_likeness)


def _cut(rows: Iterable[list[str]]) -> list[list[str]]:
    return all_rows((row[:MOST_COLUMNS] for row in rows), _MOST_ROWS)


def _are_quotes_closed(text: str, delimiter: str) -> bool:
    try:
        for _ in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True):
            pass
    except csv.Error:
        return False
    return True


def _likeness(rows: Sequence[Sequence[str]]) -> tuple[int, int]:
    """De quoi choisir un séparateur : les lignes où un jour a sa propre cellule, puis la taille.

    Des libellés pleins de virgules feraient de « , » le séparateur d'un fichier qui n'en a pas.
    """
    wide = [row for row in rows if len(row) > 1]
    days = sum(any(map(_is_a_day, row)) for row in wide[:_ROWS_SEEN])
    widths = Counter(map(len, wide))
    return days, max((width * count for width, count in widths.items()), default=0)


def _is_a_day(cell: str) -> bool:
    is_alone = len(cell) <= _LONGEST_DAY and not _OTHER_CELLS.search(cell)
    return is_alone and Habits().day(cell) is not None


def _decode(data: bytes, is_from_here: bool) -> str:
    """Le texte d'un fichier. Une banque est de ce pays, un courtier souvent non."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        encoding = _encoding_of_this_country() if is_from_here else _WESTERN
        return data.decode(encoding, errors="replace")


def _encoding_of_this_country() -> str:
    """Comment les PC de ce pays écrivaient leurs accents : une banque d'ici fait pareil."""
    usual = codecs.lookup(locale.getencoding()).name
    # Celui d'un Mac ou de Linux ne dit rien du pays.
    return _WESTERN if usual in ("utf-8", "ascii") else usual


def _read_pdf(path: Path, today: date | None) -> list[list[Cell]]:
    try:
        if today is not None:
            return [list(row) for row in read_pdf_table(path, today, _MOST_PAGES)]
        pages = read_pdf(path, with_formulas=False, max_pages=_MOST_PAGES + 1)
    except TooManyPagesError as error:
        raise TableFileError(FileProblem.TOO_LONG) from error
    except PdfError as error:
        is_locked = error.problem is PdfProblem.PROTECTED
        problem = FileProblem.PROTECTED if is_locked else FileProblem.UNREADABLE
        raise TableFileError(problem) from error
    if len(pages) > _MOST_PAGES:
        raise TableFileError(FileProblem.TOO_LONG)
    return [[line] for page in pages for line in page.splitlines() if line.strip()]


def _read_workbook(path: Path, with_names: bool) -> list[list[Cell]]:
    """Lit toutes les feuilles d'un classeur Excel, l'une après l'autre."""
    limits = Limits(_LARGEST_BOOK, _MOST_ROWS, _MOST_CELLS, _MOST_PARTS_OF_A_ROW)
    return read_workbook(path, limits, with_names=with_names)
