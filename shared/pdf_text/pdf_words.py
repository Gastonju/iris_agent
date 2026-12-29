"""Les mots d'un PDF et leur place sur la page.

Bloquant (environ une demi-seconde par page) : jamais sur le fil Qt.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtPdf import QPdfDocument

from shared.pdf_text.page_drawing import drawn_page
from shared.pdf_text.pdf_file import PdfError, PdfProblem, load_pdf

_LINE = re.compile(r"[^\r\n]+")
_WORD = re.compile(r"\S+")
_HIDDEN = re.compile("[\x00-\x1f\ufffe\uffff]")
# Le texte d'une page saute des signes que les positions comptent quand même.
_MAX_SHIFT = 60
# En dessous, la page est vide, ou c'est une image, peut-être numérotée.
_FEWEST_SIGNS = 20
# Part d'une page qui n'a pas la couleur du fond : un numéro ou un filet en couvrent moins.
_SOMETHING_TO_SEE = 0.01
# Pixels par point : assez pour voir s'il y a quelque chose, pas pour le lire.
_SMALL = 0.5


class TooManyPagesError(Exception):
    """Le PDF est trop long pour être lu en entier : il ne l'est pas du tout."""


@dataclass(frozen=True)
class Word:
    """Un mot, ou plusieurs qui se touchent, à leur place sur la page, en points."""

    text: str = field(repr=False)
    left: float
    top: float
    right: float
    bottom: float

    @property
    def middle(self) -> float:
        """Milieu, de haut en bas."""
        return (self.top + self.bottom) / 2

    @property
    def height(self) -> float:
        """Hauteur du dessin."""
        return self.bottom - self.top


def read_words(path: Path, max_pages: int) -> list[list[Word]]:
    """Lit les mots de chaque page, dans l'ordre du fichier.

    Args:
        path: Le PDF.
        max_pages: Au-delà, le fichier est refusé en entier.

    Raises:
        PdfError: Fichier absent, abîmé, protégé, ou fait d'images : leurs mots n'ont pas de place.
        TooManyPagesError: Il a plus de `max_pages` pages.
    """
    document = QPdfDocument()
    error = load_pdf(document, path)
    if error is QPdfDocument.Error.IncorrectPassword:
        raise PdfError(PdfProblem.PROTECTED)
    if error is not QPdfDocument.Error.None_:
        raise PdfError(PdfProblem.UNREADABLE)
    if document.pageCount() > max_pages:
        raise TooManyPagesError
    pages = [
        [word for word in _words(document, page) if word.text]
        for page in range(document.pageCount())
    ]
    document.close()
    if not any(pages):
        raise PdfError(PdfProblem.SCANNED)
    return pages


def _words(document: QPdfDocument, page: int) -> Iterator[Word]:
    text, shift = document.getAllText(page).text(), 0
    for line in _LINE.finditer(text):
        found = _place(document, page, line[0], line.start(), shift)
        if found is None:
            continue
        whole, shift, pieces = found
        # Une phrase d'un seul tenant : inutile de chercher la place de chaque mot.
        if pieces == 1:
            yield whole
            continue
        for word in _WORD.finditer(line[0]):
            placed = _place(document, page, word[0], line.start() + word.start(), shift)
            if placed is not None:
                yield placed[0]


def _place(
    document: QPdfDocument, page: int, text: str, start: int, near: int
) -> tuple[Word, int, int] | None:
    """Place d'un passage, l'écart entre le texte et les positions, et en combien de morceaux."""
    for distance in range(_MAX_SHIFT):
        for shift in dict.fromkeys((near + distance, near - distance)):
            if start + shift < 0:
                continue
            found = document.getSelectionAtIndex(page, start + shift, len(text))
            if found.text() == text:
                box = found.boundingRectangle()
                clean = " ".join(_HIDDEN.sub(" ", text).split())
                word = Word(clean, box.left(), box.top(), box.right(), box.bottom())
                return word, shift, len(found.bounds())
    return None


def pages_without_words(path: Path) -> tuple[int, ...]:
    """Les pages où l'on voit quelque chose, mais dont aucun mot ne se lit : des images.

    Args:
        path: Le PDF.

    Returns:
        Leurs numéros, à partir de 1. Vide si le fichier ne s'ouvre pas.
    """
    document = QPdfDocument()
    if load_pdf(document, path) is not QPdfDocument.Error.None_:
        return ()
    found = tuple(
        page + 1
        for page in range(document.pageCount())
        if len("".join(document.getAllText(page).text().split())) < _FEWEST_SIGNS
        and _shows_something(document, page)
    )
    document.close()
    return found


def _shows_something(document: QPdfDocument, page: int) -> bool:
    image = drawn_page(document, page, _SMALL)
    width, stride, pixels = image.width(), image.bytesPerLine(), bytes(image.constBits())
    shades: Counter[int] = Counter()
    for y in range(image.height()):
        shades.update(pixels[y * stride : y * stride + width])
    background = max(shades.values())
    return shades.total() - background > _SOMETHING_TO_SEE * shades.total()
