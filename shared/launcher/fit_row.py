"""Rangée d'éléments qui passe sur plusieurs lignes quand la fenêtre devient trop étroite."""

from __future__ import annotations

import math
from collections.abc import Sequence

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem


class FitRow(QLayout):
    """Côte à côte tant que tout tient, puis deux par deux, puis l'un sous l'autre."""

    def __init__(
        self, gap: int, stretches: Sequence[int] = (), line_gap: int | None = None
    ) -> None:
        """Prépare la rangée.

        Args:
            gap: Pixels entre deux éléments.
            stretches: Largeur de chacun par rapport aux autres, égales par défaut. Avec 0, un
                élément garde sa plus petite largeur.
            line_gap: Pixels entre deux lignes, les mêmes par défaut.
        """
        super().__init__()
        self._gap, self._stretches = gap, stretches
        self._line_gap = gap if line_gap is None else line_gap
        self._items: list[QLayoutItem] = []
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item: QLayoutItem) -> None:
        """Ajoute un élément à droite."""
        self._items.append(item)

    def count(self) -> int:
        """Nombre d'éléments."""
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        """L'élément de ce rang, `None` s'il n'y en a pas : c'est ainsi que Qt les parcourt."""
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        """Retire l'élément de ce rang."""
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        """Prend toute la largeur."""
        return Qt.Orientation.Horizontal

    def hasHeightForWidth(self) -> bool:
        """Sa hauteur dépend de sa largeur."""
        return True

    def heightForWidth(self, width: int) -> int:
        """Hauteur de toutes les lignes, pour cette largeur."""
        heights = [self._height(line) for line in self._lines(width)]
        return sum(heights) + self._line_gap * max(0, len(heights) - 1)

    def minimumSize(self) -> QSize:
        """Le plus étroit : tout l'un sous l'autre."""
        sizes = [item.minimumSize() for item in self._items]
        return QSize(
            max((size.width() for size in sizes), default=0),
            max((size.height() for size in sizes), default=0),
        )

    def sizeHint(self) -> QSize:
        """Tout sur une ligne."""
        sizes = [item.sizeHint() for item in self._items]
        gaps = self._gap * max(0, len(sizes) - 1)
        return QSize(
            sum(size.width() for size in sizes) + gaps,
            max((size.height() for size in sizes), default=0),
        )

    def setGeometry(self, rect: QRect) -> None:
        """Place chaque élément. Ceux d'une même ligne ont la même hauteur."""
        super().setGeometry(rect)
        lines = self._lines(rect.width())
        # La place en trop va à la dernière ligne : une carte seule remplit toute la hauteur.
        spare = max(0, rect.height() - self.heightForWidth(rect.width()))
        top = rect.top()
        for rank, line in enumerate(lines, start=1):
            height = self._height(line) + (spare if rank == len(lines) else 0)
            left = rect.left()
            for item, width in line:
                item.setGeometry(QRect(left, top, width, height))
                left += width + self._gap
            top += height + self._line_gap

    def _lines(self, width: int) -> list[list[tuple[QLayoutItem, int]]]:
        """Les éléments de chaque ligne, avec leur largeur."""
        count = len(self._items)
        for rows in range(1, count + 1):
            across = math.ceil(count / rows)
            ranks = [range(start, min(start + across, count)) for start in range(0, count, across)]
            lines = [self._widths(line, width) for line in ranks]
            if across == 1 or all(self._fits(line, width) for line in lines):
                return lines
        return []

    def _fits(self, line: Sequence[tuple[QLayoutItem, int]], width: int) -> bool:
        return sum(taken for _item, taken in line) + self._gap * (len(line) - 1) <= width

    def _widths(self, ranks: range, width: int) -> list[tuple[QLayoutItem, int]]:
        """Partage la largeur d'une ligne, sans descendre sous le minimum de chacun."""
        if len(ranks) == 1:
            return [(self._items[ranks[0]], width)]
        least = {rank: self._items[rank].minimumSize().width() for rank in ranks}
        wanted = {rank: self._stretches[rank] if self._stretches else 1 for rank in ranks}
        taken = {rank: least[rank] for rank in ranks if not wanted[rank]}
        while len(taken) < len(ranks):
            room = width - self._gap * (len(ranks) - 1) - sum(taken.values())
            free = [rank for rank in ranks if rank not in taken]
            total = sum(wanted[rank] for rank in free)
            shares = {rank: room * wanted[rank] // total for rank in free}
            tight = [rank for rank in free if shares[rank] < least[rank]]
            taken |= {rank: least[rank] for rank in tight} if tight else shares
        return [(self._items[rank], taken[rank]) for rank in ranks]

    def _height(self, line: Sequence[tuple[QLayoutItem, int]]) -> int:
        return max((_height_for(item, width) for item, width in line), default=0)


def _height_for(item: QLayoutItem, width: int) -> int:
    height = item.heightForWidth(width) if item.hasHeightForWidth() else item.sizeHint().height()
    return max(height, item.minimumSize().height())
