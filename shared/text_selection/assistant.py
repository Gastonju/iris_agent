"""Relie le geste de sélection, la lecture du texte et la barre.

Un seul `SelectionAssistant` pour toute l'app : les modules y ajoutent leurs
boutons, sans connaître ni les autres modules ni la façon dont le texte est lu.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from functools import partial
from typing import Protocol

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication

from shared.text_selection.clipboard_copy import SelectionCopier
from shared.text_selection.gesture_watcher import GestureWatcher
from shared.text_selection.pointer import PointerReader, pointer_reader
from shared.text_selection.reader import SelectionReader, selection_reader
from shared.text_selection.selection import (
    DragGesture,
    Selection,
    SelectionAction,
    SelectionReading,
)
from shared.text_selection.selection_bar import SelectionBar

logger = logging.getLogger(__name__)

_MIN_TEXT_CHARS = 3
_UNREADABLE_MESSAGE = "Je n'arrive pas à lire ce texte."
_PDF_TITLE_MARK = ".pdf"
# Lecteurs PDF dont le titre de fenêtre n'affiche pas toujours le nom du fichier.
_PDF_READER_PROCESSES: frozenset[str] = frozenset(
    {
        "acrobat.exe",
        "acrord32.exe",
        "foxitpdfreader.exe",
        "foxitreader.exe",
        "pdfxedit.exe",
        "sumatrapdf.exe",
    }
)


class ForegroundWindow(Protocol):
    """Fenêtre au premier plan, telle que fournie par la racine de composition."""

    @property
    def process_name(self) -> str:
        """Nom du programme."""
        ...

    @property
    def title(self) -> str:
        """Titre de la fenêtre."""
        ...


class SelectionAssistant(QObject):
    """Affiche la barre après une sélection et transmet le texte à l'action choisie."""

    _reading_ready = Signal(int, object)

    def __init__(
        self,
        foreground_window: Callable[[], ForegroundWindow | None],
        parent: QObject | None = None,
        *,
        pointer: PointerReader | None = None,
        reader: SelectionReader | None = None,
        copier: SelectionCopier | None = None,
        executor: Executor | None = None,
    ) -> None:
        """Prépare l'assistant, inactif jusqu'à `start`.

        Args:
            foreground_window: Lecture de la fenêtre au premier plan.
            parent: Parent Qt, le cas échéant.
            pointer: Lecture de la souris (selon l'OS par défaut).
            reader: Lecture de la sélection (selon l'OS par défaut).
            copier: Copie de secours.
            executor: Exécution de la lecture hors du fil Qt. Un seul fil : UI
                Automation doit toujours être appelé depuis le même.
        """
        super().__init__(parent)
        self._foreground_window = foreground_window
        self._reader = reader if reader is not None else selection_reader()
        self._copier = copier if copier is not None else SelectionCopier(self)
        self._executor = (
            executor
            if executor is not None
            else ThreadPoolExecutor(max_workers=1, thread_name_prefix="iris-selection")
        )
        self._bar = SelectionBar()
        self._bar.action_clicked.connect(self._on_action)
        self._watcher = GestureWatcher(
            pointer if pointer is not None else pointer_reader(), parent=self
        )
        self._watcher.pressed.connect(self._on_pressed)
        self._watcher.dragged.connect(self._on_dragged)
        self._reading_ready.connect(self._on_reading)
        self._actions: list[SelectionAction] = []
        # Une lecture finie après un nouveau clic porte un ancien numéro : ignorée.
        self._gesture_id = 0
        self._anchor = QCursor.pos()
        self._selection: Selection | None = None
        self._window_id = 0

    @property
    def bar(self) -> SelectionBar:
        """Barre partagée par tous les modules."""
        return self._bar

    def add_action(self, action: SelectionAction) -> None:
        """Ajoute un bouton à la barre, à la suite des précédents."""
        self._actions.append(action)

    def start(self) -> None:
        """Commence à observer les sélections."""
        self._executor.submit(self._reader.prepare)
        self._watcher.start()

    def stop(self) -> None:
        """Arrête d'observer, ferme la barre et oublie le texte lu."""
        self._watcher.stop()
        self._forget()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _forget(self) -> None:
        self._gesture_id += 1
        self._selection = None
        self._bar.hide()

    def _on_pressed(self) -> None:
        if not self._bar.contains(QCursor.pos()):
            self._forget()

    def _on_dragged(self, gesture: DragGesture) -> None:
        position = QCursor.pos()
        if not self._actions or QApplication.widgetAt(position) is not None:
            return
        self._gesture_id += 1
        self._anchor = position
        self._window_id = self._reader.foreground_window_id()
        future = self._executor.submit(self._reader.read, gesture)
        future.add_done_callback(partial(self._publish_reading, self._gesture_id))

    def _publish_reading(self, gesture_id: int, future: Future[SelectionReading]) -> None:
        """Repasse sur le fil Qt (appelé depuis le fil de lecture)."""
        if future.cancelled():
            return
        error = future.exception()
        if error is not None:
            logger.warning("Lecture de la sélection en échec : %s.", type(error).__name__)
            return
        self._reading_ready.emit(gesture_id, future.result())

    def _on_reading(self, gesture_id: int, reading: SelectionReading) -> None:
        if gesture_id != self._gesture_id:
            return
        text = (reading.text or "").strip()
        if reading.text is None or (reading.in_pdf and not text):
            self._offer_copy(in_pdf=reading.in_pdf)
            return
        if len(text) < _MIN_TEXT_CHARS:
            return
        self._selection = Selection(text)
        self._show_bar()

    def _offer_copy(self, *, in_pdf: bool) -> None:
        """Texte inaccessible : dans un PDF, propose la barre et copiera au clic."""
        window = self._foreground_window()
        if in_pdf or (window is not None and _is_pdf_reader(window)):
            self._show_bar()

    def _show_bar(self) -> None:
        self._bar.show_actions([action.label for action in self._actions], self._anchor)

    def _on_action(self, index: int) -> None:
        action = self._actions[index]
        if self._selection is not None:
            selection = self._selection
            self._forget()
            action.handler(selection)
            return
        if self._reader.foreground_window_id() != self._window_id:
            # Le raccourci partirait dans une autre application que celle lue.
            self._bar.show_message(_UNREADABLE_MESSAGE)
            return
        self._copier.copy(partial(self._on_copied, action))

    def _on_copied(self, action: SelectionAction, text: str) -> None:
        if not text.strip():
            self._bar.show_message(_UNREADABLE_MESSAGE)
            return
        self._forget()
        action.handler(Selection(text.strip()))


def _is_pdf_reader(window: ForegroundWindow) -> bool:
    return (
        window.process_name.lower() in _PDF_READER_PROCESSES
        or _PDF_TITLE_MARK in window.title.lower()
    )
