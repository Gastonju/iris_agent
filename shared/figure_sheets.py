"""Range des figures sur quelques images, chacune sous le numéro de sa page.

L'IA lit trois images par demande, et chacune lui coûte autant quelle que soit sa taille. À deux
figures par image elle les lit bien ; à six, elle confond les légendes et invente des chiffres.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, QSizeF, Qt
from PySide6.QtGui import QFont, QImage, QImageWriter, QPainter

FIGURES_PER_SHEET = 2

# Au-delà, le modèle réduit l'image avant de la lire.
MAX_WIDTH_PX, MAX_HEIGHT_PX = 1100, 1300
_LABEL_PX = 34
_LABEL_FONT_PX = 24
# Le relais d'Iris n'accepte pas une demande trop lourde (voir `relay/worker.mjs`).
_MAX_JPEG_BYTES = 150_000
_QUALITIES = (80, 65, 50, 35, 20)


@dataclass(frozen=True)
class FigureDrawing:
    """Une figure à montrer à l'IA. `draw` la dessine dans la place donnée, en pixels."""

    page: int
    draw: Callable[[QSizeF], QImage] = field(repr=False)


@dataclass(frozen=True)
class FigureSheet:
    """Image JPEG d'une ou deux figures, et leurs pages."""

    pages: tuple[int, ...]
    jpeg: bytes = field(repr=False)


def draw_sheets(figures: Sequence[FigureDrawing], max_sheets: int) -> list[FigureSheet]:
    """Dessine les figures, dans l'ordre, une par image si c'est possible.

    Bloquant : jamais sur le fil Qt.

    Args:
        figures: Figures, au plus `max_sheets * FIGURES_PER_SHEET`.
        max_sheets: Nombre d'images au plus.
    """
    count = max(1, math.ceil(len(figures) / max_sheets))
    groups = (figures[start : start + count] for start in range(0, len(figures), count))
    return [_sheet(group) for group in groups]


def fitted(image: QImage) -> QImage:
    """Réduit une image trop grande pour l'IA. Une petite reste telle quelle."""
    if image.width() <= MAX_WIDTH_PX and image.height() <= MAX_HEIGHT_PX:
        return image
    return image.scaled(
        MAX_WIDTH_PX,
        MAX_HEIGHT_PX,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


def light_jpeg(image: QImage) -> bytes:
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


def _sheet(figures: Sequence[FigureDrawing]) -> FigureSheet:
    room = QSizeF(MAX_WIDTH_PX, MAX_HEIGHT_PX / len(figures) - _LABEL_PX)
    pictures = [figure.draw(room) for figure in figures]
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
        painter.drawText(label, Qt.AlignmentFlag.AlignVCenter, f"Page {figure.page}")
        painter.drawImage(0, top + _LABEL_PX, picture)
        top += _LABEL_PX + picture.height()
    painter.end()
    return FigureSheet(tuple(figure.page for figure in figures), light_jpeg(sheet))
