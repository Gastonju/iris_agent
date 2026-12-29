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
from itertools import islice
from pathlib import Path
from posixpath import join, normpath
from typing import TypeVar
from xml.etree import ElementTree

from shared.pdf_text.pdf_file import PdfError, PdfProblem, read_pdf
from shared.pdf_text.pdf_table import read_pdf_table
from shared.pdf_text.pdf_words import TooManyPagesError
from shared.table_cells import Cell, Habits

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
# Un classeur entier, une fois déplié.
_LARGEST_BOOK = 50_000_000
_MOST_ROWS = 50_000
# Un classeur de 30 Ko peut se déplier en millions de cellules vides.
_MOST_CELLS = 1_000_000
# Un texte est rangé une seule fois : cité par un million de cellules, il remplirait la mémoire.
_LONGEST_TEXT = 2_000
_MOST_PARTS_OF_A_ROW = 100_000
# Une cellule placée très loin à droite obligerait à créer toutes celles d'avant.
_MOST_COLUMNS = 200
_MOST_PAGES = 60
_DELIMITERS = (";", "\t", ",", "|")
# Assez de lignes pour reconnaître le séparateur, et de signes pour écrire un jour.
_ROWS_SEEN = 300
_LONGEST_DAY = 40
_OTHER_CELLS = re.compile(r"[;\t|]")
_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_LINK = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_LINKED = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
_BOOK, _LINKS, _SHEETS = "xl/workbook.xml", "xl/_rels/workbook.xml.rels", "xl/worksheets/"
_TEXTS, _STYLES = "xl/sharedStrings.xml", "xl/styles.xml"
# Les seules façons dont Excel range ses feuilles.
_COMPRESSIONS = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
_REFERENCE = re.compile(r"([A-Z]{1,3})\d+")
# Excel compte les jours depuis le 30 décembre 1899, et depuis 1904 dans des classeurs nés sur Mac.
_EXCEL_START, _MAC_START = date(1899, 12, 30), date(1904, 1, 1)
_DATE_FORMATS = frozenset((*range(14, 18), 22))
_DATE_LETTERS = re.compile(r"[dy]", re.IGNORECASE)
_NOT_A_FORMAT = re.compile(r'"[^"]*"|\[[^\]]*\]|\\.')
# Excel n'en écrit pas de plus long, et le lire prendrait des minutes.
_LONGEST_FORMAT = 255


def read_table_file(path: Path, today: date | None = None) -> list[list[Cell]]:
    """Lit les lignes d'un fichier. Bloquant : jamais sur le fil Qt.

    Args:
        path: Fichier choisi par la personne.
        today: Pour un relevé de compte, la date du jour : les colonnes d'un PDF sont retrouvées, et
            ses dates sans année reçoivent la leur ; le nom de chaque feuille d'un classeur est
            écrit au-dessus d'elle. Sans elle, une ligne d'un PDF est un seul texte.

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
        return _read_text(data)
    except OSError as error:
        raise TableFileError(FileProblem.UNREADABLE) from error


def _read_text(data: bytes) -> list[list[Cell]]:
    """Lit un CSV, quel que soit son séparateur."""
    # Un saut de page sépare deux lignes, lui aussi.
    text = _decode(data).replace("\f", "\n")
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
    return _all_rows(row[:_MOST_COLUMNS] for row in rows)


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


def _read_workbook(path: Path, with_names: bool) -> list[list[Cell]]:
    """Lit toutes les feuilles d'un classeur Excel, l'une après l'autre."""
    try:
        with zipfile.ZipFile(path) as archive:
            return _all_rows(_Workbook(archive).rows(with_names))
    except (
        *(zipfile.BadZipFile, zlib.error, EOFError),
        *(ElementTree.ParseError, ValueError, KeyError),
    ) as error:
        raise TableFileError(FileProblem.UNREADABLE) from error
    except RuntimeError as error:  # Un classeur protégé par un mot de passe.
        raise TableFileError(FileProblem.PROTECTED) from error


