"""Son d'un cours en attente d'être écrit : un fil l'apporte, un autre l'emporte par morceaux."""

from __future__ import annotations

import time
from collections.abc import Callable
from threading import Condition, Event
from typing import Protocol

from modules.tutor.ear import BYTES_PER_S, PIECE_S, SAMPLE_BYTES, pieces_at_once

# Rien n'arrive plus : la vidéo est en pause, la fin de la phrase n'attend pas la suite.
_PAUSE_S = 2.0
_WAIT_S = 0.25
_PIECE_BYTES = PIECE_S * BYTES_PER_S
# Son gardé d'avance : dix minutes, soit 38 Mo.
_MAX_WAITING_S = 600
# Un morceau est coupé là où la voix se tait, à ce pas près.
_FRAME_S = 0.2


class SoundQueue:
    """Le même objet sert aux deux fils."""

    def __init__(self, now: Callable[[], float] = time.monotonic) -> None:
        """Prépare une file vide.

        Args:
            now: Horloge, en secondes.
        """
        self._now = now
        self._sound = bytearray()
        self._changed = Condition()
        self._last_s = now()
        self._is_ended = False
        self.received_s = 0.0
        # La source n'a pas pu donner son son (fichier illisible, aucun haut-parleur).
        self.has_failed = False

    @property
    def is_full(self) -> bool:
        """La source doit attendre."""
        return len(self._sound) >= _MAX_WAITING_S * BYTES_PER_S

    @property
    def is_quiet(self) -> bool:
        """Rien n'est arrivé depuis un moment."""
        return self._now() - self._last_s >= _PAUSE_S

    def add(self, sound: bytes) -> None:
        """Apporte la suite."""
        with self._changed:
            self._sound += sound
            self.received_s += len(sound) / BYTES_PER_S
            self._last_s = self._now()
            self._changed.notify()

    def end(self, *, failed: bool = False) -> None:
        """Plus rien n'arrivera. Ce qui attend encore sera écrit."""
        with self._changed:
            self._is_ended = True
            self.has_failed = self.has_failed or failed
            self._changed.notify()

    def take(self, cancelled: Event) -> list[bytes]:
        """Prochains morceaux, coupés entre deux mots. Bloquant.

        Returns:
            Plusieurs morceaux si le son attend déjà. Aucun quand tout a été emporté, ou si
            `cancelled` est levé.
        """
        with self._changed:
            while not cancelled.is_set():
                pieces = self._ready_pieces()
                if pieces or self._is_ended:
                    return pieces
                self._changed.wait(_WAIT_S)
        return []

    def _ready_pieces(self) -> list[bytes]:
        is_over = self._is_ended or self.is_quiet
        pieces: list[bytes] = []
        while len(pieces) < pieces_at_once() and (
            len(self._sound) >= _PIECE_BYTES or (is_over and self._sound)
        ):
            pieces.append(self._cut(is_over))
        return pieces

    def _cut(self, is_over: bool) -> bytes:
        piece = bytes(self._sound[:_PIECE_BYTES])
        if not is_over or len(piece) < len(self._sound):
            piece = piece[: _quietest(piece)]
        del self._sound[: len(piece)]
        return piece


class SoundSource(Protocol):
    """D'où vient le son d'un cours : un fichier, ou ce que joue l'ordinateur."""

    @property
    def duration_s(self) -> float:
        """Durée totale, 0 si elle n'est pas connue."""
        ...

    def start(self, queue: SoundQueue) -> None:
        """Commence à remplir la file."""
        ...

    def stop(self) -> None:
        """Arrête, et termine la file."""
        ...


def _quietest(sound: bytes) -> int:
    """Où couper, en octets : l'instant le plus calme de la seconde moitié."""
    import numpy

    points = numpy.frombuffer(sound, numpy.float32)
    frame = int(_FRAME_S * BYTES_PER_S) // SAMPLE_BYTES
    frames = points[: len(points) // frame * frame].reshape(-1, frame)
    loudness = numpy.square(frames).mean(axis=1)
    half = len(loudness) // 2
    # Le dernier des plus calmes : un silence complet ne doit pas raccourcir le morceau.
    calm = half + numpy.flatnonzero(loudness[half:] == loudness[half:].min())[-1]
    return (int(calm) * frame + frame // 2) * SAMPLE_BYTES
