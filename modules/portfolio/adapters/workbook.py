"""Lit les feuilles d'un classeur Excel, sans jamais faire confiance au fichier.

Sa taille est bornée avant d'être lue, il est parcouru ligne par ligne, et les définitions qu'un XML
peut cacher sont refusées. Sert au relevé d'un courtier, sur le PC, et à la tâche de nuit, qui n'a
que Python : rien d'autre que la bibliothèque standard ne doit être importé ici.
"""

from __future__ import annotations

import io
import posixpath
import re
import zipfile
import zlib
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import chain, islice
from pathlib import Path
from typing import IO, TypeVar
from xml.etree import ElementTree

from modules.portfolio.entities.broker_statement import BrokerFileError, FileProblem
from modules.portfolio.use_cases.read_cells import Cell

_AnyCell = TypeVar("_AnyCell", bound=Cell)

# Une cellule placée très loin à droite obligerait à créer toutes celles d'avant.
_MOST_COLUMNS = 200
_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_LINKS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_LINK_OF_SHEET = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_REFERENCE = re.compile(r"([A-Z]{1,3})\d+")
# Excel compte les jours depuis le 30 décembre 1899.
_EXCEL_START = date(1899, 12, 30)
_DATE_FORMATS = frozenset((*range(14, 18), 22))
_DATE_LETTERS = re.compile(r"[dy]", re.IGNORECASE)
# Sans crochet à l'intérieur : cherchée jusqu'au bout pour chacun, la fin prendrait des heures.
_NOT_A_FORMAT = re.compile(r'"[^"]*"|\[[^\[\]]*\]|\\.')
# Bien plus long qu'un vrai format. Étudier d'un coup un texte de 49 Mo figerait la fenêtre.
_LONGEST_FORMAT = 1_000
# Les seules qu'Excel écrit. Rien ne borne ce que les autres déplient d'un coup.
_COMPRESSIONS = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)


@dataclass(frozen=True)
class Limits:
    """Au-delà de l'une de ces limites, le classeur est refusé en entier.

    Attributes:
        opened_bytes: Taille du classeur une fois ouvert. Le texte de ses cellules ne la dépasse pas
            non plus : écrit une seule fois, il peut être montré par des milliers d'entre elles.
        rows: Lignes lues, toutes feuilles réunies.
        cells: Cellules lues. Un classeur de 30 Ko peut se déplier en millions de cellules vides.
        parts_of_a_row: Éléments XML d'une seule ligne.
    """

    opened_bytes: int
    rows: int
    cells: int
    parts_of_a_row: int


def read_workbook(file: Path | IO[bytes], limits: Limits, sheet: str = "") -> list[list[Cell]]:
    """Lit un classeur. Bloquant : jamais sur le fil Qt.

    Args:
        file: Le classeur.
        limits: Ce qu'il ne doit pas dépasser.
        sheet: Nom de la seule feuille à lire. Vide, elles le sont toutes, l'une après l'autre.

    Raises:
        BrokerFileError: Il est trop gros, trop long, protégé ou abîmé, ou n'a pas cette feuille.
    """
    try:
        with zipfile.ZipFile(file) as book:
            if sum(part.file_size for part in book.infolist()) > limits.opened_bytes:
                raise BrokerFileError(FileProblem.TOO_BIG)
            # Le même nom peut y être dix mille fois.
            names = {*book.namelist()}
            texts = _shared_texts(book, limits) if "xl/sharedStrings.xml" in names else []
            dates = _date_styles(book, limits) if "xl/styles.xml" in names else frozenset()
            sheets = sorted(name for name in names if name.startswith("xl/worksheets/sheet"))
            if sheet:
                sheets = [_sheet_part(book, sheet, limits)]
            found = chain.from_iterable(_elements(book, name, "row", limits) for name in sheets)
            return all_rows(_sheet_rows(found, texts, dates, limits), limits.rows)
    except (zipfile.BadZipFile, zlib.error, ElementTree.ParseError, ValueError, KeyError) as error:
        raise BrokerFileError(FileProblem.UNREADABLE) from error
    except RuntimeError as error:  # Un classeur protégé par un mot de passe.
        raise BrokerFileError(FileProblem.PROTECTED) from error


def all_rows(rows: Iterable[list[_AnyCell]], most: int) -> list[list[_AnyCell]]:
    """Toutes les lignes, ou une erreur : jamais une partie sans le dire.

    Args:
        rows: Les lignes.
        most: Nombre à ne pas dépasser.

    Raises:
        BrokerFileError: Il y en a plus.
    """
    read = list(islice(rows, most + 1))
    if len(read) > most:
        raise BrokerFileError(FileProblem.TOO_LONG)
    return read


