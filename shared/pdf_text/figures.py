"""Repère les schémas, courbes et photos d'un PDF.

Tout se passe sur l'ordinateur : une figure est ce qui reste d'une page une fois son texte effacé.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtPdf import QPdfDocument

from shared.pdf_text.page_drawing import drawn_page
from shared.pdf_text.scanned_pages import read_scanned_pages

# La page est regardée par petites cases, en points : assez pour voir un schéma, et rapide.
_CELL_PT = 6
# Écart avec la couleur du papier à partir duquel une case n'est plus vide (sur 255).
_MIN_INK = 12
# Cases plus éloignées que cela : deux dessins différents.
_REACH = 2
# Plus petit, c'est une icône, un trait ou une formule.
_MIN_WIDTH_PT, _MIN_HEIGHT_PT = 80, 60
# Un cadre rempli d'autant de texte n'est pas un schéma : c'est un encadré ou un tableau.
_MAX_TEXT_SHARE = 0.45
# Un logo ou un bandeau revient, identique, sur la plupart des pages. Deux courbes peuvent avoir en
# commun leurs axes et une partie de leur tracé.
_MIN_PAGES_TO_COMPARE = 4
_MIN_REPEATED_SHARE = 0.95
# Le texte dépasse un peu de la place que le PDF lui donne.
_TEXT_MARGIN_PT = 1.5
# Autour d'un dessin : les noms des axes et la légende, qui ne doivent pas être coupés. Une ligne
# plus longue appartient au texte de la page.
_MARGIN_PT = 24
_MAX_LABEL_WIDTH_PT = 200
# Agrandir une petite figure ne la rend pas plus lisible, et alourdit l'envoi.
_MAX_SCALE = 3.0

_Cell = tuple[int, int]


@dataclass(frozen=True)
class Figure:
    """Ce qui est dessiné sur une page. `page` commence à 0, `area` est en points.

    `blank` est la place vide entre les traits : beaucoup dans un schéma ou une courbe, presque
    rien dans une photo. La plus grande valeur est donc le schéma le plus utile à regarder.
    """

    page: int
    area: QRectF
    blank: int


@dataclass(frozen=True)
class _PageCells:
    """Cases d'une page : celles qui sont dessinées, avec leur gris, et celles qui ont du texte."""

    ink: dict[_Cell, int]
    text: frozenset[_Cell]


def find_figures(document: QPdfDocument, pages: Sequence[int]) -> list[Figure]:
    """Cherche les pages qui portent un dessin. Bloquant : jamais sur le fil Qt.

    Args:
        document: PDF ouvert.
        pages: Pages où chercher, la première est 0.

    Returns:
        Une figure par page au plus, avec tous les dessins de cette page.
    """
    scans = [page for page in pages if not document.getAllText(page).text().strip()]
    printed = read_scanned_pages(document, scans)
    cells: dict[int, _PageCells] = {}
    for page in pages:
        words = printed[page].areas if page in printed else _text_areas(document, page)
        cells[page] = _look_at(drawn_page(document, page, 1), words)
    seen = Counter(drawn for found in cells.values() for drawn in found.ink.items())
    repeated = {
        drawn
        for drawn, times in seen.items()
        if len(cells) >= _MIN_PAGES_TO_COMPARE and times > len(cells) / 2
    }
    figures = []
    for page, found in cells.items():
        drawings = [
            (area, group)
            for group in _groups(found.ink)
            if (area := _drawing_area(group, found.text)) is not None
            and not _is_decoration(group, found, repeated)
        ]
        if drawings:
            areas = [area for area, _ in drawings]
            blank = sum(
                int(area.width() * area.height()) - len(group) * _CELL_PT**2
                for area, group in drawings
            )
            size = document.pagePointSize(page)
            figures.append(Figure(page, _around(areas, found.text, size), blank))
    return figures


def draw_figure(document: QPdfDocument, page: int, area: QRectF, room: QSizeF) -> QImage:
    """Dessine une figure aussi grande que la place donnée, en pixels, le permet.

    Args:
        document: PDF ouvert.
        page: Sa page, la première est 0.
        area: Sa place sur la page, en points (voir `Figure`).
        room: Place où la faire tenir.
    """
    scale = min(room.width() / area.width(), room.height() / area.height(), _MAX_SCALE)
    size = (document.pagePointSize(page) * scale).toSize()
    crop = QRectF(area.topLeft() * scale, area.size() * scale).toRect()
    return document.render(page, size).copy(crop)


