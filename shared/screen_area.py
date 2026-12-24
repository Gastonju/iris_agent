"""Rectangles en pixels physiques (ceux de Windows) et passage aux pixels logiques de Qt."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QPoint, QRect, QRectF
from PySide6.QtGui import QGuiApplication, QScreen


@dataclass(frozen=True)
class ScreenBox:
    """Rectangle en pixels physiques de l'écran."""

    left: int
    top: int
    width: int
    height: int

    def clipped_to(self, other: ScreenBox) -> ScreenBox:
        """Partie commune avec `other`, de taille nulle s'ils ne se touchent pas."""
        left, top = max(self.left, other.left), max(self.top, other.top)
        right = min(self.left + self.width, other.left + other.width)
        bottom = min(self.top + self.height, other.top + other.height)
        return ScreenBox(left, top, max(0, right - left), max(0, bottom - top))


def screen_of(box: ScreenBox) -> QScreen:
    """Écran qui contient le centre de `box`, l'écran principal à défaut."""
    center = QPoint(box.left + box.width // 2, box.top + box.height // 2)
    for screen in QGuiApplication.screens():
        geometry = screen.geometry()
        # Qt garde l'origine physique de chaque écran et ne réduit que sa taille.
        physical = QRect(geometry.topLeft(), geometry.size() * screen.devicePixelRatio())
        if physical.contains(center):
            return screen
    return QGuiApplication.primaryScreen()


def to_logical(box: ScreenBox, screen: QScreen) -> QRectF:
    """Convertit `box`, situé sur `screen`, en pixels logiques de Qt."""
    origin, ratio = screen.geometry().topLeft(), screen.devicePixelRatio()
    return QRectF(
        origin.x() + (box.left - origin.x()) / ratio,
        origin.y() + (box.top - origin.y()) / ratio,
        box.width / ratio,
        box.height / ratio,
    )
