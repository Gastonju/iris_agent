"""Range des figures sur quelques images, chacune sous le numéro de sa page.

L'IA lit trois images par demande, et chacune lui coûte autant quelle que soit sa taille. À deux
figures par image elle les lit bien ; à six, elle confond les légendes et invente des chiffres.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import TypeVar

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import QFont, QImage, QImageReader, QImageWriter, QPainter

FIGURES_PER_SHEET = 2

# Au-delà, le modèle réduit l'image avant de la lire.
MAX_WIDTH_PX, MAX_HEIGHT_PX = 1100, 1300
_LARGEST = QSizeF(MAX_WIDTH_PX, MAX_HEIGHT_PX)
_LABEL_PX = 34
_LABEL_FONT_PX = 24
# Le relais d'Iris n'accepte pas une demande trop lourde (voir `relay/worker.mjs`).
_MAX_JPEG_BYTES = 150_000
_QUALITIES = (80, 65, 50, 35, 20)
_MAX_IMAGE_PIXELS = 40_000_000
_IMAGE_FORMATS = frozenset({b"png", b"jpeg", b"webp", b"gif"})

_T = TypeVar("_T")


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
    return [_sheet(group) for group in _groups(figures, max_sheets)]


def rooms(count: int, max_sheets: int) -> list[QSizeF]:
    """Place que `draw_sheets` donnera à chaque figure : de quoi les dessiner d'avance."""
    groups = _groups(range(count), max_sheets)
    return [_room(len(group)) for group in groups for _ in group]


def readable_picture(
    data: bytes, *, smallest: QSize | None = None, room: QSizeF = _LARGEST
) -> QImage | None:
    """Lit une image venue d'ailleurs (page web, photo).

    Args:
        data: Contenu du fichier.
        smallest: Taille en dessous de laquelle l'image ne sert à rien.
        room: Taille au-delà de laquelle elle est réduite, celle que l'IA sait lire par défaut.

    Returns:
        L'image sur fond blanc, `None` si elle est trop petite, trop grande ou illisible.
    """
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    # Le contenu décide, pas le nom : un format rare serait lu par un code bien moins éprouvé.
    kind = bytes(QImageReader.imageFormat(buffer).data())
    if kind not in _IMAGE_FORMATS:
        return None
    reader = QImageReader(buffer, QByteArray(kind))
    reader.setAutoTransform(True)
    size = reader.size()
    if smallest and (size.width() < smallest.width() or size.height() < smallest.height()):
        return None
    if size.width() * size.height() > _MAX_IMAGE_PIXELS:
        return None
    image = reader.read()
    if image.isNull():
        return None
    image = drawn_in(image, room)
    paper = QImage(image.size(), QImage.Format.Format_RGB32)
    paper.fill(Qt.GlobalColor.white)
    painter = QPainter(paper)
    painter.drawImage(0, 0, image)
    painter.end()
    return paper


def drawn_in(image: QImage, room: QSizeF) -> QImage:
    """Réduit une image pour qu'elle tienne dans la place donnée (voir `FigureDrawing`)."""
    if image.width() <= room.width() and image.height() <= room.height():
        return image
    return image.scaled(
        room.toSize(),
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


def fitted(image: QImage) -> QImage:
    """Réduit une image trop grande pour l'IA. Une petite reste telle quelle."""
    return drawn_in(image, _LARGEST)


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


def _groups(figures: Sequence[_T], max_sheets: int) -> list[Sequence[_T]]:
    """Les figures de chaque image."""
    count = max(1, math.ceil(len(figures) / max_sheets))
    return [figures[start : start + count] for start in range(0, len(figures), count)]


def _room(count: int) -> QSizeF:
    """Place de chaque figure sur une image qui en porte `count`."""
    return QSizeF(MAX_WIDTH_PX, MAX_HEIGHT_PX / count - _LABEL_PX)


def _sheet(figures: Sequence[FigureDrawing]) -> FigureSheet:
    room = _room(len(figures))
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
