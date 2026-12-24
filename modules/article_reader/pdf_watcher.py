"""Surveillance de la fenêtre active : un PDF s'y affiche-t-il ?"""

from __future__ import annotations

import logging
from concurrent.futures import Executor, Future
from functools import partial

from PySide6.QtCore import QObject, QTimer, Signal

from modules.article_reader.open_pdf import OpenPdf, PdfWindows, ReaderWindow

logger = logging.getLogger(__name__)

_POLL_INTERVAL_MS = 700
# Une page met un moment à charger, et un navigateur à se réveiller.
_MAX_SEARCHES = 6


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
