"""Traits dessinés sur une page de PDF : barres de fraction, « / », barre au-dessus d'une lettre.

Un PDF ne les donne pas dans son texte : il faut les voir sur l'image de la page.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cached_property

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage, QPainter
from PySide6.QtPdf import QPdfDocument

# Pixels par point. En dessous, un trait fin devient trop pâle.
_SCALE = 3
_MIN_BAR = 4
_MAX_BAR_THICKNESS = 2
_DARK = 160
_DARK_RUN_RE = re.compile(rb"[\x00-\x%02x]{%d,}" % (_DARK, _MIN_BAR * _SCALE), re.DOTALL)
# Une barre « / » glisse vers la gauche en descendant, le bord d'une lettre non (en pixels).
_MIN_SLASH_SLOPE = 3


@dataclass(frozen=True)
class Bar:
    """Trait horizontal, en points."""

    left: float
    right: float
    y: float

    def covers(self, other: Bar) -> bool:
        """L'autre trait tient dans la largeur de celui-ci."""
        return self.left <= other.left and other.right <= self.right


class PageDrawing:
    """Image d'une page, où chercher des traits. Positions en points, comme celles du texte."""

    def __init__(self, image: QImage) -> None:
        """Lit une image en niveaux de gris, à `_SCALE` pixels par point."""
        self._width, self._height = image.width(), image.height()
        self._stride = image.bytesPerLine()
        self._pixels = bytes(image.constBits())

    @classmethod
    def of(cls, document: QPdfDocument, page: int) -> PageDrawing:
        """Dessine une page, sur fond blanc."""
        return cls(drawn_page(document, page, _SCALE))

    @cached_property
    def bars(self) -> list[Bar]:
        """Traits horizontaux fins, du plus court au plus long."""
        bars = []
        started: dict[tuple[int, int], int] = {}
        for y in range(self._height + 1):
            runs = {match.span() for match in _DARK_RUN_RE.finditer(self._row(y))}
            for span in started.keys() - runs:
                top = started.pop(span)
                if y - top <= _MAX_BAR_THICKNESS * _SCALE:
                    left, right, middle = (value / _SCALE for value in (*span, (top + y) / 2))
                    bars.append(Bar(left, right, middle))
            for span in runs:
                started.setdefault(span, y)
        return sorted(bars, key=lambda bar: (bar.right - bar.left, bar.y, bar.left))

    def has_slash(self, left: float, right: float, top: float, bottom: float) -> bool:
        """Une barre « / » traverse cet espace de haut en bas."""
        first, last = round(left * _SCALE), round(right * _SCALE)
        rows = [
            self._row(y)[first:last] for y in range(round(top * _SCALE), round(bottom * _SCALE))
        ]
        # Le bord des lettres voisines dépasse parfois : leur place est arrondie au point.
        return _slides_left(rows) or _slides_left([row[_SCALE:-_SCALE] for row in rows])

    def _row(self, y: int) -> bytes:
        return self._pixels[y * self._stride : y * self._stride + self._width]


def drawn_page(document: QPdfDocument, page: int, scale: float) -> QImage:
    """Image d'une page en niveaux de gris, sur fond blanc, à `scale` pixels par point."""
    size = (document.pagePointSize(page) * scale).toSize().expandedTo(QSize(1, 1))
    image = QImage(size, QImage.Format.Format_Grayscale8)
    image.fill(255)
    painter = QPainter(image)
    painter.drawImage(0, 0, document.render(page, size))
    painter.end()
    return image


def _slides_left(rows: list[bytes]) -> bool:
    """Chaque rangée est noircie, de plus en plus à gauche."""
    middles = []
    for row in rows:
        dark = [x for x, pixel in enumerate(row) if pixel <= _DARK]
        if not dark:
            return False
        middles.append(sum(dark) / len(dark))
    return bool(middles) and middles[0] - middles[-1] >= _MIN_SLASH_SLOPE
