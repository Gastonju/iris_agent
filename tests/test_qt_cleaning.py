"""La protection de `conftest.py` : un objet Qt abandonné ne plante pas les tests suivants."""

from __future__ import annotations

import weakref
from threading import Thread

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

# Assez pour que Python fasse son ménage plusieurs fois, s'il en a le droit.
_MANY = 300_000


class _Abandoned(QObject):
    """Se tient lui-même : seul le ménage de Python peut le détruire."""

    def __init__(self) -> None:
        super().__init__()
        self._me = self
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(60_000)

    def _tick(self) -> None:
        """Rien à faire : la minuterie doit seulement tourner."""


def test_a_working_thread_never_throws_a_qt_object_away(qt_app: QApplication) -> None:
    del qt_app
    abandoned = [weakref.ref(_Abandoned()) for _ in range(20)]
    thread = Thread(target=lambda: [[number] for number in range(_MANY)])
    thread.start()
    thread.join()
    assert all(one() is not None for one in abandoned)