def _sheet_part(book: zipfile.ZipFile, name: str, limits: Limits) -> str:
    """Partie du classeur où est cette feuille : son numéro n'est pas toujours sa place.

    Raises:
        KeyError: Le classeur n'a pas cette feuille.
    """
    links = {
        sheet.get("name"): sheet.get(_LINK_OF_SHEET)
        for sheet in _elements(book, "xl/workbook.xml", "sheet", limits)
    }
    places = {
        link.get("Id"): link.get("Target", "")
        for link in _elements(
            book, "xl/_rels/workbook.xml.rels", "Relationship", limits, space=_LINKS
        )
    }
    # Une adresse qui commence par « / » part de la racine du classeur.
    return posixpath.join("xl", places[links[name]]).lstrip("/")


def _elements(
    book: zipfile.ZipFile, name: str, tag: str, limits: Limits, space: str = _MAIN
) -> Iterator[ElementTree.Element]:
    """Éléments de cette sorte, l'un après l'autre : chacun est oublié avant le suivant."""
    parts = 0
    # Sans définitions, il ne reste rien à détourner : ni entité externe, ni bombe d'entités.
    content = io.StringIO(_safe_xml(book, name))
    for _, element in ElementTree.iterparse(content):  # noqa: S314  # nosec B314
        parts += 1
        if parts > limits.parts_of_a_row:
            raise ValueError("une seule ligne trop longue")
        if element.tag == f"{space}{tag}":
            yield element
            element.clear()
            parts = 0


def _safe_xml(book: zipfile.ZipFile, name: str) -> str:
    """Une partie du classeur, sans rien de caché.

    Raises:
        ValueError: Elle contient des définitions, ou n'est pas écrite comme Excel l'écrit.
    """
    part = book.getinfo(name)
    with book.open(part) as file:
        if part.compress_type not in _COMPRESSIONS:
            raise ValueError("compression inattendue")
        # La taille annoncée peut mentir : la demander empêche d'en déplier plus.
        written = file.read(part.file_size)
    # Excel écrit en UTF-8. L'UTF-16, que le lecteur XML devinerait seul, cacherait ce qui suit : il
    # se trahit par ses caractères nuls.
    content = written.decode("utf-8-sig")
    if any(sign in content for sign in ("\0", "<!DOCTYPE", "<!ENTITY")):
        raise ValueError("définitions refusées")
    return content


def _shared_texts(book: zipfile.ZipFile, limits: Limits) -> list[str]:
    return [
        "".join(part.text or "" for part in item.iter(f"{_MAIN}t"))
        for item in _elements(book, "xl/sharedStrings.xml", "si", limits)
    ]


def _date_styles(book: zipfile.ZipFile, limits: Limits) -> frozenset[int]:
    """Numéros des styles qui affichent une date."""
    custom = {
        int(known.get("numFmtId", "0"))
        for known in _elements(book, "xl/styles.xml", "numFmt", limits)
        if _DATE_LETTERS.search(
            _NOT_A_FORMAT.sub("", known.get("formatCode", "")[:_LONGEST_FORMAT])
        )
    }
    formats = next(_elements(book, "xl/styles.xml", "cellXfs", limits), ())
    return frozenset(
        index
        for index, style in enumerate(formats)
        if int(style.get("numFmtId", "0")) in _DATE_FORMATS | custom
    )


def _sheet_rows(
    rows: Iterable[ElementTree.Element],
    texts: Sequence[str],
    dates: frozenset[int],
    limits: Limits,
) -> Iterator[list[Cell]]:
    count = letters = 0
    for row in rows:
        cells: list[Cell] = []
        count += len(row)
        if count > limits.cells:
            raise BrokerFileError(FileProblem.TOO_LONG)
        for cell in row.iter(f"{_MAIN}c"):
            # Excel n'écrit pas les cellules vides : leur place vient de la référence.
            index = _column(cell.get("r", ""), len(cells))
            if index >= _MOST_COLUMNS:
                break
            cells.extend("" for _ in range(index - len(cells)))
            cells.append(_cell(cell, texts, dates))
        letters += sum(len(cell) for cell in cells if isinstance(cell, str))
        if letters > limits.opened_bytes:
            raise BrokerFileError(FileProblem.TOO_BIG)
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
        place = int(value or -1)
        return texts[place] if 0 <= place < len(texts) else ""
    if kind != "n" or not value:
        return value
    number = float(value)
    if int(cell.get("s", "0")) in dates and 0 < number < 100_000:
        return _EXCEL_START + timedelta(days=int(number))
    return number
