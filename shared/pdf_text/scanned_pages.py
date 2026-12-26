"""Lit le texte d'images : pages scannées d'un PDF, photos d'un cours.

Windows : son propre lecteur de texte imprimé, sur l'ordinateur et sans Internet.
Linux et macOS : pas encore implémenté.
"""

from __future__ import annotations

import logging
import platform
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from threading import Event
from typing import Any, Protocol

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage
from PySide6.QtPdf import QPdfDocument

from shared.pdf_text.page_drawing import drawn_page

logger = logging.getLogger(__name__)

# Pixels par point, environ 200 par pouce : au-delà, la lecture n'est pas meilleure.
_SCALE = 2.8
# Une photo collée dans un PDF fait parfois une page de plusieurs mètres.
_MAX_SIDE_PX = 4000
# Pages lues en même temps : quatre fois plus vite qu'une par une.
_AT_ONCE = 4


@dataclass(frozen=True)
class PrintedText:
    """Texte lu sur une image, ligne par ligne, et la place de chaque mot."""

    text: str = field(default="", repr=False)
    areas: tuple[QRectF, ...] = ()


class PictureReader(Protocol):
    """Lit le texte imprimé sur une image (Strategy, une implémentation par OS)."""

    def read(self, picture: QImage) -> PrintedText:
        """Texte d'une image en niveaux de gris, ses places en pixels. Bloquant."""
        ...


class _WindowsPictureReader:
    """À n'utiliser que depuis les fils de ce fichier (voir `_allow_blocking_calls`)."""

    def __init__(self, language: Any) -> None:
        self._language = language

    def read(self, picture: QImage) -> PrintedText:
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter

        try:
            writer = DataWriter()
            writer.write_bytes(bytes(picture.constBits()))
            # Qt complète chaque ligne de pixels : ces pixels blancs en plus ne gênent pas.
            bitmap = SoftwareBitmap.create_copy_from_buffer(
                writer.detach_buffer(),
                BitmapPixelFormat.GRAY8,
                picture.bytesPerLine(),
                picture.height(),
            )
            # Un moteur par page : le même refuse de lire deux images à la fois.
            engine = OcrEngine.try_create_from_language(self._language)
            lines = engine.recognize_async(bitmap).get().lines
            boxes = [word.bounding_rect for line in lines for word in line.words]
            return PrintedText(
                "\n".join(line.text for line in lines),
                tuple(QRectF(box.x, box.y, box.width, box.height) for box in boxes),
            )
        except OSError as error:
            logger.warning("Page scannée non lue : %s.", error)
            return PrintedText()


def picture_reader() -> PictureReader | None:
    """Lecteur de cet ordinateur, `None` s'il n'en a pas."""
    if platform.system() != "Windows":
        return None
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine

    # Le français d'abord : il a toutes les lettres de l'anglais, qui n'a pas ses accents.
    engine = (
        OcrEngine.try_create_from_language(Language("fr-FR"))
        or OcrEngine.try_create_from_user_profile_languages()
    )
    return None if engine is None else _WindowsPictureReader(engine.recognizer_language)


def read_scanned_pages(
    document: QPdfDocument, pages: Sequence[int], cancelled: Event | None = None
) -> dict[int, PrintedText]:
    """Lit des pages comme des images. Bloquant : jamais sur le fil Qt.

    Args:
        document: PDF ouvert.
        pages: Pages à lire, la première est 0.
        cancelled: Arrête la lecture en cours de route.

    Returns:
        Le texte de chaque page lue, vide si rien n'y est écrit, et ses places en points.
    """
    texts: dict[int, PrintedText] = {}
    if not pages:
        return texts
    with ThreadPoolExecutor(_AT_ONCE, "scanned-pages", _allow_blocking_calls) as pool:
        reader = pool.submit(picture_reader).result()
        if reader is None:
            logger.info("Aucun lecteur de pages scannées sur cet ordinateur.")
            return texts
        # Par petits groupes : 300 pages dessinées d'avance rempliraient la mémoire.
        for start in range(0, len(pages), _AT_ONCE):
            if cancelled is not None and cancelled.is_set():
                break
            group = pages[start : start + _AT_ONCE]
            scales = [_scale_of(document, page) for page in group]
            pictures = [
                drawn_page(document, page, scale) for page, scale in zip(group, scales, strict=True)
            ]
            for page, scale, read in zip(
                group, scales, pool.map(reader.read, pictures), strict=True
            ):
                texts[page] = PrintedText(read.text, tuple(_in_points(read.areas, scale)))
    return texts


def read_pictures(pictures: Sequence[QImage]) -> list[str]:
    """Texte imprimé sur chaque image, vide s'il n'y en a pas. Bloquant : jamais sur le fil Qt."""
    if not pictures:
        return []
    grays = [picture.convertToFormat(QImage.Format.Format_Grayscale8) for picture in pictures]
    with ThreadPoolExecutor(_AT_ONCE, "pictures", _allow_blocking_calls) as pool:
        reader = pool.submit(picture_reader).result()
        if reader is None:
            return [""] * len(grays)
        return [read.text for read in pool.map(reader.read, grays)]


def _scale_of(document: QPdfDocument, page: int) -> float:
    size = document.pagePointSize(page)
    return min(_SCALE, _MAX_SIDE_PX / max(size.width(), size.height(), 1))


def _in_points(areas: Sequence[QRectF], scale: float) -> Iterator[QRectF]:
    for area in areas:
        yield QRectF(area.topLeft() / scale, area.size() / scale)


def _allow_blocking_calls() -> None:
    """Prépare un fil : Windows refuse d'y attendre une réponse sans ce réglage."""
    if platform.system() != "Windows":
        return
    from winrt.runtime import ApartmentType, init_apartment

    init_apartment(ApartmentType.MULTI_THREADED)
