"""Lit les feuilles d'un classeur Excel, sans jamais faire confiance au fichier.

Sa taille est bornée avant d'être lue, il est parcouru ligne par ligne, et les définitions qu'un XML
peut cacher sont refusées. Sert aux relevés que la personne ouvre, et à la tâche de nuit, qui n'a
que Python : rien d'autre que la bibliothèque standard ne doit être importé ici.
"""

from __future__ import annotations

import io
import re
import zipfile
import zlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import islice
from pathlib import Path
from posixpath import join, normpath
from typing import IO, TypeVar
from xml.etree import ElementTree

from shared.table_cells import Cell
from shared.table_problem import FileProblem, TableFileError

_AnyCell = TypeVar("_AnyCell", bound=Cell)

# Une cellule placée très loin à droite obligerait à créer toutes celles d'avant.
MOST_COLUMNS = 200
_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_LINK = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_LINKED = "{http://schemas.openxmlformats.org/package/2006/relationships}Relationship"
_BOOK, _LINKS, _SHEETS = "xl/workbook.xml", "xl/_rels/workbook.xml.rels", "xl/worksheets/"
_TEXTS, _STYLES = "xl/sharedStrings.xml", "xl/styles.xml"
# Les seules qu'Excel écrit. Rien ne borne ce que les autres déplient d'un coup.
_COMPRESSIONS = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
_REFERENCE = re.compile(r"([A-Z]{1,3})\d+")
# Bien plus qu'un vrai libellé. Étudier un seul texte de 49 Mo figerait la fenêtre.
_LONGEST_TEXT = 2_000
# Excel compte les jours depuis le 30 décembre 1899, et depuis 1904 dans des classeurs nés sur Mac.
_EXCEL_START, _MAC_START = date(1899, 12, 30), date(1904, 1, 1)
_DATE_FORMATS = frozenset((*range(14, 18), 22))
_DATE_LETTERS = re.compile(r"[dy]", re.IGNORECASE)
# Sans crochet à l'intérieur : cherchée jusqu'au bout pour chacun, la fin prendrait des heures.
_NOT_A_FORMAT = re.compile(r'"[^"]*"|\[[^\[\]]*\]|\\.')
# Bien plus long qu'un vrai format.
_LONGEST_FORMAT = 1_000


@dataclass(frozen=True)
class Limits:
    """Au-delà de l'une de ces limites, le classeur est refusé en entier.

    Attributes:
        opened_bytes: Taille de ce qui est lu, une fois déplié. Le texte de ses cellules ne la
            dépasse pas non plus : écrit une seule fois, il peut être montré par des milliers
            d'entre elles.
        rows: Lignes lues, toutes feuilles réunies.
        cells: Cellules lues. Un classeur de 30 Ko peut se déplier en millions de cellules vides.
        parts_of_a_row: Éléments XML d'une seule ligne.
    """

    opened_bytes: int
    rows: int
    cells: int
    parts_of_a_row: int


def read_workbook(
    file: Path | IO[bytes], limits: Limits, sheet: str = "", with_names: bool = False
) -> list[list[Cell]]:
    """Lit un classeur. Bloquant : jamais sur le fil Qt.

    Args:
        file: Le classeur.
        limits: Ce qu'il ne doit pas dépasser.
        sheet: Nom de la seule feuille à lire. Vide, toutes celles que la personne voit sont lues,
            dans leur ordre.
        with_names: Vrai pour écrire le nom de chaque feuille au-dessus d'elle.

    Raises:
        TableFileError: Il est trop gros, trop long, protégé ou abîmé, ou n'a pas cette feuille.
    """
    try:
        with zipfile.ZipFile(file) as archive:
            return all_rows(_Workbook(archive, limits).rows(sheet, with_names), limits.rows)
    except (
        *(zipfile.BadZipFile, zlib.error, EOFError),
        *(ElementTree.ParseError, ValueError, KeyError),
    ) as error:
        raise TableFileError(FileProblem.UNREADABLE) from error
    except RuntimeError as error:  # Un classeur protégé par un mot de passe.
        raise TableFileError(FileProblem.PROTECTED) from error


def all_rows(rows: Iterable[list[_AnyCell]], most: int) -> list[list[_AnyCell]]:
    """Toutes les lignes, ou une erreur : jamais une partie sans le dire.

    Args:
        rows: Les lignes.
        most: Nombre à ne pas dépasser.

    Raises:
        TableFileError: Il y en a plus.
    """
    read = list(islice(rows, most + 1))
    if len(read) > most:
        raise TableFileError(FileProblem.TOO_LONG)
    return read


