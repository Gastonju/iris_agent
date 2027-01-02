"""Ce que le petit programme `iris_pdf.py` répond aux questions de `pdf_program.py`.

C'est le seul endroit où Iris ouvre un PDF. Tout ce qui peut grandir sans fin
y est borné avant de revenir à Iris.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, QSizeF
from PySide6.QtGui import QImage, QImageWriter
from PySide6.QtPdf import QPdfDocument

from shared.pdf_program import PdfQuestion
from shared.pdf_text.figures import draw_figure, find_figures
from shared.pdf_text.pdf_file import PdfError, PdfProblem, load_pdf, read_pdf
from shared.pdf_text.pdf_formulas import ordered_passage
from shared.pdf_text.pdf_table import read_pdf_table
from shared.pdf_text.pdf_words import pages_without_words

_MOST_STATEMENT_PAGES = 60
_MOST_STATEMENT_SIGNS = 1_000_000
# Autant que dans un classeur (`table_file.py`).
_MOST_CELLS = 1_000_000
# Un livre de mille pages bien remplies en a trois fois moins.
_MOST_SIGNS = 10_000_000
# De quoi savoir de quoi parle une page.
_MOST_CONTEXT_SIGNS = 500

_Answer = Callable[[Path | bytes, Mapping[str, Any]], dict[str, object]]


def answer(question: bytes) -> bytes:
    """Répond à une question : une ligne de JSON, puis le PDF s'il n'est pas dans un fichier."""
    header, _, content = question.partition(b"\n")
    asked = json.loads(header)
    pdf = content if asked["path"] is None else Path(asked["path"])
    try:
        reply = _ANSWERS[PdfQuestion(asked["question"])](pdf, asked)
    except PdfError as error:
        reply = {"problem": error.problem}
    return json.dumps(reply).encode()


def _statement(_pdf: Path | bytes, asked: Mapping[str, Any]) -> dict[str, object]:
    # Toujours un fichier.
    path, unread = Path(asked["path"]), tuple[int, ...]()
    if asked["today"] is None:
        pages = read_pdf(path, with_formulas=False, max_pages=_MOST_STATEMENT_PAGES + 1)
        if len(pages) > _MOST_STATEMENT_PAGES:
            raise PdfError(PdfProblem.TOO_LONG)
        _check_length(pages, _MOST_STATEMENT_SIGNS)
        rows = [[line] for page in pages for line in page.splitlines() if line.strip()]
    else:
        today = date.fromisoformat(asked["today"])
        rows = read_pdf_table(path, today, _MOST_STATEMENT_PAGES)
        unread = pages_without_words(path)
    if sum(map(len, rows)) > _MOST_CELLS:
        raise PdfError(PdfProblem.TOO_LONG)
    return {"rows": rows, "unread_pages": unread}


def _text(pdf: Path | bytes, asked: Mapping[str, Any]) -> dict[str, object]:
    if asked["every_page"]:
        pages = read_pdf(pdf, with_formulas=asked["with_formulas"], max_pages=None)
    else:
        pages = read_pdf(pdf, with_formulas=asked["with_formulas"])
    _check_length(pages, _MOST_SIGNS)
    return {"pages": pages}


def _figures(pdf: Path | bytes, asked: Mapping[str, Any]) -> dict[str, object]:
    with _opened(pdf) as document:
        pages = [page - 1 for page in asked["pages"] if 1 <= page <= document.pageCount()]
        found = find_figures(document, pages)
    return {"figures": [[each.page, *_sides(each.area), each.blank] for each in found]}


def _drawings(pdf: Path | bytes, asked: Mapping[str, Any]) -> dict[str, object]:
    drawings = []
    with _opened(pdf) as document:
        for page, area, room in asked["figures"]:
            picture = draw_figure(document, page, QRectF(*area), QSizeF(*room))
            text = " ".join(document.getAllText(page).text().split())
            drawings.append([_png(picture), text[:_MOST_CONTEXT_SIGNS]])
    return {"drawings": drawings}


def _passage(pdf: Path | bytes, asked: Mapping[str, Any]) -> dict[str, object]:
    with _opened(pdf) as document:
        return {"text": ordered_passage(document, asked["passage"])}


_ANSWERS: Mapping[PdfQuestion, _Answer] = {
    PdfQuestion.STATEMENT: _statement,
    PdfQuestion.TEXT: _text,
    PdfQuestion.FIGURES: _figures,
    PdfQuestion.DRAWINGS: _drawings,
    PdfQuestion.PASSAGE: _passage,
}


def _check_length(pages: tuple[str, ...], most_signs: int) -> None:
    if sum(map(len, pages)) > most_signs:
        raise PdfError(PdfProblem.TOO_LONG)


def _sides(area: QRectF) -> tuple[float, float, float, float]:
    return area.x(), area.y(), area.width(), area.height()


@contextmanager
def _opened(pdf: Path | bytes) -> Iterator[QPdfDocument]:
    document = QPdfDocument()
    if load_pdf(document, pdf) is not QPdfDocument.Error.None_:
        raise PdfError(PdfProblem.UNREADABLE)
    try:
        yield document
    finally:
        document.close()


def _png(picture: QImage) -> str:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    QImageWriter(buffer, QByteArray(b"png")).write(picture)
    return base64.b64encode(buffer.data().data()).decode()