class _Workbook:
    """Un classeur Excel ouvert, dont rien n'est cru sur parole."""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        self._archive, self._names = archive, set(archive.namelist())
        self._room, self._count = _LARGEST_BOOK, 0
        self._texts = self._shared_texts()
        self._dates = self._date_styles()
        self._start, self._sheets = self._describe()

    def rows(self, with_names: bool) -> Iterator[list[Cell]]:
        """Lignes de toutes les feuilles, dans l'ordre où la personne les voit.

        Args:
            with_names: Vrai pour écrire le nom de chacune au-dessus d'elle.
        """
        for name, file in self._sheets:
            if name and with_names:
                yield [name]
            for row in self._elements(file, f"{_MAIN}row"):
                yield self._cells(row)

    def _describe(self) -> tuple[date, list[tuple[str, str]]]:
        """Premier jour compté par ce classeur, puis nom et fichier de ses feuilles visibles."""
        files = sorted(name for name in self._names if name.startswith(f"{_SHEETS}sheet"))
        unnamed = [("", file) for file in files]
        if not {_BOOK, _LINKS} <= self._names:
            return _EXCEL_START, unnamed
        # Leur place est dite depuis « xl/ », ou depuis la racine.
        places = {
            link.get("Id"): normpath(join("/xl", link.get("Target", "")))[1:]
            for link in self._elements(_LINKS, _LINKED)
        }
        book = next(self._elements(_BOOK, f"{_MAIN}workbook"), ElementTree.Element(""))
        properties = book.find(f"{_MAIN}workbookPr")
        is_from_a_mac = properties is not None and properties.get("date1904") in ("1", "true")
        sheets = [
            (sheet.get("name", ""), places.get(sheet.get(_LINK), ""))
            for sheet in book.iter(f"{_MAIN}sheet")
            if sheet.get("state", "visible") == "visible"
        ]
        # Un onglet peut n'être qu'un graphique.
        found = [(name, file) for name, file in sheets if file.startswith(_SHEETS)]
        return _MAC_START if is_from_a_mac else _EXCEL_START, found or unnamed

    def _elements(self, name: str, tag: str) -> Iterator[ElementTree.Element]:
        """Éléments de cette sorte, l'un après l'autre : chacun est oublié avant le suivant."""
        parts = count = 0
        # Sans définitions, il ne reste rien à détourner : ni entité externe, ni bombe d'entités.
        content = io.StringIO(self._safe_xml(name))
        for _, element in ElementTree.iterparse(content):  # noqa: S314  # nosec B314
            parts += 1
            if parts > _MOST_PARTS_OF_A_ROW:
                raise ValueError("une seule ligne trop longue")
            if element.tag == tag:
                count += 1
                if count > _MOST_CELLS:
                    raise TableFileError(FileProblem.TOO_LONG)
                yield element
                element.clear()
                parts = 0

    def _safe_xml(self, name: str) -> str:
        """Une partie du classeur, sans rien de caché.

        Raises:
            TableFileError: Le classeur est trop gros.
            ValueError: Elle contient des définitions, n'est pas en UTF-8, ou est rangée autrement
                que par Excel.
        """
        entry = self._archive.getinfo(name)
        if entry.compress_type not in _COMPRESSIONS:
            raise ValueError("rangement inconnu")
        # La taille annoncée peut mentir : c'est la lecture qui est bornée.
        with self._archive.open(entry) as part:
            data = part.read(self._room + 1)
        self._room -= len(data)
        if self._room < 0:
            raise TableFileError(FileProblem.TOO_BIG)
        # Excel écrit en UTF-8. L'UTF-16, que le lecteur XML devinerait seul, cacherait ce qui
        # suit : il se trahit par ses caractères nuls.
        content = data.decode("utf-8-sig")
        if any(sign in content for sign in ("\0", "<!DOCTYPE", "<!ENTITY")):
            raise ValueError("définitions refusées")
        return content

    def _shared_texts(self) -> list[str]:
        """Les textes que les cellules citent par leur numéro."""
        items = self._elements(_TEXTS, f"{_MAIN}si") if _TEXTS in self._names else ()
        return list(map(_text_of, items))

    def _date_styles(self) -> frozenset[int]:
        """Numéros des styles qui affichent une date."""
        if _STYLES not in self._names:
            return frozenset()
        custom = {
            int(known.get("numFmtId", "0"))
            for known in self._elements(_STYLES, f"{_MAIN}numFmt")
            if _shows_a_date(known.get("formatCode", ""))
        }
        formats = next(self._elements(_STYLES, f"{_MAIN}cellXfs"), ())
        return frozenset(
            index
            for index, style in enumerate(formats)
            if int(style.get("numFmtId", "0")) in _DATE_FORMATS | custom
        )

    def _cells(self, row: ElementTree.Element) -> list[Cell]:
        """Cellules d'une ligne."""
        cells: list[Cell] = []
        self._count += len(row)
        if self._count > _MOST_CELLS:
            raise TableFileError(FileProblem.TOO_LONG)
        for cell in row.iter(f"{_MAIN}c"):
            # Excel n'écrit pas les cellules vides : leur place vient de la référence.
            index = _column(cell.get("r", ""), len(cells))
            if index >= _MOST_COLUMNS:
                break
            cells.extend("" for _ in range(index - len(cells)))
            cells.append(self._cell(cell))
        return cells

    def _cell(self, cell: ElementTree.Element) -> Cell:
        kind = cell.get("t", "n")
        if kind == "inlineStr":
            return "".join(map(_text_of, cell.iter(f"{_MAIN}is")))
        value = cell.findtext(f"{_MAIN}v") or ""
        if kind == "s":
            return self._texts[int(value)] if value and 0 <= int(value) < len(self._texts) else ""
        if kind != "n" or not value:
            return value
        number = float(value)
        if int(cell.get("s", "0")) in self._dates and 0 < number < 100_000:
            return self._start + timedelta(days=int(number))
        return number


def _text_of(item: ElementTree.Element) -> str:
    """Texte d'une cellule, sans la prononciation qu'un Excel japonais range à côté."""
    parts = (*item.findall(f"{_MAIN}t"), *item.findall(f"{_MAIN}r/{_MAIN}t"))
    return "".join(part.text or "" for part in parts)[:_LONGEST_TEXT]


def _shows_a_date(written: str) -> bool:
    is_a_format = len(written) <= _LONGEST_FORMAT
    return is_a_format and _DATE_LETTERS.search(_NOT_A_FORMAT.sub("", written)) is not None


def _column(reference: str, following: int) -> int:
    found = _REFERENCE.fullmatch(reference)
    if found is None:
        return following
    index = 0
    for letter in found[1]:
        index = index * 26 + ord(letter) - ord("A") + 1
    return max(index - 1, following)
