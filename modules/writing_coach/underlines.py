"""Vagues rouges sous les fautes, dessinées par-dessus l'application."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from shared.ui_theme.colors import RED

_WAVE_LENGTH_PX = 5.0
_WAVE_HEIGHT_PX = 1.5
_LINE_WIDTH_PX = 1.4


class Underlines(QWidget):
    """Fenêtre invisible, traversée par la souris, qui ne montre que les vagues."""

    def __init__(self) -> None:
        """Construit la fenêtre, masquée."""
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._words: tuple[QRectF, ...] = ()

    def show_under(self, words: Sequence[QRectF], area: QRectF) -> None:
        """Souligne `words`.

        Args:
            words: Place de chaque mot, en pixels logiques.
            area: Partie visible du champ : rien n'est dessiné en dehors.
        """
        window = area.toAlignedRect()
        self._words = tuple(word.translated(-QPointF(window.topLeft())) for word in words)
        if self.geometry() != window:
            self.setGeometry(window)
        self.show()
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Dessine une vague par mot."""
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Rouge du thème clair dans tous les cas : le fond est celui de l'application,
        # pas celui d'Iris.
        pen = QPen(QColor(RED), _LINE_WIDTH_PX)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        for word in self._words:
            painter.drawPath(_wave(word))
        painter.end()


def _wave(word: QRectF) -> QPainterPath:
    y = word.bottom()
    path = QPainterPath(QPointF(word.left(), y))
    x, height = word.left(), _WAVE_HEIGHT_PX
    while x < word.right():
        end = min(x + _WAVE_LENGTH_PX / 2, word.right())
        path.quadTo(QPointF((x + end) / 2, y + 2 * height), QPointF(end, y))
        x, height = end, -height
    return path
