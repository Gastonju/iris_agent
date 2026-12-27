"""Fausse oreille et faux sons : ce que les tests des notes de cours partagent."""

from __future__ import annotations

import struct
import threading
from collections.abc import Sequence
from pathlib import Path
from threading import Event

from modules.tutor.ear import BYTES_PER_S, SAMPLE_BYTES
from modules.tutor.sound_queue import SoundQueue

_SENTENCE = (
    "Le taux de coupon verse des intérêts au prêteur chaque année, et le prix de l'obligation "
    "baisse quand le taux du marché monte."
)
_THREAD_WAIT_S = 5


def sound_of(seconds: float, loudness: float = 0.5) -> bytes:
    """Son continu, au format de l'oreille."""
    return struct.pack("<f", loudness) * int(seconds * BYTES_PER_S / SAMPLE_BYTES)


def wait_for_threads(*names: str) -> None:
    """Attend la fin de ces fils, sans laisser tourner Qt : ce qu'ils annoncent reste en attente."""
    for thread in threading.enumerate():
        if thread.name in names:
            thread.join(_THREAD_WAIT_S)
            assert not thread.is_alive(), thread.name


class FakeEar:
    """Écrit ce que le test a prévu, puis toujours la même phrase."""

    def __init__(self, *said: str | Exception, folder: Path | None = None) -> None:
        self._said = list(said)
        self._is_scripted = bool(said)
        self.directory = folder or Path()
        self.is_installed = True
        self.is_awake = False
        # Combien de morceaux à chaque fois.
        self.asked: list[int] = []
        # Le test peut la faire patienter.
        self.gate: Event | None = None

    def write_down(self, sounds: Sequence[bytes]) -> list[str]:
        self.is_awake = True
        if not sounds:
            return []
        assert all(sounds)
        self.asked.append(len(sounds))
        if self.gate is not None:
            self.gate.wait(5)
        return [self._next() for _ in sounds]

    def _next(self) -> str:
        if not self._is_scripted:
            return _SENTENCE
        said = self._said.pop(0) if self._said else ""
        if isinstance(said, Exception):
            raise said
        return said

    def rest(self) -> None:
        self.is_awake = False


class FakeSound:
    """Donne tout son son d'un coup, et ne finit que si le test ou l'élève le demande."""

    def __init__(self, seconds: float, *, duration_s: float = 0.0, name: str = "") -> None:
        self._seconds = seconds
        self.duration_s = duration_s
        self.name = name
        self.is_stopped = False
        self._queue: SoundQueue | None = None

    def start(self, queue: SoundQueue) -> None:
        self._queue = queue
        queue.add(sound_of(self._seconds))

    def end(self, *, failed: bool = False) -> None:
        assert self._queue is not None
        self._queue.end(failed=failed)

    def stop(self) -> None:
        self.is_stopped = True
        self.end()
