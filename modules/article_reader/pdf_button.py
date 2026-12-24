"""Bouton Iris posé dans le coin d'un PDF ouvert, et surveillance de la fenêtre active."""

from __future__ import annotations

import logging
from concurrent.futures import Executor, Future
from functools import partial

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QMouseEvent, QScreen
from PySide6.QtWidgets import QHBoxLayout, QLabel

from modules.article_reader.open_pdf import OpenPdf, PdfWindows, ReaderWindow
from shared.i18n.translator import tr
from shared.ui_theme.floating_widget import SHADOW_MARGIN_PX, FloatingWidget
from shared.ui_theme.icons import flower_pixmap
from shared.ui_theme.theme import theme_manager

logger = logging.getLogger(__name__)

_POLL_INTERVAL_MS = 700
# Une page met un moment à charger, et un navigateur à se réveiller.
_MAX_SEARCHES = 6
_DISC_PX = 42
_LOGO_SIZE_PX = 24
# À gauche de la barre de défilement, au-dessus du bord de la fenêtre.
_INSET_PX = 28


class PdfButton(FloatingWidget):
    """Disque avec la fleur d'Iris. Ne prend jamais le focus."""

    clicked = Signal()

    def __init__(self) -> None:
        """Construit le bouton, masqué."""
        super().__init__()
        size = _DISC_PX + 2 * SHADOW_MARGIN_PX
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        logo = QLabel()
        logo.setPixmap(flower_pixmap(_LOGO_SIZE_PX))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(logo)

    def show_in(self, area: tuple[int, int, int, int]) -> None:
        """Se place en bas à droite de la fenêtre.

        Args:
            area: Gauche, haut, droite, bas de la fenêtre, en pixels physiques.
        """
        self.setToolTip(tr("Iris peut lire ce PDF"))
        self.move(_corner(area) - QPoint(self.width(), self.height()))
        self.show()

    def shape_color(self) -> str:
        """Fond de carte du thème courant."""
        return theme_manager.current.bg_card

    def shape_radius(self, shape: QRectF) -> float:
        """Un disque."""
        return shape.width() / 2

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Clic gauche relâché sur le bouton."""
        if event.button() is Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()


class PdfWatcher(QObject):
    """Signale le PDF au premier plan, et quand il ne l'est plus."""

    found = Signal(object, object)
    lost = Signal()

    _searched = Signal(object, object)

    def __init__(
        self, windows: PdfWindows, executor: Executor, parent: QObject | None = None
    ) -> None:
        """Prépare la surveillance, inactive jusqu'à `start`.

        Args:
            windows: Accès aux fenêtres (selon l'OS).
            executor: Fil unique où la recherche a lieu, hors du fil Qt.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._windows = windows
        self._executor = executor
        self._window: ReaderWindow | None = None
        self._pdf: OpenPdf | None = None
        self._searches = 0
        self._searching = False
        self._searched.connect(self._on_searched)
        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_INTERVAL_MS)
        self._timer.timeout.connect(self.poll)

    def start(self) -> None:
        """Commence à surveiller la fenêtre active."""
        self._timer.start()

    def stop(self) -> None:
        """Arrête la surveillance."""
        self._timer.stop()
        self._change_window(None)

    def poll(self) -> None:
        """Regarde la fenêtre active, une fois."""
        window = self._windows.foreground()
        if not _same_document(window, self._window):
            self._change_window(window)
        elif window is not None and self._window is not None and window.area != self._window.area:
            self._window = window
            if self._pdf is not None:
                self.found.emit(self._pdf, window)
        # Fenêtre réduite ou en cours de changement : rien à chercher.
        if self._window is None or self._pdf is not None or self._searching:
            return
        if self._searches < _MAX_SEARCHES:
            self._searches += 1
            self._searching = True
            future = self._executor.submit(self._windows.find_pdf, self._window)
            future.add_done_callback(partial(self._publish, self._window))

    def _change_window(self, window: ReaderWindow | None) -> None:
        had_pdf = self._pdf is not None
        self._window, self._pdf, self._searches = window, None, 0
        if had_pdf:
            self.lost.emit()

    def _publish(self, window: ReaderWindow, future: Future[OpenPdf | None]) -> None:
        """Repasse sur le fil Qt (appelé depuis le fil de recherche)."""
        if future.cancelled():
            return
        error = future.exception()
        if error is not None:
            logger.warning("Recherche du PDF en échec : %s.", type(error).__name__)
        self._searched.emit(window, None if error is not None else future.result())

    def _on_searched(self, window: ReaderWindow, pdf: OpenPdf | None) -> None:
        self._searching = False
        if pdf is None or self._window is None or not _same_document(window, self._window):
            return
        self._pdf = pdf
        self.found.emit(pdf, self._window)


def _same_document(first: ReaderWindow | None, second: ReaderWindow | None) -> bool:
    """Même fenêtre et même titre : changer d'onglet ou de fichier change le titre."""
    if first is None or second is None:
        return first is second
    return first.window_id == second.window_id and first.title == second.title


def _corner(area: tuple[int, int, int, int]) -> QPoint:
    """Coin bas droit de la partie visible de la fenêtre, en pixels logiques."""
    screen = _screen_of(area)
    origin = screen.geometry().topLeft()
    ratio = screen.devicePixelRatio()
    right = origin.x() + round((area[2] - origin.x()) / ratio)
    bottom = origin.y() + round((area[3] - origin.y()) / ratio)
    # Une fenêtre agrandie dépasse un peu de l'écran.
    visible = screen.availableGeometry()
    margin = SHADOW_MARGIN_PX
    return QPoint(
        min(right, visible.right() + 1) - _INSET_PX + margin,
        min(bottom, visible.bottom() + 1) - _INSET_PX + margin,
    )


def _screen_of(area: tuple[int, int, int, int]) -> QScreen:
    """Écran qui contient le centre de la fenêtre."""
    center = QPoint((area[0] + area[2]) // 2, (area[1] + area[3]) // 2)
    for screen in QGuiApplication.screens():
        # Qt garde l'origine physique de chaque écran et ne réduit que sa taille.
        geometry = screen.geometry()
        physical = QRect(geometry.topLeft(), geometry.size() * screen.devicePixelRatio())
        if physical.contains(center):
            return screen
    return QGuiApplication.primaryScreen()
