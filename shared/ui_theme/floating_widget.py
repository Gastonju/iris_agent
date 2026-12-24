"""Fenêtre flottante d'Iris : par-dessus les autres applis, sans jamais prendre le focus."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

SHADOW_MARGIN_PX = 10
_SHADOW_LAYERS = 5
_SHADOW_MAX_ALPHA = 36
_SHADOW_OFFSET_Y_PX = 2


class FloatingWidget(QWidget):
    """Forme arrondie avec son ombre, dessinée à la main.

    Prendre le focus ferait perdre sa sélection à l'application du dessous, et
    enverrait à Iris les touches destinées à cette application.
    """

    def __init__(self) -> None:
        """Construit la fenêtre, masquée."""
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    def shape_color(self) -> str:
        """Couleur de fond, relue à chaque dessin pour suivre le thème."""
        raise NotImplementedError

    def shape_radius(self, shape: QRectF) -> float:
        """Rayon des coins. Par défaut : une pilule."""
        return shape.height() / 2

    def paintEvent(self, event: QPaintEvent) -> None:
        """Dessine l'ombre puis la forme."""
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        margin = SHADOW_MARGIN_PX
        shape = QRectF(self.rect()).adjusted(margin, margin, -margin, -margin)
        radius = self.shape_radius(shape)
        for layer in range(_SHADOW_LAYERS, 0, -1):
            spread = layer * (margin - _SHADOW_OFFSET_Y_PX) / _SHADOW_LAYERS
            shadow = shape.adjusted(-spread, -spread, spread, spread)
            shadow.translate(0, _SHADOW_OFFSET_Y_PX)
            alpha = round(_SHADOW_MAX_ALPHA * (1 - layer / (_SHADOW_LAYERS + 1)))
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawRoundedRect(shadow, radius + spread, radius + spread)
        painter.setBrush(QColor(self.shape_color()))
        painter.drawRoundedRect(shape, radius, radius)
        painter.end()
