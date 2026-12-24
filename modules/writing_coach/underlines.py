"""Vagues sous les fautes et surlignage du ton, dessinés par-dessus l'application."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from modules.writing_coach.faults import Severity
from modules.writing_coach.severity_look import severity_color
from shared.ui_theme.theme import LIGHT

_WAVE_LENGTH_PX = 5.0
_WAVE_HEIGHT_PX = 1.5
_LINE_WIDTH_PX = 1.4
# Assez pâle pour lire le mot à travers.
_HIGHLIGHT_ALPHA = 0.4
_HIGHLIGHT_RADIUS_PX = 3


class Underlines(QWidget):
    """Fenêtre invisible, traversée par la souris, qui ne montre que les mots à revoir."""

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
        self._words: tuple[tuple[QRectF, Severity], ...] = ()

    def show_under(self, words: Sequence[tuple[QRectF, Severity]], area: QRectF) -> None:
        """Souligne `words`.

        Args:
            words: Place de chaque mot, en pixels logiques, et gravité de sa faute.
            area: Partie visible du champ : rien n'est dessiné en dehors.
        """
        window = area.toAlignedRect()
        corner = -QPointF(window.topLeft())
        self._words = tuple((word.translated(corner), severity) for word, severity in words)
        if self.geometry() != window:
            self.setGeometry(window)
        self.show()
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Dessine une vague par faute, et surligne les mots trop familiers."""
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for word, severity in self._words:
            # Couleurs du thème clair dans tous les cas : le fond est celui de
            # l'application, pas celui d'Iris.
            color = QColor(severity_color(severity, LIGHT))
            if severity is Severity.TONE:
                color.setAlphaF(_HIGHLIGHT_ALPHA)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color)
                painter.drawRoundedRect(word, _HIGHLIGHT_RADIUS_PX, _HIGHLIGHT_RADIUS_PX)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                continue
            pen = QPen(color, _LINE_WIDTH_PX)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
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