class _Workbook:
    """Un classeur ouvert, dont rien n'est cru sur parole."""

    def __init__(self, archive: zipfile.ZipFile, limits: Limits) -> None:
        # Le même nom peut y être dix mille fois.
        self._archive, self._names = archive, set(archive.namelist())
        self._limits, self._room = limits, limits.opened_bytes
        self._cells_read = self._letters_read = 0
        self._texts = self._shared_texts()
        self._dates = self._date_styles()
        self._start, self._sheets = self._describe()

    def rows(self, only: str, with_names: bool) -> Iterator[list[Cell]]:
        """Lignes des feuilles, dans l'ordre où la personne les voit.

        Args:
            only: Nom de la seule à lire, vide pour les lire toutes.
            with_names: Vrai pour écrire le nom de chacune au-dessus d'elle.

        Raises:
            KeyError: Le classeur n'a pas cette feuille.
        """
        sheets = [(name, file) for name, file in self._sheets if only in ("", name)]
        if only and not sheets:
            raise KeyError("feuille absente")
        for name, file in sheets:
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
        steps = ElementTree.iterparse(content, ("start", "end"))  # noqa: S314  # nosec B314
        for step, element in steps:
            if step == "start":
                # Comptés dès l'ouverture : certains ne se ferment jamais.
                parts += 1
                if parts > self._limits.parts_of_a_row:
                    raise ValueError("une seule ligne trop longue")
            elif element.tag == tag:
                count += 1
                if count > self._limits.cells:
                    raise TableFileError(FileProblem.TOO_LONG)
                yield element
                element.clear()
                parts = 0

    def _safe_xml(self, name: str) -> str:
        """Une partie du classeur, sans rien de caché.

        Raises:
            TableFileError: Le classeur est trop gros.
            ValueError: Elle contient des définitions, ou n'est pas écrite comme Excel l'écrit.
        """
        entry = self._archive.getinfo(name)
        if entry.compress_type not in _COMPRESSIONS:
            raise ValueError("compression inattendue")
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
        self._cells_read += len(row)
        if self._cells_read > self._limits.cells:
            raise TableFileError(FileProblem.TOO_LONG)
        for cell in row.iter(f"{_MAIN}c"):
            # Excel n'écrit pas les cellules vides : leur place vient de la référence.
            index = _column(cell.get("r", ""), len(cells))
            if index >= MOST_COLUMNS:
                break
            cells.extend("" for _ in range(index - len(cells)))
            cells.append(self._cell(cell))
        self._letters_read += sum(len(cell) for cell in cells if isinstance(cell, str))
        if self._letters_read > self._limits.opened_bytes:
            raise TableFileError(FileProblem.TOO_BIG)
        return cells

    def _cell(self, cell: ElementTree.Element) -> Cell:
        kind = cell.get("t", "n")
        if kind == "inlineStr":
            return "".join(map(_text_of, cell.iter(f"{_MAIN}is")))
        value = cell.findtext(f"{_MAIN}v") or ""
        if kind == "s":
            return self._texts[int(value)] if value and 0 <= int(value) < len(self._texts) else ""
        if kind != "n" or not value:
            return value[:_LONGEST_TEXT]
        number = float(value)
        if int(cell.get("s", "0")) in self._dates and 0 < number < 100_000:
            return self._start + timedelta(days=int(number))
        return number


def _text_of(item: ElementTree.Element) -> str:
    """Texte d'une cellule, sans la prononciation qu'un Excel japonais range à côté."""
    parts = (*item.findall(f"{_MAIN}t"), *item.findall(f"{_MAIN}r/{_MAIN}t"))
    return "".join(part.text or "" for part in parts)[:_LONGEST_TEXT]


def _shows_a_date(written: str) -> bool:
    return _DATE_LETTERS.search(_NOT_A_FORMAT.sub("", written[:_LONGEST_FORMAT])) is not None


def _column(reference: str, following: int) -> int:
    found = _REFERENCE.fullmatch(reference)
    if found is None:
        return following
    index = 0
    for letter in found[1]:
        index = index * 26 + ord(letter) - ord("A") + 1
    return max(index - 1, following)
