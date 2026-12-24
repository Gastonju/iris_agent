"""Pastille ronde d'Iris dans le coin du champ : la fleur et le nombre de fautes."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from modules.writing_coach.faults import Severity
from modules.writing_coach.severity_look import severity_color
from shared.i18n.translator import tr
from shared.ui_theme.floating_widget import SHADOW_MARGIN_PX, FloatingWidget
from shared.ui_theme.icons import flower_pixmap
from shared.ui_theme.theme import theme_manager

_SIZE_PX = 40
_LOGO_SIZE_PX = 24
_COUNT_HEIGHT_PX = 18
_COUNT_PADDING_PX = 5
_COUNT_FONT_PX = 11
_INSET_PX = 10
_MAX_COUNT = 99


class Badge(FloatingWidget):
    """Un clic ouvre le panneau. Ne prend jamais le focus."""

    clicked = Signal()

    def __init__(self) -> None:
        """Construit la pastille, masquée."""
        super().__init__()
        self._count = 0
        self._worst = Severity.LIGHT
        side = _SIZE_PX + 2 * SHADOW_MARGIN_PX
        self.setFixedSize(side, side)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        theme_manager.theme_changed.connect(self._on_theme_changed)

    def show_count(self, count: int, worst: Severity, area: QRectF) -> None:
        """Affiche `count` dans le coin bas droit du champ.

        Args:
            count: Nombre de fautes. Zéro : la fleur seule.
            worst: Gravité de la pire, qui donne sa couleur au nombre.
            area: Partie visible du champ, en pixels logiques.
        """
        margin = SHADOW_MARGIN_PX
        x = area.right() - _INSET_PX - _SIZE_PX - margin
        y = area.bottom() - _INSET_PX - _SIZE_PX - margin
        if area.height() < _SIZE_PX + 2 * _INSET_PX:
            # Champ d'une ligne : juste au-dessus, pour ne pas cacher le texte.
            y = area.top() - _SIZE_PX - margin
        self.move(round(x), round(y))
        if (count, worst) != (self._count, self._worst):
            self._count, self._worst = count, worst
            self.update()
        label = tr("1 faute") if count == 1 else tr("{count} fautes").format(count=count)
        self.setAccessibleName(label if count else tr("Aucune faute dans ton texte."))
        self.show()

    def shape_color(self) -> str:
        """Fond de carte du thème courant."""
        return theme_manager.current.bg_card

    def _on_theme_changed(self, theme: object) -> None:
        del theme
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Dessine le rond, la fleur et le compteur."""
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        logo_at = round((self.width() - _LOGO_SIZE_PX) / 2)
        painter.drawPixmap(logo_at, logo_at, flower_pixmap(_LOGO_SIZE_PX))
        if self._count:
            self._paint_count(painter)
        painter.end()

    def _paint_count(self, painter: QPainter) -> None:
        theme = theme_manager.current
        font = QFont(theme.font_family.split(",")[0].strip("'\" "))
        font.setPixelSize(_COUNT_FONT_PX)
        font.setBold(True)
        painter.setFont(font)
        text = str(min(self._count, _MAX_COUNT))
        text_width = painter.fontMetrics().horizontalAdvance(text)
        width = max(_COUNT_HEIGHT_PX, text_width + 2 * _COUNT_PADDING_PX)
        right = self.width() - SHADOW_MARGIN_PX / 2
        pill = QRectF(right - width, SHADOW_MARGIN_PX / 2, width, _COUNT_HEIGHT_PX)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(severity_color(self._worst, theme)))
        painter.drawRoundedRect(pill, _COUNT_HEIGHT_PX / 2, _COUNT_HEIGHT_PX / 2)
        painter.setPen(QColor(theme.bg_card))
        painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Un clic gauche sur la pastille ouvre le panneau."""
        inside = QWidget.rect(self).contains(event.position().toPoint())
        if event.button() is Qt.MouseButton.LeftButton and inside:
            self.clicked.emit()
