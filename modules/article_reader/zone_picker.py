"""Entourer une image à l'écran, dans n'importe quelle application.

L'écran est photographié au moment du geste, reste en mémoire, et seule la zone entourée sort
d'ici.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QScreen,
)
from PySide6.QtWidgets import QWidget

from shared.i18n import tr
from shared.ui_theme.theme import theme_manager

logger = logging.getLogger(__name__)

# Le temps que le panneau et la carte d'Iris quittent l'écran : ils cacheraient l'image.
_HIDE_DELAY_MS = 250
# Plus petit, c'est un clic, pas une zone.
_MIN_SIDE_PX = 24
_VEIL = QColor(0, 0, 0, 110)
_HINT = "Entoure l'image à expliquer. Échap ou clic droit pour annuler."
_HINT_WIDTH_PX, _HINT_HEIGHT_PX, _HINT_TOP_PX = 520, 44, 36


class ZonePicker(QObject):
    """Couvre les écrans d'un voile, et rend l'image entourée."""

    picked = Signal(QImage)

    def __init__(self, parent: QObject | None = None) -> None:
        """Rien ne s'affiche avant `start`."""
        super().__init__(parent)
        self.veils: list[ScreenVeil] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_HIDE_DELAY_MS)
        self._timer.timeout.connect(self._cover_screens)

    def start(self) -> None:
        """Photographie les écrans, puis attend le geste. À n'appeler que sur un clic."""
        self.stop()
        self._timer.start()

    def stop(self) -> None:
        """Retire le voile et oublie les photos."""
        self._timer.stop()
        for veil in self.veils:
            veil.close()
            veil.deleteLater()
        self.veils = []

    def _cover_screens(self) -> None:
        photos = [(screen, screen.grabWindow(0)) for screen in QGuiApplication.screens()]
        self.veils = [ScreenVeil(screen, photo) for screen, photo in photos if not photo.isNull()]
        logger.info("Choix d'une image à l'écran : %d écrans.", len(self.veils))
        for veil in self.veils:
            veil.picked.connect(self._on_picked)
            veil.cancelled.connect(self.stop)
            veil.show()
        if self.veils:
            # Pour recevoir la touche Échap.
            self.veils[0].activateWindow()

    def _on_picked(self, image: QImage) -> None:
        self.stop()
        self.picked.emit(image)


class ScreenVeil(QWidget):
    """Photo d'un écran, assombrie sauf dans la zone entourée."""

    picked = Signal(QImage)
    cancelled = Signal()

    def __init__(self, screen: QScreen, photo: QPixmap) -> None:
        """Se place exactement sur `screen`."""
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self._photo = photo
        self._start: QPoint | None = None
        self._zone = QRect()
        # Jamais affiché : sert à Focus Guard et aux lecteurs d'écran.
        self.setWindowTitle(f"Iris — {tr('Expliquer une image')}")
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CursorShape.CrossCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Commence une zone, ou abandonne d'un clic droit."""
        if event.button() is not Qt.MouseButton.LeftButton:
            self.cancelled.emit()
            return
        self._start = event.position().toPoint()
        self._zone = QRect()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Suit la souris."""
        if self._start is not None:
            self._zone = QRect(self._start, event.position().toPoint()).normalized()
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Rend la zone entourée. Un simple clic ne choisit rien."""
        if event.button() is not Qt.MouseButton.LeftButton or self._start is None:
            return
        self._start = None
        zone = self._zone.intersected(self.rect())
        if min(zone.width(), zone.height()) < _MIN_SIDE_PX:
            self._zone = QRect()
            self.update()
            return
        self.picked.emit(self._photo.copy(self._in_photo(zone)).toImage())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Échap abandonne."""
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Dessine l'écran, le voile et la zone."""
        del event
        painter = QPainter(self)
        painter.drawPixmap(self.rect(), self._photo)
        painter.fillRect(self.rect(), _VEIL)
        if self._zone.isValid():
            painter.drawPixmap(self._zone, self._photo, self._in_photo(self._zone))
            painter.setPen(QPen(QColor(theme_manager.current.teal), 2))
            painter.drawRect(self._zone)
            return
        self._paint_hint(painter)

    def _in_photo(self, zone: QRect) -> QRect:
        """La photo a plus de points que l'écran n'a d'unités, sur un écran agrandi."""
        scale_x = self._photo.width() / self.width()
        scale_y = self._photo.height() / self.height()
        return QRect(
            round(zone.x() * scale_x),
            round(zone.y() * scale_y),
            round(zone.width() * scale_x),
            round(zone.height() * scale_y),
        )

    def _paint_hint(self, painter: QPainter) -> None:
        theme = theme_manager.current
        left = (self.width() - _HINT_WIDTH_PX) / 2
        area = QRectF(left, _HINT_TOP_PX, _HINT_WIDTH_PX, _HINT_HEIGHT_PX)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.white))
        painter.drawRoundedRect(area, _HINT_HEIGHT_PX / 2, _HINT_HEIGHT_PX / 2)
        font = QFont(theme.font_family.split(",")[0].strip("'\" "))
        font.setPixelSize(14)
        painter.setFont(font)
        painter.setPen(QColor(theme.slate_900))
        painter.drawText(area, Qt.AlignmentFlag.AlignCenter, tr(_HINT))
