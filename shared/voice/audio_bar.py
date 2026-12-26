"""Barre d'écoute : lecture ou pause, avancement et durée."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPolygonF
from PySide6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel, QWidget

from shared.i18n.translator import tr, translator
from shared.ui_theme.theme import theme_manager
from shared.voice.listening import Listening

_BAR_HEIGHT_PX = 40
_BUTTON_SIZE_PX = 28
_TRACK_HEIGHT_PX = 4
_PAUSE_BARS_PX = ((-4.5, 3.0), (1.5, 3.0))
_PAUSE_HEIGHT_PX = 10.0
_TRIANGLE_PX = ((-3.0, -5.5), (-3.0, 5.5), (6.0, 0.0))


class AudioBar(QFrame):
    """Montre et commande une écoute. En devient propriétaire, si elle n'en a pas déjà un."""

    def __init__(self, listening: Listening) -> None:
        """Construit la barre, en pause au début."""
        super().__init__()
        if listening.parent() is None:
            listening.setParent(self)
        self._listening = listening
        self.setFixedHeight(_BAR_HEIGHT_PX)
        self.button = _PlayButton()
        self.button.clicked.connect(listening.toggle)
        self.track = _Track()
        self.track.clicked.connect(listening.seek)
        self.time = QLabel()
        self.time.setTextFormat(Qt.TextFormat.PlainText)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 14, 0)
        layout.setSpacing(10)
        layout.addWidget(self.button)
        layout.addWidget(self.track, 1)
        layout.addWidget(self.time)
        listening.changed.connect(self._refresh)
        theme_manager.theme_changed.connect(self._apply_appearance)
        translator.language_changed.connect(self._apply_appearance)
        self._apply_appearance()

    def _refresh(self) -> None:
        listening = self._listening
        position, duration = listening.position_s, listening.duration_s
        self.button.set_playing(listening.is_playing)
        self.button.setToolTip(tr("Pause") if listening.is_playing else tr("Écouter"))
        self.track.set_fraction(position / duration if duration else 0.0)
        if listening.has_failed:
            self.time.setText(tr("Lecture audio impossible"))
        elif listening.is_waiting:
            self.time.setText(tr("Préparation…"))
        else:
            self.time.setText(f"{_clock(position)} / {_clock(duration)}")

    def _apply_appearance(self, _choice: object = None) -> None:
        theme = theme_manager.current
        self.setStyleSheet(f"AudioBar {{ background: {theme.slate_100}; border-radius: 20px; }}")
        self.time.setStyleSheet(
            f"color: {theme.slate_500}; background: transparent; font-size: 11px;"
            f" font-family: {theme.font_family};"
        )
        self._refresh()


class _PlayButton(QAbstractButton):
    """Rond de marque, avec un triangle (lecture) ou deux barres (pause)."""

    def __init__(self) -> None:
        super().__init__()
        self._is_playing = False
        self.setFixedSize(_BUTTON_SIZE_PX, _BUTTON_SIZE_PX)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def set_playing(self, playing: bool) -> None:
        """Montre l'action qu'un clic aura."""
        self._is_playing = playing
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nom imposé par Qt)
        """Dessine le bouton aux couleurs du thème."""
        del event
        theme = theme_manager.current
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.teal))
        painter.drawEllipse(self.rect())
        painter.setBrush(QColor(theme.bg_card))
        painter.translate(QRectF(self.rect()).center())
        if self._is_playing:
            for left, width in _PAUSE_BARS_PX:
                bar = QRectF(left, -_PAUSE_HEIGHT_PX / 2, width, _PAUSE_HEIGHT_PX)
                painter.drawRoundedRect(bar, 1, 1)
        else:
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in _TRIANGLE_PX]))


class _Track(QWidget):
    """Avancement. Un clic change d'endroit."""

    clicked = Signal(float)

    def __init__(self) -> None:
        super().__init__()
        self.fraction = 0.0
        self.setFixedHeight(_BUTTON_SIZE_PX)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_fraction(self, fraction: float) -> None:
        """Place l'avancement, entre 0 et 1."""
        self.fraction = min(max(fraction, 0.0), 1.0)
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (nom imposé par Qt)
        """Demande d'aller à l'endroit cliqué."""
        self.clicked.emit(event.position().x() / max(1, self.width()))

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nom imposé par Qt)
        """Dessine la ligne et la partie déjà entendue."""
        del event
        theme = theme_manager.current
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        top = (self.height() - _TRACK_HEIGHT_PX) / 2
        for color, share in ((theme.slate_300, 1.0), (theme.teal, self.fraction)):
            painter.setBrush(QColor(color))
            line = QRectF(0, top, self.width() * share, _TRACK_HEIGHT_PX)
            painter.drawRoundedRect(line, _TRACK_HEIGHT_PX / 2, _TRACK_HEIGHT_PX / 2)


def _clock(seconds: float) -> str:
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}:{rest:02}"
