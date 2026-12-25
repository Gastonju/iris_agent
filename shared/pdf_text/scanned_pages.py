"""Lit les pages scannées d'un PDF : des photos de pages, sans texte à copier.

Windows : son propre lecteur de texte imprimé, sur l'ordinateur et sans Internet.
Linux et macOS : pas encore implémenté.
"""

from __future__ import annotations

import logging
import platform
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from typing import Any, Protocol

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


class PictureReader(Protocol):
    """Lit le texte imprimé sur une image (Strategy, une implémentation par OS)."""

    def read(self, picture: QImage) -> str:
        """Texte d'une image en niveaux de gris, ligne par ligne. Bloquant."""
        ...


class _WindowsPictureReader:
    """À n'utiliser que depuis les fils de `read_scanned_pages` (règle COM)."""

    def __init__(self, language: Any) -> None:
        self._language = language

    def read(self, picture: QImage) -> str:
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
            return "\n".join(line.text for line in lines)
        except OSError as error:
            logger.warning("Page scannée non lue : %s.", error)
            return ""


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
) -> dict[int, str]:
    """Lit des pages comme des images. Bloquant : jamais sur le fil Qt.

    Args:
        document: PDF ouvert.
        pages: Pages à lire, la première est 0.
        cancelled: Arrête la lecture en cours de route.

    Returns:
        Le texte de chaque page lue, vide si rien n'y est écrit.
    """
    texts: dict[int, str] = {}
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
            pictures = [_picture_of(document, page) for page in group]
            texts.update(zip(group, pool.map(reader.read, pictures), strict=True))
    return texts


def _picture_of(document: QPdfDocument, page: int) -> QImage:
    size = document.pagePointSize(page)
    longest = max(size.width(), size.height(), 1)
    return drawn_page(document, page, min(_SCALE, _MAX_SIDE_PX / longest))


def _allow_blocking_calls() -> None:
    """Prépare un fil : Windows refuse d'y attendre une réponse sans ce réglage."""
    if platform.system() != "Windows":
        return
    from winrt.runtime import ApartmentType, init_apartment

    init_apartment(ApartmentType.MULTI_THREADED)
