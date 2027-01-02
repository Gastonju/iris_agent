"""Lit un fichier PDF, page par page : 6 secondes pour 70 pages pleines de formules.

Jamais dans Iris, qu'un PDF piégé emporterait : passer par `read_pdf_safely` (`pdf_program.py`).
"""

from __future__ import annotations

import logging
import re
from enum import StrEnum
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtPdf import QPdfDocument

from shared.pdf_text.pdf_formulas import ordered_text
from shared.pdf_text.scanned_pages import read_scanned_pages

logger = logging.getLogger(__name__)

_LOCAL_DRIVE = re.compile(r"^/[A-Za-z]:/")
# Au-delà, c'est un livre entier : le lire prendrait des minutes.
_MAX_PAGES = 300
# En dessous, la page est une image, peut-être numérotée.
_MIN_PAGE_CHARS = 20
# Qt garde chaque image dessinée tant que le fichier est ouvert : 900 pages scannées, c'est 1 Go.
_SCANNED_AT_ONCE = 100
# Un scan porte parfois un petit texte sur chaque page, comme « Scanné avec… ».
_MAX_CAPTION_CHARS = 100
# L'image d'un titre redonne le titre, avec des fautes : elle doit en dire bien plus.
_MIN_GAIN = 2
# Tiret en fin de ligne, que Qt donne sous un numéro sans signe : « cross\ufffe\ncountry ».
_END_OF_LINE_HYPHEN = re.compile("[\x02\ufffe]\\s*")
_CONTROL_CHARS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\uffff]")


class PdfProblem(StrEnum):
    """Pourquoi un PDF ne donne pas son texte."""

    UNREADABLE = "unreadable"
    PROTECTED = "protected"
    SCANNED = "scanned"
    # Seulement par `pdf_program.py`.
    TOO_LONG = "too_long"
    NO_READER = "no_reader"


class PdfError(Exception):
    """Le PDF n'a pas pu être lu."""

    def __init__(self, problem: PdfProblem) -> None:
        """Garde la raison, jamais le nom ni le contenu du fichier."""
        super().__init__(problem.value)
        self.problem = problem


def load_pdf(document: QPdfDocument, pdf: Path | bytes) -> QPdfDocument.Error:
    """Ouvre un PDF, fichier ou contenu, dans `document`."""
    if isinstance(pdf, Path):
        return document.load(str(pdf))
    # Le document lit dedans tant qu'il est ouvert : il le garde.
    buffer = QBuffer(document)
    buffer.setData(pdf)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    document.load(buffer)
    return document.error()


def read_pdf(
    pdf: Path | bytes,
    *,
    with_formulas: bool = True,
    max_pages: int | None = _MAX_PAGES,
) -> tuple[str, ...]:
    """Lit le texte de chaque page, même scannée. Vide pour une page sans texte.

    Args:
        pdf: Fichier à lire, ou son contenu.
        with_formulas: Remet les formules dans l'ordre, ce qui prend presque tout le temps.
        max_pages: Pages lues au plus, `None` pour toutes.

    Raises:
        PdfError: Fichier absent, abîmé, protégé, ou sans aucun texte lisible.
    """
    document = _opened(pdf)
    count = document.pageCount()
    pages = [
        _clean(ordered_text(document, page) if with_formulas else document.getAllText(page).text())
        for page in range(count if max_pages is None else min(count, max_pages))
    ]
    is_scan = all(len(text) < _MAX_CAPTION_CHARS for text in pages)
    enough = _MAX_CAPTION_CHARS if is_scan else _MIN_PAGE_CHARS
    pictures = [page for page, text in enumerate(pages) if len(text) < enough]
    for start in range(0, len(pictures), _SCANNED_AT_ONCE):
        document.close()
        document = _opened(pdf)
        group = pictures[start : start + _SCANNED_AT_ONCE]
        for page, printed in read_scanned_pages(document, group).items():
            if len(printed.text) > _MIN_GAIN * len(pages[page]):
                pages[page] = _clean(printed.text)
    document.close()
    if all(len(page) < _MIN_PAGE_CHARS for page in pages):
        raise PdfError(PdfProblem.SCANNED)
    return tuple(pages)


def _opened(pdf: Path | bytes) -> QPdfDocument:
    document = QPdfDocument()
    error = load_pdf(document, pdf)
    if error is QPdfDocument.Error.IncorrectPassword:
        raise PdfError(PdfProblem.PROTECTED)
    if error is not QPdfDocument.Error.None_:
        logger.info("PDF illisible : %s.", error.name)
        raise PdfError(PdfProblem.UNREADABLE)
    return document


def local_pdf(address: str) -> Path | None:
    """Fichier désigné par une adresse `file:///C:/...` de navigateur.

    Returns:
        `None` pour un site, un dossier réseau, ou un fichier qui n'est pas un PDF.
    """
    parts = urlsplit(address)
    path = unquote(parts.path)
    if parts.scheme != "file" or parts.netloc or not _LOCAL_DRIVE.match(path):
        return None
    file = Path(path[1:])
    return file if file.suffix.lower() == ".pdf" and file.is_file() else None


def _clean(text: str) -> str:
    text = _END_OF_LINE_HYPHEN.sub("-", text.replace("\r\n", "\n").replace("\r", "\n"))
    return _CONTROL_CHARS.sub(" ", text).strip()
