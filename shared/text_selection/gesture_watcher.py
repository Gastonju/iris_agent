"""Repère le geste de sélection (cliquer, glisser, relâcher) dans toutes les fenêtres."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal

from shared.text_selection.pointer import PointerReader
from shared.text_selection.selection import DragGesture, ScreenPoint

_POLL_INTERVAL_MS = 30
# En dessous, c'est un clic dont la main a un peu bougé.
_MIN_DRAG_PX = 12


class GestureWatcher(QObject):
    """Émet `pressed` à chaque clic et `dragged` (`DragGesture`) à la fin d'un glissement."""

    pressed = Signal()
    dragged = Signal(object)

    def __init__(self, pointer: PointerReader, parent: QObject | None = None) -> None:
        """Prépare la surveillance, inactive jusqu'à `start`.

        Args:
            pointer: Lecture de l'état de la souris.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._pointer = pointer
        self._press: ScreenPoint | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_INTERVAL_MS)
        self._timer.timeout.connect(self.poll)

    def start(self) -> None:
        """Démarre la surveillance."""
        self._timer.start()

    def stop(self) -> None:
        """Arrête la surveillance et oublie le geste en cours."""
        self._timer.stop()
        self._press = None

    def poll(self) -> None:
        """Compare l'état de la souris au précédent."""
        state = self._pointer.state()
        if state is None:
            return
        if state.pressed:
            if self._press is None:
                self._press = state.position
                self.pressed.emit()
            return
        press, self._press = self._press, None
        if press is not None and _distance(press, state.position) >= _MIN_DRAG_PX:
            self.dragged.emit(DragGesture(press=press, release=state.position))


def _distance(a: ScreenPoint, b: ScreenPoint) -> int:
    return max(abs(a.x - b.x), abs(a.y - b.y))
