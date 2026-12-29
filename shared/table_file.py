"""Ouvre un tableau exporté par une banque ou un courtier : CSV, Excel ou PDF.

Un fichier reçu d'ailleurs n'est jamais sûr : sa taille est bornée avant d'être lue, un classeur est
parcouru ligne par ligne, et les définitions qu'un XML peut cacher sont refusées. Rien n'y est
exécuté, rien n'en est gardé. Un fichier trop long est refusé en entier : sans ses dernières lignes,
des opérations manqueraient.
"""

from __future__ import annotations

import csv
import io
import locale
import re
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from datetime import date, timedelta
from enum import StrEnum
from itertools import chain, islice
from pathlib import Path
from typing import TypeVar
from xml.etree import ElementTree

from shared.pdf_text.pdf_file import PdfError, PdfProblem, read_pdf
from shared.pdf_text.pdf_table import read_pdf_table
from shared.pdf_text.pdf_words import TooManyPagesError
from shared.table_cells import Cell

_AnyCell = TypeVar("_AnyCell", bound=Cell)


class FileProblem(StrEnum):
    """Pourquoi un fichier ne donne rien."""

    UNSUPPORTED = "unsupported"
    TOO_BIG = "too_big"
    TOO_LONG = "too_long"
    PROTECTED = "protected"
    UNREADABLE = "unreadable"
    # Le tableau est lu, mais rien de ce que le module y cherche ne s'y trouve.
    NOTHING_FOUND = "nothing_found"


class TableFileError(Exception):
    """Le fichier n'a pas pu être lu."""

    def __init__(self, problem: FileProblem) -> None:
        """Garde la raison, jamais le nom ni le contenu du fichier."""
        super().__init__(problem.value)
        self.problem = problem


SUFFIXES = (".csv", ".txt", ".tsv", ".xls", ".xlsx", ".pdf")
# Début d'un classeur d'avant 2007, qu'Iris ne lit pas, et d'un classeur récent. Des banques donnent
# le nom d'un vieux classeur à un simple texte.
_OLD_WORKBOOK, _WORKBOOK = b"\xd0\xcf\x11\xe0", b"PK\x03\x04"
_LARGEST_FILE = 20_000_000
_LARGEST_SHEET = 50_000_000
_MOST_ROWS = 50_000
# Un classeur de 30 Ko peut se déplier en millions de cellules vides.
_MOST_CELLS = 1_000_000
_MOST_PARTS_OF_A_ROW = 100_000
# Une cellule placée très loin à droite obligerait à créer toutes celles d'avant.
_MOST_COLUMNS = 200
_MOST_PAGES = 60
_DELIMITERS = (";", "\t", ",", "|")
_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REFERENCE = re.compile(r"([A-Z]{1,3})\d+")
# Excel compte les jours depuis le 30 décembre 1899.
_EXCEL_START = date(1899, 12, 30)
_DATE_FORMATS = frozenset((*range(14, 18), 22))
_DATE_LETTERS = re.compile(r"[dy]", re.IGNORECASE)
_NOT_A_FORMAT = re.compile(r'"[^"]*"|\[[^\]]*\]|\\.')


def read_table_file(path: Path, today: date | None = None) -> list[list[Cell]]:
    """Lit les lignes d'un fichier. Bloquant : jamais sur le fil Qt.

    Args:
        path: Fichier choisi par la personne.
        today: Pour un relevé de compte, la date du jour : les colonnes d'un PDF sont retrouvées, et
            ses dates sans année reçoivent la leur. Sans elle, une ligne d'un PDF est un seul texte.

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
            return _read_workbook(path)
        return _read_text(data)
    except OSError as error:
        raise TableFileError(FileProblem.UNREADABLE) from error


def _read_text(data: bytes) -> list[list[Cell]]:
    """Lit un CSV, quel que soit son séparateur."""
    text = _decode(data)
    tables = []
    for delimiter in _DELIMITERS:
        try:
            # Un libellé entre guillemets peut tenir sur plusieurs lignes : le fichier est donné
            # entier, sinon ses mots seraient collés.
            lines = io.StringIO(text, newline="")
            rows = _all_rows(csv.reader(lines, delimiter=delimiter))
        except csv.Error:
            continue
        widths = Counter(len(row) for row in rows if len(row) > 1)
        width, count = max(widths.items(), key=lambda item: item[0] * item[1], default=(0, 0))
        tables.append((width * count, rows))
    if not tables:
        raise TableFileError(FileProblem.UNREADABLE)
    best = max(tables, key=lambda table: table[0])[1]
    return [list(row) for row in best]


def _all_rows(rows: Iterable[list[_AnyCell]]) -> list[list[_AnyCell]]:
    """Toutes les lignes, ou une erreur : jamais une partie sans le dire."""
    read = list(islice(rows, _MOST_ROWS + 1))
    if len(read) > _MOST_ROWS:
        raise TableFileError(FileProblem.TOO_LONG)
    return read


def _decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode(_encoding_of_this_country(), errors="replace")


def _encoding_of_this_country() -> str:
    """Comment les PC de ce pays écrivaient leurs accents : une banque d'ici fait pareil."""
    usual = locale.getencoding().lower()
    # Celui d'un Mac ou de Linux ne dit rien du pays.
    return "cp1252" if usual.replace("-", "") in ("utf8", "cp65001", "ascii") else usual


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


