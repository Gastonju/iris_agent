"""Schémas d'un PDF : les repérer sur l'ordinateur, puis faire expliquer les plus utiles.

Le PDF n'est ouvert que dans un petit programme à part (voir `pdf_program.py`).

À n'appeler qu'après avoir vérifié l'accord de l'utilisateur (`ConsentManager`).
"""

from __future__ import annotations

import base64
import hashlib
import logging
from collections.abc import Collection, Sequence
from functools import lru_cache, partial
from pathlib import Path
from threading import Event, Lock
from typing import Any

from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage

from shared.ai_models import MAX_PICTURES
from shared.figure_explainer import MAX_FIGURES, MAX_WAIT_S, explain_figures, with_note
from shared.figure_sheets import FigureDrawing, rooms
from shared.pdf_program import LONGEST_COURSE_S, PdfQuestion, ask_pdf_program
from shared.pdf_text.figures import Figure
from shared.pdf_text.pdf_file import PdfError, PdfProblem

logger = logging.getLogger(__name__)

# Pages où chercher les schémas d'un document entier : 4 secondes, 30 s'il est scanné.
_MAX_PAGES = 120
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
        # Le petit programme n'en est pas venu à bout : un fichier piégé le referait tomber.
        self._is_given_up = False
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
        with self._lock:
            if self._is_given_up:
                return
            try:
                new = self._new_pages(pages, cancelled)
                drawn = self._drawn(new, cancelled) if new else []
            except PdfError as error:
                self._is_given_up = not cancelled.is_set()
                logger.info("Schémas d'un PDF non repérés : %s.", error.problem)
                return
            if drawn:
                drawings, context = zip(*drawn, strict=True)
                self._explanations |= explain_figures(drawings, context, cancelled, patience_s)

    def added_to(self, texts: Sequence[str]) -> tuple[str, ...]:
        """Voir `Figures.added_to`."""
        return tuple(
            with_note(text, self._explanations.get(page, ""))
            for page, text in enumerate(texts, start=1)
        )

    def _usefulness(self, page: int) -> int:
        return self._figures[page].blank if page in self._figures else 0

    def _new_pages(self, pages: Collection[int] | None, cancelled: Event) -> list[int]:
        """Pages dont le schéma est à expliquer, `MAX_FIGURES` au plus, dans l'ordre."""
        wanted = range(1, _MAX_PAGES + 1) if pages is None else sorted(pages)
        self._search([page for page in wanted if page not in self._searched], cancelled)
        useful = sorted(wanted, key=self._usefulness, reverse=True)
        found = [page for page in useful if page in self._figures]
        if pages is None:
            found = found[:MAX_FIGURES]
        return sorted([page for page in found if page not in self._explanations][:MAX_FIGURES])

    def _search(self, pages: Sequence[int], cancelled: Event) -> None:
        if not pages:
            return
        self._figures |= ask_pdf_program(
            PdfQuestion.FIGURES,
            self._pdf,
            _figures_of_answer,
            longest_s=LONGEST_COURSE_S,
            cancelled=cancelled,
            pages=pages,
        )
        self._searched.update(pages)

    def _drawn(self, pages: Sequence[int], cancelled: Event) -> list[tuple[FigureDrawing, str]]:
        """Chaque schéma, dessiné à la taille qu'il aura, et le début du texte de sa page."""
        figures = [self._figures[page] for page in pages]
        places = rooms(len(pages), MAX_PICTURES)
        found = ask_pdf_program(
            PdfQuestion.DRAWINGS,
            self._pdf,
            _drawings_of_answer,
            longest_s=LONGEST_COURSE_S,
            cancelled=cancelled,
            figures=[
                [figure.page, figure.area.getRect(), [room.width(), room.height()]]
                for figure, room in zip(figures, places, strict=True)
            ],
        )
        return [
            (FigureDrawing(page, partial(_as_drawn, picture)), text)
            for page, (picture, text) in zip(pages, found, strict=True)
        ]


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


def _as_drawn(picture: QImage, _room: object) -> QImage:
    """Déjà à la taille de sa place : la retoucher la rendrait floue."""
    return picture


def _figures_of_answer(found: Any) -> dict[int, Figure]:
    return {
        int(page) + 1: Figure(int(page), QRectF(left, top, width, height), int(blank))
        for page, left, top, width, height, blank in found["figures"]
    }


def _drawings_of_answer(found: Any) -> list[tuple[QImage, str]]:
    drawings = [
        (QImage.fromData(base64.b64decode(png)), str(text)) for png, text in found["drawings"]
    ]
    if any(picture.isNull() for picture, _ in drawings):
        raise PdfError(PdfProblem.UNREADABLE)
    return drawings
