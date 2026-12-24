"""Lit un fichier PDF, page par page.

Bloquant (6 secondes pour 70 pages pleines de formules) : jamais sur le fil Qt.
"""

from __future__ import annotations

import logging
import re
from enum import StrEnum
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PySide6.QtPdf import QPdfDocument

from shared.pdf_text.pdf_formulas import ordered_text

logger = logging.getLogger(__name__)

_LOCAL_DRIVE = re.compile(r"^/[A-Za-z]:/")
# Au-delà, c'est un livre entier : le lire prendrait des minutes.
_MAX_PAGES = 300
# Sans une seule page au-dessus de ce nombre de caractères, c'est un scan.
_MIN_PAGE_CHARS = 20
# Tiret en fin de ligne, que Qt donne sous un numéro sans signe : « cross\ufffe\ncountry ».
_END_OF_LINE_HYPHEN = re.compile("[\x02\ufffe]\\s*")
_CONTROL_CHARS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\uffff]")


class PdfProblem(StrEnum):
    """Pourquoi un PDF ne donne pas son texte."""

    UNREADABLE = "unreadable"
    PROTECTED = "protected"
    SCANNED = "scanned"


class PdfError(Exception):
    """Le PDF n'a pas pu être lu."""

    def __init__(self, problem: PdfProblem) -> None:
        """Garde la raison, jamais le nom ni le contenu du fichier."""
        super().__init__(problem.value)
        self.problem = problem


def read_pdf(path: Path, *, with_formulas: bool = True) -> tuple[str, ...]:
    """Lit le texte de chaque page. Vide pour une image.

    Args:
        path: Fichier à lire.
        with_formulas: Remet les formules dans l'ordre, ce qui prend presque tout le temps.

    Raises:
        PdfError: Fichier absent, abîmé, protégé, ou fait seulement d'images.
    """
    document = QPdfDocument()
    error = document.load(str(path))
    if error is QPdfDocument.Error.IncorrectPassword:
        raise PdfError(PdfProblem.PROTECTED)
    if error is not QPdfDocument.Error.None_:
        logger.info("PDF illisible : %s.", error.name)
        raise PdfError(PdfProblem.UNREADABLE)
    count = min(document.pageCount(), _MAX_PAGES)
    pages = tuple(
        _clean(ordered_text(document, page) if with_formulas else document.getAllText(page).text())
        for page in range(count)
    )
    document.close()
    if all(len(page) < _MIN_PAGE_CHARS for page in pages):
        raise PdfError(PdfProblem.SCANNED)
    return pages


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
