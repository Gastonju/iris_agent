"""Dessine les figures d'un PDF sur quelques images, chacune sous le numéro de sa page.

L'IA lit trois images par demande, et chacune lui coûte autant quelle que soit sa taille. À deux
figures par image elle les lit bien ; à six, elle confond les légendes et invente des chiffres.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, QSizeF, Qt
from PySide6.QtGui import QFont, QImage, QImageWriter, QPainter
from PySide6.QtPdf import QPdfDocument

from shared.pdf_text.figures import Figure

FIGURES_PER_SHEET = 2

# Au-delà, le modèle réduit l'image avant de la lire.
_WIDTH_PX, _HEIGHT_PX = 1100, 1300
_LABEL_PX = 34
_LABEL_FONT_PX = 24
# Agrandir une petite figure ne la rend pas plus lisible, et alourdit l'envoi.
_MAX_SCALE = 3.0
# Le relais d'Iris n'accepte pas une demande trop lourde (voir `relay/worker.mjs`).
_MAX_JPEG_BYTES = 150_000
_QUALITIES = (80, 65, 50, 35, 20)


@dataclass(frozen=True)
class FigureSheet:
    """Image JPEG d'une ou deux figures. `pages` : leurs pages, la première est 0."""

    pages: tuple[int, ...]
    jpeg: bytes = field(repr=False)


def draw_sheets(
    document: QPdfDocument, figures: Sequence[Figure], max_sheets: int
) -> list[FigureSheet]:
    """Dessine les figures, dans l'ordre, une par image si c'est possible.

    Bloquant : jamais sur le fil Qt.

    Args:
        document: PDF ouvert.
        figures: Figures, au plus `max_sheets * FIGURES_PER_SHEET`.
        max_sheets: Nombre d'images au plus.
    """
    count = max(1, math.ceil(len(figures) / max_sheets))
    groups = (figures[start : start + count] for start in range(0, len(figures), count))
    return [_sheet(document, group) for group in groups]


def _sheet(document: QPdfDocument, figures: Sequence[Figure]) -> FigureSheet:
    room = QSizeF(_WIDTH_PX, _HEIGHT_PX / len(figures) - _LABEL_PX)
    pictures = [_picture_of(document, figure, room) for figure in figures]
    width = max(picture.width() for picture in pictures)
    height = sum(picture.height() + _LABEL_PX for picture in pictures)
    sheet = QImage(width, height, QImage.Format.Format_RGB32)
    sheet.fill(Qt.GlobalColor.white)
    painter = QPainter(sheet)
    font = QFont("Arial")
    font.setPixelSize(_LABEL_FONT_PX)
    font.setBold(True)
    painter.setFont(font)
    top = 0
    for figure, picture in zip(figures, pictures, strict=True):
        label = QRectF(0, top, width, _LABEL_PX)
        painter.drawText(label, Qt.AlignmentFlag.AlignVCenter, f"Page {figure.page + 1}")
        painter.drawImage(0, top + _LABEL_PX, picture)
        top += _LABEL_PX + picture.height()
    painter.end()
    return FigureSheet(tuple(figure.page for figure in figures), _jpeg(sheet))


def _picture_of(document: QPdfDocument, figure: Figure, room: QSizeF) -> QImage:
    area = figure.area
    scale = min(room.width() / area.width(), room.height() / area.height(), _MAX_SCALE)
    size = (document.pagePointSize(figure.page) * scale).toSize()
    crop = QRectF(area.topLeft() * scale, area.size() * scale).toRect()
    return document.render(figure.page, size).copy(crop)


def _jpeg(image: QImage) -> bytes:
    """Compresse une image, de plus en plus fort jusqu'à ce qu'elle soit assez légère."""
    data = b""
    for quality in _QUALITIES:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        writer = QImageWriter(buffer, QByteArray(b"jpeg"))
        writer.setQuality(quality)
        writer.write(image)
        data = bytes(buffer.data().data())
        if len(data) <= _MAX_JPEG_BYTES:
            break
    return data
