"""Bouton dont le texte va à la ligne : un bouton de Qt n'en a qu'une."""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QPushButton, QWidget

from shared.side_panel.parts import with_sticky_spaces
from shared.ui_theme.theme import theme_manager

_PADDING_X_PX, _PADDING_Y_PX = 14, 9
_MARK_WIDTH_PX = 18
_RADIUS_PX = 12
_BORDER_WIDTH_PX = 1.5
_MAX_HEIGHT_PX = 1000
_FONT_PX, _SMALLEST_FONT_PX = 13, 9


class WrappedButton(QPushButton):
    """Case arrondie, de largeur fixe, aussi haute que son texte le demande."""

    def __init__(
        self,
        parent: QWidget | None,
        text: str,
        width: int,
        background: str,
        color: str,
        *,
        mark: str = "",
        is_bold: bool = False,
    ) -> None:
        """Construit la case.

        Args:
            parent: Où elle se trouve, `None` si elle est placée dans une colonne ensuite.
            text: Texte tel quel : il peut venir de l'IA.
            width: Largeur, en pixels.
            background: Couleur de fond du thème courant.
            color: Couleur du texte.
            mark: Petit signe à droite.
            is_bold: Texte en gras.
        """
        super().__init__(parent)
        # Jamais donné au bouton : pour Qt, « & » souligne la lettre qui suit.
        self._label = text = with_sticky_spaces(text)
        self._background, self._color = background, color
        self.border = background
        self._mark = mark
        self.is_chosen = False
        self.setAccessibleName(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        font = QFont(theme_manager.current.font_family.split(",")[0].strip("'\" "))
        font.setPixelSize(_FONT_PX)
        font.setWeight(QFont.Weight.DemiBold if is_bold else QFont.Weight.Normal)
        self._text_width = width - 2 * _PADDING_X_PX - (_MARK_WIDTH_PX if mark else 0)
        words = text.split(" ")

        def is_too_wide() -> bool:
            metrics = QFontMetrics(font)
            return any(metrics.horizontalAdvance(word) > self._text_width for word in words)

        while is_too_wide() and font.pixelSize() > _SMALLEST_FONT_PX:
            font.setPixelSize(font.pixelSize() - 1)
        self.setFont(font)
        # Un mot encore trop long va à la ligne en son milieu, plutôt que d'être caché.
        wrap = Qt.TextFlag.TextWrapAnywhere if is_too_wide() else Qt.TextFlag.TextWordWrap
        self._flags = int(wrap | Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        room = QRect(0, 0, self._text_width, _MAX_HEIGHT_PX)
        needed = QFontMetrics(font).boundingRect(room, self._flags, text)
        self.setFixedSize(QSize(width, needed.height() + 2 * _PADDING_Y_PX))

    def paintEvent(self, event: QPaintEvent) -> None:
        """Fond arrondi, texte, et marque à droite."""
        del event
        colors = theme_manager.current
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        is_lit = self.is_chosen or self.hasFocus() or (self.underMouse() and self.isEnabled())
        painter.setPen(QPen(QColor(colors.teal if is_lit else self.border), _BORDER_WIDTH_PX))
        painter.setBrush(QColor(self._background))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), *(_RADIUS_PX,) * 2)
        painter.setPen(QColor(self._color))
        text = QRect(_PADDING_X_PX, 0, self._text_width, self.height())
        painter.drawText(text, self._flags, self._label)
        painter.setPen(QColor(colors.teal if self.isEnabled() else self._color))
        mark = self.rect().adjusted(0, 0, -_PADDING_X_PX, 0)
        at_the_end = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
        painter.drawText(mark, int(at_the_end), self._mark)
        painter.end()
