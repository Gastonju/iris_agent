"""Courbe d'un titre à côté de celle d'un fonds Monde, toutes deux parties de zéro."""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from shared.i18n import long_date, tr
from shared.launcher.ideas_page import percent
from shared.ui_theme.theme import Theme

_HEIGHT_PX = 200
_SCALE_PX, _FOOT_PX, _TOP_PX, _END_PX = 52, 22, 8, 8
_LINE_PX, _DOT_PX = 2.0, 4.0
# Quatre repères au plus : la courbe se lit, la grille se devine.
_MOST_STEPS = 4
_STEPS = (1.0, 2.0, 5.0)
_TEXT_PX = 11


class PriceChart(QWidget):
    """Deux courbes. Celle du titre est en couleur, l'autre en gris : elle sert de repère."""

    def __init__(
        self, theme: Theme, days: Sequence[date], own: Sequence[float], world: Sequence[float]
    ) -> None:
        """Prépare le dessin.

        Args:
            theme: Thème actif.
            days: Jour de chaque point, du plus ancien au plus récent. Deux au moins.
            own: Évolution du titre depuis le premier jour.
            world: Celle du fonds Monde.
        """
        super().__init__()
        self._theme, self._days, self._own, self._world = theme, days, own, world
        self._pointed: int | None = None
        self.setFixedHeight(_HEIGHT_PX)
        self.setMinimumWidth(240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setAccessibleName(self.text_at(len(days) - 1))
        step = scale_step(min(*own, *world), max(*own, *world))
        low = math.floor(min(*own, *world) / step + 1e-9)
        high = math.ceil(max(*own, *world) / step - 1e-9)
        self._marks = [rank * step for rank in range(low, max(high, low + 1) + 1)]

    def text_at(self, index: int) -> str:
        """Ce que valent les deux courbes un jour donné.

        Args:
            index: Rang de ce jour.
        """
        text = tr("{day} : {own}, fonds Monde {world}")
        return text.format(
            day=long_date(self._days[index]),
            own=percent(self._own[index], signed=True, decimals=1),
            world=percent(self._world[index], signed=True, decimals=1),
        )

    def _at(self, index: int, value: float) -> QPointF:
        width = self.width() - _SCALE_PX - _END_PX
        height = self.height() - _TOP_PX - _FOOT_PX
        low, high = self._marks[0], self._marks[-1]
        return QPointF(
            _SCALE_PX + width * index / (len(self._days) - 1),
            _TOP_PX + height * (high - value) / (high - low),
        )

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Dessine la grille, le fonds Monde, puis le titre par-dessus."""
        del event
        theme, last = self._theme, len(self._days) - 1
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = self.font()
        font.setPixelSize(_TEXT_PX)
        painter.setFont(font)
        middle = Qt.AlignmentFlag.AlignVCenter
        for mark in self._marks:
            left, right = self._at(0, mark), self._at(last, mark)
            # Le zéro ressort : au-dessus on gagne, en dessous on perd.
            painter.setPen(QPen(QColor(theme.slate_300 if abs(mark) < 1e-9 else theme.divider), 1))
            painter.drawLine(left, right)
            painter.setPen(QColor(theme.slate_500))
            painter.drawText(
                0,
                round(left.y()) - 8,
                _SCALE_PX - 8,
                16,
                Qt.AlignmentFlag.AlignRight | middle,
                percent(mark, signed=True),
            )
        foot = self.height() - _FOOT_PX + 4
        width = (self.width() - _SCALE_PX) // 2
        for day, x, side in (
            (self._days[0], _SCALE_PX, Qt.AlignmentFlag.AlignLeft),
            (self._days[-1], self.width() - width, Qt.AlignmentFlag.AlignRight),
        ):
            painter.drawText(x, foot, width, 16, side | middle, long_date(day))
        if self._pointed is not None:
            painter.setPen(QPen(QColor(theme.slate_300), 1))
            top, bottom = self._marks[-1], self._marks[0]
            painter.drawLine(self._at(self._pointed, top), self._at(self._pointed, bottom))
        shown = last if self._pointed is None else self._pointed
        for path, color, style in (
            # En pointillés : les deux courbes se distinguent aussi sans les couleurs.
            (self._world, theme.slate_400, Qt.PenStyle.DashLine),
            (self._own, theme.teal, Qt.PenStyle.SolidLine),
        ):
            pen = QPen(QColor(color), _LINE_PX, style)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolyline(QPolygonF([self._at(n, value) for n, value in enumerate(path)]))
            # Un anneau de la couleur du fond détache le point de l'autre courbe.
            painter.setPen(QPen(QColor(theme.bg_card), _LINE_PX))
            painter.setBrush(QColor(color))
            painter.drawEllipse(self._at(shown, path[shown]), _DOT_PX, _DOT_PX)
        painter.end()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Montre les valeurs du jour le plus proche de la souris."""
        last = len(self._days) - 1
        width = max(1, self.width() - _SCALE_PX - _END_PX)
        self._pointed = min(last, max(0, round((event.position().x() - _SCALE_PX) / width * last)))
        QToolTip.showText(event.globalPosition().toPoint(), self.text_at(self._pointed), self)
        self.update()

    def leaveEvent(self, event: QEvent) -> None:
        """Revient au dernier jour."""
        del event
        self._pointed = None
        self.update()


def scale_step(low: float, high: float) -> float:
    """Écart rond entre deux repères : 1, 2 ou 5, avec les zéros qu'il faut.

    Args:
        low: Plus petite valeur à montrer.
        high: Plus grande valeur.
    """
    smallest = max(high - low, 0.01) / _MOST_STEPS
    power = 10.0 ** math.floor(math.log10(smallest))
    return next(
        (step * power for step in _STEPS if step * power >= smallest * (1 - 1e-9)), 10 * power
    )