def _read_workbook(path: Path) -> list[list[Cell]]:
    """Lit toutes les feuilles d'un classeur Excel, l'une après l'autre."""
    try:
        with zipfile.ZipFile(path) as book:
            names = book.namelist()
            texts = _shared_texts(book) if "xl/sharedStrings.xml" in names else []
            dates = _date_styles(book) if "xl/styles.xml" in names else frozenset()
            sheets = sorted(name for name in names if name.startswith("xl/worksheets/sheet"))
            found = chain.from_iterable(_elements(book, name, "row") for name in sheets)
            return _all_rows(_sheet_rows(found, texts, dates))
    except (zipfile.BadZipFile, zlib.error, ElementTree.ParseError, ValueError, KeyError) as error:
        raise TableFileError(FileProblem.UNREADABLE) from error
    except RuntimeError as error:  # Un classeur protégé par un mot de passe.
        raise TableFileError(FileProblem.PROTECTED) from error


def _elements(book: zipfile.ZipFile, name: str, tag: str) -> Iterator[ElementTree.Element]:
    """Éléments de cette sorte, l'un après l'autre : chacun est oublié avant le suivant."""
    parts = 0
    # Sans définitions, il ne reste rien à détourner : ni entité externe, ni bombe d'entités.
    content = io.StringIO(_safe_xml(book, name))
    for _, element in ElementTree.iterparse(content):  # noqa: S314  # nosec B314
        parts += 1
        if parts > _MOST_PARTS_OF_A_ROW:
            raise ValueError("une seule ligne trop longue")
        if element.tag == f"{_MAIN}{tag}":
            yield element
            element.clear()
            parts = 0


def _safe_xml(book: zipfile.ZipFile, name: str) -> str:
    """Une partie du classeur, sans rien de caché.

    Raises:
        TableFileError: Elle est trop grosse.
        ValueError: Elle contient des définitions, ou n'est pas en UTF-8.
    """
    if book.getinfo(name).file_size > _LARGEST_SHEET:
        raise TableFileError(FileProblem.TOO_BIG)
    # Excel écrit en UTF-8. L'UTF-16, que le lecteur XML devinerait seul, cacherait ce qui suit : il
    # se trahit par ses caractères nuls.
    content = book.read(name).decode("utf-8-sig")
    if any(sign in content for sign in ("\0", "<!DOCTYPE", "<!ENTITY")):
        raise ValueError("définitions refusées")
    return content


def _shared_texts(book: zipfile.ZipFile) -> list[str]:
    return [
        "".join(part.text or "" for part in item.iter(f"{_MAIN}t"))
        for item in _elements(book, "xl/sharedStrings.xml", "si")
    ]


def _date_styles(book: zipfile.ZipFile) -> frozenset[int]:
    """Numéros des styles qui affichent une date."""
    custom = {
        int(known.get("numFmtId", "0"))
        for known in _elements(book, "xl/styles.xml", "numFmt")
        if _DATE_LETTERS.search(_NOT_A_FORMAT.sub("", known.get("formatCode", "")))
    }
    formats = next(_elements(book, "xl/styles.xml", "cellXfs"), ())
    return frozenset(
        index
        for index, style in enumerate(formats)
        if int(style.get("numFmtId", "0")) in _DATE_FORMATS | custom
    )


def _sheet_rows(
    rows: Iterable[ElementTree.Element], texts: Sequence[str], dates: frozenset[int]
) -> Iterator[list[Cell]]:
    count = 0
    for row in rows:
        cells: list[Cell] = []
        count += len(row)
        if count > _MOST_CELLS:
            raise TableFileError(FileProblem.TOO_LONG)
        for cell in row.iter(f"{_MAIN}c"):
            # Excel n'écrit pas les cellules vides : leur place vient de la référence.
            index = _column(cell.get("r", ""), len(cells))
            if index >= _MOST_COLUMNS:
                break
            cells.extend("" for _ in range(index - len(cells)))
            cells.append(_cell(cell, texts, dates))
        yield cells


def _column(reference: str, following: int) -> int:
    found = _REFERENCE.fullmatch(reference)
    if found is None:
        return following
    index = 0
    for letter in found[1]:
        index = index * 26 + ord(letter) - ord("A") + 1
    return max(index - 1, following)


def _cell(cell: ElementTree.Element, texts: Sequence[str], dates: frozenset[int]) -> Cell:
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        return "".join(part.text or "" for part in cell.iter(f"{_MAIN}t"))
    value = cell.findtext(f"{_MAIN}v") or ""
    if kind == "s":
        return texts[int(value)] if value and int(value) < len(texts) else ""
    if kind != "n" or not value:
        return value
    number = float(value)
    if int(cell.get("s", "0")) in dates and 0 < number < 100_000:
        return _EXCEL_START + timedelta(days=int(number))
    return number
