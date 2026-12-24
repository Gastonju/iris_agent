"""Petite barre Iris affichée près d'un texte sélectionné, dans n'importe quelle application."""

from __future__ import annotations

from collections.abc import Sequence
from functools import partial

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPaintEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from shared.i18n.translator import tr
from shared.ui_theme.icons import flower_pixmap
from shared.ui_theme.theme import Theme, theme_manager

_BAR_HEIGHT_PX = 38
_BUTTON_HEIGHT_PX = 28
_LOGO_SIZE_PX = 20
_FONT_PX = 13
_SIDE_PADDING_PX = 9
_SPACING_PX = 4
_SHADOW_MARGIN_PX = 10
_SHADOW_LAYERS = 5
_SHADOW_MAX_ALPHA = 36
_SHADOW_OFFSET_Y_PX = 2
# Écart avec la souris : ni sous le pointeur, ni sur la ligne qu'on vient de lire.
_OFFSET_X_PX = 6
_OFFSET_Y_PX = 14
_AUTO_HIDE_MS = 8000
_MESSAGE_DURATION_MS = 2500


class SelectionBar(QWidget):
    """Pilule sombre : logo Iris et un bouton par action. Ne prend jamais le focus.

    Prendre le focus ferait perdre sa sélection à l'application du dessous, et
    enverrait à Iris le Ctrl+C destiné à cette application.
    """

    action_clicked = Signal(int)

    def __init__(self) -> None:
        """Construit la barre, masquée."""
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
        self._layout = QHBoxLayout(self)
        margin = _SHADOW_MARGIN_PX
        self._layout.setContentsMargins(
            margin + _SIDE_PADDING_PX, margin, margin + _SIDE_PADDING_PX, margin
        )
        self._layout.setSpacing(_SPACING_PX)
        self._anchor = QPoint()
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def show_actions(self, labels: Sequence[str], anchor: QPoint) -> None:
        """Affiche un bouton par libellé, près de `anchor`.

        Args:
            labels: Textes sources des boutons ; `action_clicked` émet leur indice.
            anchor: Position de la souris à la fin de la sélection (pixels logiques).
        """
        self._anchor = anchor
        theme = theme_manager.current
        buttons: list[QWidget] = []
        for index, label in enumerate(labels):
            button = QPushButton(tr(label))
            button.setFixedHeight(_BUTTON_HEIGHT_PX)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setStyleSheet(_button_style(theme))
            button.clicked.connect(partial(self.action_clicked.emit, index))
            buttons.append(button)
        self._show_content(buttons, _AUTO_HIDE_MS)

    def show_message(self, text: str) -> None:
        """Remplace les boutons par un court message, puis se ferme.

        Args:
            text: Texte source en français.
        """
        label = QLabel(tr(text))
        label.setStyleSheet(_label_style(theme_manager.current))
        self._show_content([label], _MESSAGE_DURATION_MS)

    def contains(self, position: QPoint) -> bool:
        """Indique si `position` (pixels logiques) est sur la barre affichée, ombre exclue."""
        margin = _SHADOW_MARGIN_PX
        visible = self.geometry().adjusted(margin, margin, -margin, -margin)
        return self.isVisible() and visible.contains(position)

    def _show_content(self, widgets: Sequence[QWidget], duration_ms: int) -> None:
        while (item := self._layout.takeAt(0)) is not None:
            old = item.widget()
            if old is not None:
                old.hide()
                old.deleteLater()
        logo = QLabel()
        logo.setPixmap(flower_pixmap(_LOGO_SIZE_PX))
        for widget in (logo, *widgets):
            self._layout.addWidget(widget)
            # Barre déjà affichée : sans ça, Qt ne les montrerait qu'au prochain
            # tour de boucle et la largeur serait calculée sans eux.
            widget.show()
        self.setFixedHeight(_BAR_HEIGHT_PX + 2 * _SHADOW_MARGIN_PX)
        self._layout.activate()
        self.resize(self._layout.sizeHint().width(), self.height())
        self._place()
        self.show()
        self.update()
        self._hide_timer.start(duration_ms)

    def _place(self) -> None:
        """Sous la souris, ou au-dessus s'il n'y a pas la place ; toujours dans l'écran."""
        screen = QGuiApplication.screenAt(self._anchor) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        margin = _SHADOW_MARGIN_PX
        x = self._anchor.x() + _OFFSET_X_PX - margin
        y = self._anchor.y() + _OFFSET_Y_PX - margin
        if y + self.height() - margin > area.bottom():
            y = self._anchor.y() - _OFFSET_Y_PX - self.height() + margin
        x = max(area.left() - margin, min(x, area.right() - self.width() + margin))
        self.move(x, max(area.top() - margin, y))

    def paintEvent(self, event: QPaintEvent) -> None:
        """Dessine l'ombre puis la pilule."""
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        margin = _SHADOW_MARGIN_PX
        pill = QRectF(self.rect()).adjusted(margin, margin, -margin, -margin)
        for layer in range(_SHADOW_LAYERS, 0, -1):
            spread = layer * (margin - _SHADOW_OFFSET_Y_PX) / _SHADOW_LAYERS
            shadow = pill.adjusted(-spread, -spread, spread, spread)
            shadow.translate(0, _SHADOW_OFFSET_Y_PX)
            alpha = round(_SHADOW_MAX_ALPHA * (1 - layer / (_SHADOW_LAYERS + 1)))
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawRoundedRect(shadow, shadow.height() / 2, shadow.height() / 2)
        painter.setBrush(QColor(theme_manager.current.slate_900))
        painter.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
        painter.end()


def _button_style(theme: Theme) -> str:
    # `slate_900` et `bg_card` s'inversent ensemble dans le thème sombre : le
    # contraste reste bon dans tous les thèmes.
    return (
        f"QPushButton {{ color: {theme.bg_card}; background: transparent; border: none;"
        f" border-radius: {_BUTTON_HEIGHT_PX // 2}px; padding: 0 12px;"
        f" font-family: {theme.font_family}; font-size: {_FONT_PX}px; font-weight: 600; }}"
        f"QPushButton:hover {{ background: {theme.teal}; color: {theme.white}; }}"
    )


def _label_style(theme: Theme) -> str:
    return (
        f"color: {theme.bg_card}; padding: 0 8px;"
        f" font-family: {theme.font_family}; font-size: {_FONT_PX}px;"
    )