def _is_decoration(group: list[_Cell], page: _PageCells, repeated: set[tuple[_Cell, int]]) -> bool:
    """Vrai pour un logo ou un bandeau, même si le titre écrit dessus change à chaque page."""
    drawn = [(cell, page.ink[cell]) for cell in group if cell not in page.text]
    return sum(cell in repeated for cell in drawn) >= _MIN_REPEATED_SHARE * len(drawn)


def _text_areas(document: QPdfDocument, page: int) -> list[QRectF]:
    return [polygon.boundingRect() for polygon in document.getAllText(page).bounds()]


def _look_at(image: QImage, words: Sequence[QRectF]) -> _PageCells:
    """Cases dessinées d'une page (1 pixel par point), son texte effacé."""
    size = QSize(max(1, image.width() // _CELL_PT), max(1, image.height() // _CELL_PT))
    paper = Counter(_values(image, size).values()).most_common(1)[0][0]
    margin = _TEXT_MARGIN_PT
    painter = QPainter(image)
    for word in words:
        painter.fillRect(
            word.adjusted(-margin, -margin, margin, margin), QColor(paper, paper, paper)
        )
    painter.end()
    values = _values(image, size)
    ink = {cell: value for cell, value in values.items() if abs(value - paper) > _MIN_INK}
    text = (
        (x, y)
        for word in words
        for x in range(int(word.left() // _CELL_PT), int(word.right() // _CELL_PT) + 1)
        for y in range(int(word.top() // _CELL_PT), int(word.bottom() // _CELL_PT) + 1)
    )
    return _PageCells(ink, frozenset(text))


def _values(image: QImage, size: QSize) -> dict[_Cell, int]:
    """Gris moyen de chaque case."""
    small = image.scaled(
        size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
    )
    pixels, stride = bytes(small.constBits()), small.bytesPerLine()
    return {
        (x, y): pixels[y * stride + x] for y in range(small.height()) for x in range(small.width())
    }


def _groups(cells: Iterable[_Cell]) -> list[list[_Cell]]:
    """Regroupe les cases voisines : un groupe par dessin."""
    left = set(cells)
    near = [(dx, dy) for dx in range(-_REACH, _REACH + 1) for dy in range(-_REACH, _REACH + 1)]
    groups = []
    while left:
        todo, group = [left.pop()], []
        while todo:
            x, y = todo.pop()
            group.append((x, y))
            for dx, dy in near:
                cell = (x + dx, y + dy)
                if cell in left:
                    left.remove(cell)
                    todo.append(cell)
        groups.append(group)
    return groups


def _drawing_area(group: list[_Cell], text: frozenset[_Cell]) -> QRectF | None:
    """Place d'un dessin en points, `None` pour une icône, un trait ou un cadre de texte."""
    columns, rows = [x for x, _ in group], [y for _, y in group]
    left, top, right, bottom = min(columns), min(rows), max(columns) + 1, max(rows) + 1
    width, height = right - left, bottom - top
    if width * _CELL_PT < _MIN_WIDTH_PT or height * _CELL_PT < _MIN_HEIGHT_PT:
        return None
    written = sum(left <= x < right and top <= y < bottom for x, y in text)
    if written > _MAX_TEXT_SHARE * width * height:
        return None
    return QRectF(*(side * _CELL_PT for side in (left, top, width, height)))


def _around(drawings: Sequence[QRectF], text: frozenset[_Cell], page_size: QSizeF) -> QRectF:
    """Cadre qui contient tous les dessins d'une page et leurs légendes."""
    margin, cell = _MARGIN_PT, _CELL_PT
    around = _united(drawings).adjusted(-margin, -margin, margin, margin)
    labels = [
        label.adjusted(-cell, -cell, cell, cell)
        for label in _lines(text)
        if label.width() <= _MAX_LABEL_WIDTH_PT and label.intersects(around)
    ]
    return _united([around, *labels]).intersected(QRectF(QPointF(0, 0), page_size))


def _lines(text: frozenset[_Cell]) -> Iterator[QRectF]:
    """Suites de cases de texte côte à côte : un PDF donne parfois la place de chaque lettre."""
    for x, y in text:
        if (x - 1, y) in text:
            continue
        end = x + 1
        while (end, y) in text:
            end += 1
        yield QRectF(x * _CELL_PT, y * _CELL_PT, (end - x) * _CELL_PT, _CELL_PT)


def _united(areas: Sequence[QRectF]) -> QRectF:
    united = areas[0]
    for area in areas[1:]:
        united = united.united(area)
    return united
