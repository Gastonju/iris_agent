"""Ligne dessinée sous une piste : des points dans l'ordre, avec leur valeur et leur calcul."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from modules.tutor.lesson import TimelinePoint
from shared.ui_theme.theme import theme_manager

_VALUE_PX, _LABEL_PX, _NOTE_PX = 14, 12, 12
_DOT_PX = 13
_LINE_PX = 3
# Le premier et le dernier point ne touchent pas les bords.
_SIDE_PX = 26
_GAP_PX = 8
_WRAP = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignHCenter


class Timeline(QWidget):
    """Deux à cinq points reliés par un trait."""

    def __init__(self, points: Sequence[TimelinePoint], width: int) -> None:
        """Construit le dessin.

        Args:
            points: Points, dans l'ordre. Le point cherché est plus foncé.
            width: Largeur disponible.
        """
        super().__init__()
        self._points = tuple(points)
        self._slot = (width - 2 * _SIDE_PX) // max(1, len(self._points) - 1)
        self.setFixedWidth(width)
        self._value_height = self._row_height([p.value for p in points], _VALUE_PX, bold=True)
        self._label_height = self._row_height([p.label for p in points], _LABEL_PX, bold=False)
        self._note_height = self._row_height([p.note for p in points], _NOTE_PX, bold=True)
        height = self._value_height + _GAP_PX + _DOT_PX + _GAP_PX + self._label_height
        if self._note_height:
            height += _GAP_PX + self._note_height
        self.setFixedHeight(height)
        self.setAccessibleName(
            ", ".join(" ".join(filter(None, (p.label, p.value, p.note))) for p in points)
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        """Dessine le trait, les points et leurs textes."""
        del event
        theme = theme_manager.current
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        line_y = self._value_height + _GAP_PX + _DOT_PX / 2
        painter.setPen(QPen(QColor(theme.slate_200), _LINE_PX))
        painter.drawLine(_SIDE_PX, round(line_y), self.width() - _SIDE_PX, round(line_y))
        labels_top = round(line_y + _DOT_PX / 2) + _GAP_PX
        notes_top = labels_top + self._label_height + _GAP_PX
        for index, point in enumerate(self._points):
            x = _SIDE_PX + index * self._slot
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.slate_900 if point.is_sought else theme.teal))
            painter.drawEllipse(QRectF(x - _DOT_PX / 2, line_y - _DOT_PX / 2, _DOT_PX, _DOT_PX))
            painter.setPen(QColor(theme.slate_900))
            self._draw(painter, point.value, x, 0, self._value_height, _VALUE_PX, bold=True)
            painter.setPen(QColor(theme.slate_500))
            self._draw(
                painter, point.label, x, labels_top, self._label_height, _LABEL_PX, bold=False
            )
            painter.setPen(QColor(theme.amber_dark))
            self._draw(painter, point.note, x, notes_top, self._note_height, _NOTE_PX, bold=True)
        painter.end()

    def _draw(
        self, painter: QPainter, text: str, x: int, top: int, height: int, size: int, *, bold: bool
    ) -> None:
        font = _font(size, bold=bold)
        painter.setFont(font)
        needed = self._bounds(text, font).width()
        # Centré sur le point, sans dépasser des bords.
        left = min(max(0, x - needed // 2), self.width() - needed)
        painter.drawText(QRect(left, top, needed, height), _WRAP, text)

    def _row_height(self, texts: Sequence[str], size: int, *, bold: bool) -> int:
        font = _font(size, bold=bold)
        return max((self._bounds(text, font).height() for text in texts if text), default=0)

    def _bounds(self, text: str, font: QFont) -> QRect:
        available = QRect(0, 0, self._slot - _GAP_PX, self.maximumHeight())
        bounds = QFontMetrics(font).boundingRect(available, _WRAP, text)
        # Un pixel de marge : Qt couperait un mot qui tient tout juste.
        return bounds.adjusted(0, 0, 2, 0)


def _font(size: int, *, bold: bool) -> QFont:
    family = theme_manager.current.font_family.split(",")[0].strip("'\" ")
    font = QFont(family)
    font.setPixelSize(size)
    font.setBold(bold)
    return font
