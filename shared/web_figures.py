"""Schémas d'une page web : trouver ses images, écarter les photos, faire expliquer le reste.

À n'appeler qu'après avoir vérifié l'accord de l'utilisateur (`ConsentManager`).
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Collection, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import lru_cache, partial
from threading import Event, Lock

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage

from shared.figure_explainer import MAX_FIGURES, explain_figures, figure_note, with_note
from shared.figure_sheets import FigureDrawing, drawn_in, readable_picture
from shared.web_address import split_address
from shared.web_file import web_file
from shared.web_images import MIN_HEIGHT_PX, MIN_WIDTH_PX, WebImage, images_of

logger = logging.getLogger(__name__)

_MAX_PAGE_BYTES = 5_000_000
_MAX_IMAGE_BYTES = 5_000_000
_MAX_IMAGES = 16
_DOWNLOADS_AT_ONCE = 4
_IMAGE_DEADLINE_S = 8.0
# Un schéma est dessiné sur un fond uni ; une photo n'a presque jamais deux points de la même
# couleur. Mesuré sur une centaine d'images : au moins 0,37 pour un schéma, 0,34 pour une photo.
_POINTS_ACROSS = 200
_SAME_GRAY = 2
_MIN_SCHEMA_PLAIN = 0.35
# Plus court, une légende se retrouve par hasard dans le texte.
_MIN_CAPTION_CHARS = 20
_REMEMBERED_PAGES = 3


@dataclass(frozen=True)
class _Picture:
    """Image reçue. `plain` : part de ses points qui ont la couleur du fond."""

    image: QImage = field(repr=False)
    caption: str = field(repr=False)
    plain: float


class WebFigures:
    """Images d'une page web (voir `Figures`), numérotées dans l'ordre de la page.

    Les photos ne comptent pas : les faire regarder userait les demandes de tous pour rien. Une
    question sur une image les fait quand même regarder.
    """

    def __init__(self, address: str) -> None:
        """Retient l'adresse, sans rien demander au site."""
        self._address = address
        self._pictures: dict[int, _Picture] | None = None
        # Vide pour un décor.
        self._explanations: dict[int, str] = {}
        self._lock = Lock()

    @property
    def pages(self) -> frozenset[int]:
        """Images qui ressemblent à un schéma, et celles déjà regardées."""
        pictures = self._pictures or {}
        return frozenset(n for n in pictures if self._is_schema(n)) | self.seen

    @property
    def seen(self) -> frozenset[int]:
        """Voir `Figures.seen`."""
        return frozenset(self._explanations)

    @property
    def is_missing(self) -> bool:
        """Vrai si le site n'a pas donné sa page, ou si rien ne lui a été demandé."""
        return self._pictures is None

    def explain(
        self, pages: Collection[int] | None = None, *, cancelled: Event | None = None
    ) -> None:
        """Voir `Figures.explain`. Une page web n'a pas de pages : toutes ses images comptent."""
        cancelled = cancelled or Event()
        if pages is not None and not pages:
            return
        with self._lock:
            if self._pictures is None:
                self._pictures = _pictures_of(self._address, cancelled)
            pictures = self._pictures or {}
            useful = sorted(pictures, key=lambda number: -pictures[number].plain)
            if pages is None:
                useful = [number for number in useful if self._is_schema(number)][:MAX_FIGURES]
            new = [number for number in useful if number not in self._explanations][:MAX_FIGURES]
            if new and not cancelled.is_set():
                self._ask(pictures, sorted(new), cancelled)

    def added_to(self, texts: Sequence[str]) -> tuple[str, ...]:
        """Écrit chaque explication après la légende de son image, sinon à la fin du texte."""
        if not texts:
            return ()
        *before, text = texts
        for number, explanation in sorted(self._explanations.items()):
            caption = (self._pictures or {})[number].caption
            text = _with_note_after(text, caption, explanation)
        return (*before, text)

    def _is_schema(self, number: int) -> bool:
        return self._pictures is not None and self._pictures[number].plain >= _MIN_SCHEMA_PLAIN

    def _ask(self, pictures: dict[int, _Picture], numbers: Sequence[int], cancelled: Event) -> None:
        drawings = [FigureDrawing(n, partial(drawn_in, pictures[n].image)) for n in numbers]
        context = [pictures[number].caption for number in numbers]
        self._explanations |= explain_figures(drawings, context, cancelled)


@lru_cache(maxsize=_REMEMBERED_PAGES)
def web_figures(address: str) -> WebFigures:
    """Images d'une page, retenues : résumer puis expliquer ne redemande rien."""
    return WebFigures(address)


def _pictures_of(address: str, cancelled: Event) -> dict[int, _Picture] | None:
    """Images de la page, `None` si le site ne la donne pas : une autre fois, peut-être."""
    page = web_file(address, _MAX_PAGE_BYTES, cancelled)
    # Renvoyé ailleurs, Iris verrait l'écran de connexion ou une demande de cookies.
    if page is None or _path_of(page.address) != _path_of(address):
        return None
    images = images_of(page.data.decode("utf-8", errors="replace"), page.address)[:_MAX_IMAGES]
    with ThreadPoolExecutor(_DOWNLOADS_AT_ONCE, "iris-web-images") as pool:
        pictures = list(pool.map(partial(_download, cancelled=cancelled), images))
    if cancelled.is_set():
        return None
    found = [picture for picture in pictures if picture is not None]
    logger.info("Page web : %d images sur %d reçues.", len(found), len(images))
    return dict(enumerate(found, start=1))


def _path_of(address: str) -> str:
    return split_address(address).path.rstrip("/")


def _download(image: WebImage, cancelled: Event) -> _Picture | None:
    file = web_file(image.address, _MAX_IMAGE_BYTES, cancelled, deadline_s=_IMAGE_DEADLINE_S)
    smallest = QSize(MIN_WIDTH_PX, MIN_HEIGHT_PX)
    decoded = None if file is None else readable_picture(file.data, smallest=smallest)
    return None if decoded is None else _Picture(decoded, image.caption, _plain_share(decoded))


def _plain_share(image: QImage) -> float:
    # Des points pris tels quels : les mélanger à leurs voisins cacherait le grain d'une photo.
    small = image.scaled(
        _POINTS_ACROSS,
        _POINTS_ACROSS,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.FastTransformation,
    ).convertToFormat(QImage.Format.Format_Grayscale8)
    pixels, stride = bytes(small.constBits()), small.bytesPerLine()
    grays = [pixels[y * stride + x] for y in range(small.height()) for x in range(small.width())]
    paper = Counter(grays).most_common(1)[0][0]
    return sum(abs(gray - paper) <= _SAME_GRAY for gray in grays) / len(grays)


def _with_note_after(text: str, caption: str, explanation: str) -> str:
    place = text.find(caption) if len(caption) >= _MIN_CAPTION_CHARS else -1
    if place < 0 or not explanation or figure_note(explanation) in text:
        return with_note(text, explanation)
    end = place + len(caption)
    return f"{text[:end]}\n{figure_note(explanation)}\n{text[end:].lstrip()}"
