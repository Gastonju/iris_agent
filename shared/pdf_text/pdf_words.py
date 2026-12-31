"""Les mots d'un PDF et leur place sur la page.

Bloquant (environ un tiers de seconde par page) : jamais sur le fil Qt.
"""

from __future__ import annotations

import re
import time
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from PySide6.QtPdf import QPdfDocument, QPdfSearchModel

from shared.pdf_text.page_drawing import drawn_page
from shared.pdf_text.pdf_file import PdfError, PdfProblem, load_pdf

# Un signe invisible remplace le tiret d'un mot coupé en bout de ligne : sans lui, « SUPER- » serait
# collé à la date de la ligne d'en dessous.
_WORD = re.compile("[^\\s\x00-\x1f\ufffe\uffff]+")
# Des banques rangent « € » à la place qu'il a dans leur alphabet, où Qt lit un signe oublié.
_EURO = ("\u00a4", "€")
# En signes : environ 350 opérations sur une seule page, qui se lisent en quatre secondes. Une page
# dessinée exprès pour occuper Iris en aurait des millions.
_LONGEST_PAGE = 15_000
# En hauteurs de ligne : entre deux lettres d'un même mot, le vide est plus petit.
_LETTER_GAP = 0.35
# Qt garde le verrou de Python pendant qu'il cherche : sans pause, la fenêtre d'Iris se figerait.
_PAUSE = 0.001
# En dessous, la page est vide, ou c'est une image, peut-être numérotée.
_FEWEST_SIGNS = 20
# Part d'une page qui n'a pas la couleur du fond : un numéro ou un filet en couvrent moins.
_SOMETHING_TO_SEE = 0.01
# Pixels par point : assez pour voir s'il y a quelque chose, pas pour le lire.
_SMALL = 0.5
_LONGEST_SIDE = 1_000

# Gauche, haut, droite et bas, en points.
_Box = tuple[float, float, float, float]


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
        TooManyPagesError: Il a plus de `max_pages` pages, ou une page démesurée.
    """
    document = QPdfDocument()
    error = load_pdf(document, path)
    if error is QPdfDocument.Error.IncorrectPassword:
        raise PdfError(PdfProblem.PROTECTED)
    if error is not QPdfDocument.Error.None_:
        raise PdfError(PdfProblem.UNREADABLE)
    if document.pageCount() > max_pages:
        raise TooManyPagesError
    texts = []
    for page in range(document.pageCount()):
        texts.append(_text(document, page))
        # Dès la première : soixante pages pareilles prendraient des minutes.
        if len(texts[-1]) > _LONGEST_PAGE:
            raise TooManyPagesError
    pages = [_words(text, _places(document, page, text)) for page, text in enumerate(texts)]
    document.close()
    if not any(pages):
        raise PdfError(PdfProblem.SCANNED)
    return pages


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
        if len("".join(_text(document, page).split())) < _FEWEST_SIGNS
        and _shows_something(document, page)
    )
    document.close()
    return found


def _shows_something(document: QPdfDocument, page: int) -> bool:
    size = document.pagePointSize(page)
    # Une page peut se dire large de plusieurs kilomètres : son image remplirait la mémoire.
    scale = min(_SMALL, _LONGEST_SIDE / max(size.width(), size.height(), 1))
    image = drawn_page(document, page, scale)
    width, stride, pixels = image.width(), image.bytesPerLine(), bytes(image.constBits())
    shades: Counter[int] = Counter()
    for y in range(image.height()):
        shades.update(pixels[y * stride : y * stride + width])
    background = max(shades.values())
    return shades.total() - background > _SOMETHING_TO_SEE * shades.total()


def _text(document: QPdfDocument, page: int) -> str:
    text = document.getAllText(page).text()
    time.sleep(_PAUSE)
    return text


def _places(document: QPdfDocument, page: int, text: str) -> dict[int, _Box]:
    """Place de chaque signe de la page, d'après son rang dans le texte.

    Qt relit la page entière à chaque question. Avec une question par mot, une page quatre fois plus
    dense prendrait seize fois plus de temps : il y en a une par sorte de signe, soixante environ.
    """
    ranks: defaultdict[str, list[int]] = defaultdict(list)
    for rank, sign in enumerate(text):
        if not sign.isspace():
            # La recherche ne distingue pas les majuscules. « İ » en minuscule compte deux signes.
            small = sign.lower()
            ranks[small if len(small) == 1 else sign].append(rank)
    search = QPdfSearchModel()
    search.setDocument(document)
    places: dict[int, _Box] = {}
    for sign, own in ranks.items():
        search.setSearchString(sign)
        found = [link.rectangles() for link in search.resultsOnPage(page)]
        time.sleep(_PAUSE)
        if len(found) != len(own):
            continue
        for rank, boxes in zip(own, found, strict=True):
            if boxes:
                box = boxes[0]
                places[rank] = (box.left(), box.top(), box.right(), box.bottom())
    return places


def _words(text: str, places: Mapping[int, _Box]) -> list[Word]:
    found = list(_WORD.finditer(text))
    # Des PDF dessinent leurs lettres une par une : Qt en fait alors, parfois, autant de mots.
    is_spelled = 2 * sum(len(one[0]) == 1 for one in found) > len(found)
    words: list[Word] = []
    for one in found:
        boxes = [places[rank] for rank in range(*one.span()) if rank in places]
        if boxes:
            lefts, tops, rights, bottoms = zip(*boxes, strict=True)
            word = Word(one[0].replace(*_EURO), min(lefts), min(tops), max(rights), max(bottoms))
            if is_spelled and words and _touch(words[-1], word):
                word = _joined(words.pop(), word)
            words.append(word)
        elif words:
            # Aucun de ses signes n'a de place : il reste avec le mot d'avant.
            words[-1] = replace(words[-1], text=f"{words[-1].text} {one[0]}")
    return words


def _touch(word: Word, following: Word) -> bool:
    height = max(word.height, following.height)
    is_same_line = word.top < following.bottom and following.top < word.bottom
    return is_same_line and -height < following.left - word.right < _LETTER_GAP * height


def _joined(word: Word, following: Word) -> Word:
    return Word(
        word.text + following.text,
        word.left,
        min(word.top, following.top),
        max(word.right, following.right),
        max(word.bottom, following.bottom),
    )
