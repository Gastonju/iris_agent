"""Schémas d'un PDF : les repérer sur l'ordinateur, puis faire expliquer les plus utiles.

À n'appeler qu'après avoir vérifié l'accord de l'utilisateur (`ConsentManager`).
"""

from __future__ import annotations

import hashlib
from collections.abc import Collection, Sequence
from contextlib import closing
from functools import lru_cache, partial
from pathlib import Path
from threading import Event, Lock

from PySide6.QtCore import QRectF, QSizeF
from PySide6.QtGui import QImage
from PySide6.QtPdf import QPdfDocument

from shared.figure_explainer import MAX_FIGURES, MAX_WAIT_S, explain_figures, with_note
from shared.figure_sheets import FigureDrawing
from shared.pdf_text.figures import Figure, find_figures
from shared.pdf_text.pdf_file import load_pdf

# Pages où chercher les schémas d'un document entier : 4 secondes, 30 s'il est scanné.
_MAX_PAGES = 120
# Agrandir une petite figure ne la rend pas plus lisible, et alourdit l'envoi.
_MAX_SCALE = 3.0
# Un PDF venu d'un site reste en mémoire.
_REMEMBERED_FILES = 3


class PdfFigures:
    """Schémas d'un PDF (voir `Figures`). Une figure déjà regardée ne repart jamais à l'IA."""

    def __init__(self, pdf: Path | bytes) -> None:
        """Retient le PDF, fichier ou contenu, sans l'ouvrir."""
        self._pdf = pdf
        self._searched: set[int] = set()
        self._figures: dict[int, Figure] = {}
        # Vide pour un décor.
        self._explanations: dict[int, str] = {}
        # Deux demandes sur le même fichier : la seconde profite de la première.
        self._lock = Lock()

    @property
    def pages(self) -> frozenset[int]:
        """Voir `Figures.pages`."""
        return frozenset(self._figures)

    @property
    def seen(self) -> frozenset[int]:
        """Voir `Figures.seen`."""
        return frozenset(self._explanations)

    def explain(
        self,
        pages: Collection[int] | None = None,
        *,
        cancelled: Event | None = None,
        patience_s: float = MAX_WAIT_S,
    ) -> None:
        """Voir `Figures.explain`, et `explain_figures` pour `patience_s`."""
        cancelled = cancelled or Event()
        with self._lock, closing(QPdfDocument()) as document:
            if load_pdf(document, self._pdf) is not QPdfDocument.Error.None_:
                return
            wanted = range(1, _MAX_PAGES + 1) if pages is None else sorted(pages)
            wanted = [page for page in wanted if 1 <= page <= document.pageCount()]
            self._search(document, wanted, cancelled)
            useful = sorted(wanted, key=self._usefulness, reverse=True)
            found = [page for page in useful if page in self._figures]
            if pages is None:
                found = found[:MAX_FIGURES]
            new = [page for page in found if page not in self._explanations][:MAX_FIGURES]
            if new and not cancelled.is_set():
                self._ask(document, sorted(new), cancelled, patience_s)

    def added_to(self, texts: Sequence[str]) -> tuple[str, ...]:
        """Voir `Figures.added_to`."""
        return tuple(
            with_note(text, self._explanations.get(page, ""))
            for page, text in enumerate(texts, start=1)
        )

    def _usefulness(self, page: int) -> int:
        return self._figures[page].blank if page in self._figures else 0

    def _search(self, document: QPdfDocument, pages: Sequence[int], cancelled: Event) -> None:
        new = [page - 1 for page in pages if page not in self._searched]
        figures = find_figures(document, new, cancelled)
        if not cancelled.is_set():
            self._searched.update(page + 1 for page in new)
            self._figures |= {figure.page + 1: figure for figure in figures}

    def _ask(
        self, document: QPdfDocument, pages: Sequence[int], cancelled: Event, patience_s: float
    ) -> None:
        drawings = [
            FigureDrawing(page, partial(_draw, document, self._figures[page])) for page in pages
        ]
        context = [document.getAllText(page - 1).text() for page in pages]
        self._explanations |= explain_figures(drawings, context, cancelled, patience_s)


def figures_of(pdf: Path | bytes) -> PdfFigures:
    """Schémas d'un PDF, retenus tant qu'Iris tourne et que le document ne change pas.

    Raises:
        OSError: Fichier disparu.
    """
    if isinstance(pdf, bytes):
        return _remembered(_Content(pdf))
    state = pdf.stat()
    return _remembered(pdf, state.st_mtime_ns, state.st_size)


class _Content:
    """Contenu d'un PDF, reconnu par son empreinte."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self._digest = hashlib.sha256(data).digest()

    def __hash__(self) -> int:
        return hash(self._digest)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, _Content) and self._digest == other._digest


@lru_cache(maxsize=_REMEMBERED_FILES)
def _remembered(pdf: Path | _Content, *state: int) -> PdfFigures:
    del state
    return PdfFigures(pdf.data if isinstance(pdf, _Content) else pdf)


def _draw(document: QPdfDocument, figure: Figure, room: QSizeF) -> QImage:
    area = figure.area
    scale = min(room.width() / area.width(), room.height() / area.height(), _MAX_SCALE)
    size = (document.pagePointSize(figure.page) * scale).toSize()
    crop = QRectF(area.topLeft() * scale, area.size() * scale).toRect()
    return document.render(figure.page, size).copy(crop)
