"""Surveillance de la fenêtre active : un PDF ou un article s'y affiche-t-il ?"""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import Executor, Future
from functools import partial

from PySide6.QtCore import QObject, QTimer, Signal

from modules.article_reader.open_article import OpenArticle
from modules.article_reader.open_pdf import OpenPdf, ReaderWindow

logger = logging.getLogger(__name__)

_POLL_INTERVAL_MS = 700
# Au plus une minute entre deux recherches dans la même page.
_MAX_POLLS_BETWEEN_SEARCHES = 60_000 // _POLL_INTERVAL_MS

OpenDocument = OpenPdf | OpenArticle


class DocumentWatcher(QObject):
    """Signale le document au premier plan, et quand il ne l'est plus."""

    found = Signal(object, object)
    lost = Signal()

    _searched = Signal(object, object)

    def __init__(
        self,
        foreground: Callable[[], ReaderWindow | None],
        find: Callable[[ReaderWindow], OpenDocument | None],
        executor: Executor,
        parent: QObject | None = None,
    ) -> None:
        """Prépare la surveillance, inactive jusqu'à `start`.

        Args:
            foreground: Donne la fenêtre au premier plan. Immédiat.
            find: Cherche le document affiché dans une fenêtre. Peut être lent.
            executor: Fil unique où la recherche a lieu, hors du fil Qt.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._foreground, self._find = foreground, find
        self._executor = executor
        self._window: ReaderWindow | None = None
        self._document: OpenDocument | None = None
        # Regards portés sur la même page, et celui où chercher de nouveau.
        self._polls = self._next_search = 0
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
        window = self._foreground()
        if not _same_document(window, self._window):
            self._change_window(window)
        elif window is not None and self._window is not None and window.area != self._window.area:
            self._window = window
            if self._document is not None:
                self.found.emit(self._document, window)
        # Fenêtre réduite ou en cours de changement : rien à chercher.
        if self._window is None or self._document is not None:
            return
        if self._polls >= self._next_search and not self._searching:
            # Une page met un moment à charger, et l'article peut attendre derrière une
            # demande de cookies : on cherche encore, de moins en moins souvent.
            pause = min(self._polls // 2, _MAX_POLLS_BETWEEN_SEARCHES)
            self._next_search = self._polls + max(1, pause)
            self._searching = True
            future = self._executor.submit(self._find, self._window)
            future.add_done_callback(partial(self._publish, self._window))
        self._polls += 1

    def _change_window(self, window: ReaderWindow | None) -> None:
        had_document = self._document is not None
        self._window, self._document = window, None
        self._polls = self._next_search = 0
        if had_document:
            self.lost.emit()

    def _publish(self, window: ReaderWindow, future: Future[OpenDocument | None]) -> None:
        """Repasse sur le fil Qt (appelé depuis le fil de recherche)."""
        if future.cancelled():
            return
        error = future.exception()
        if error is not None:
            logger.warning("Recherche du document en échec : %s.", type(error).__name__)
        self._searched.emit(window, None if error is not None else future.result())

    def _on_searched(self, window: ReaderWindow, document: OpenDocument | None) -> None:
        self._searching = False
        if document is None or self._window is None or not _same_document(window, self._window):
            return
        self._document = document
        self.found.emit(document, self._window)


def _same_document(first: ReaderWindow | None, second: ReaderWindow | None) -> bool:
    """Même fenêtre et même titre : changer d'onglet ou de fichier change le titre."""
    if first is None or second is None:
        return first is second
    return first.window_id == second.window_id and first.title == second.title
