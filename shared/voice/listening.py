"""Écoute d'un texte ou d'un dialogue : fabrique la voix en avance et la joue."""

from __future__ import annotations

import logging
from bisect import bisect_right
from collections.abc import Sequence
from concurrent.futures import Executor, ThreadPoolExecutor
from threading import Event
from typing import Protocol

from PySide6.QtCore import QObject, QTimer, Signal

from shared.voice.sound_output import SoundOutput
from shared.voice.voice import SAMPLE_BYTES, SAMPLE_RATE, Line, VoiceError

logger = logging.getLogger(__name__)

_BYTES_PER_S = SAMPLE_RATE * SAMPLE_BYTES
_FEED_INTERVAL_MS = 50
# Mesuré sur la voix d'Iris. Sert à annoncer la durée avant d'avoir le son.
_S_PER_CHAR = 0.065


class Speaker(Protocol):
    """Voix utilisée par le lecteur (voir `Voice`)."""

    def say(self, line: Line, language: str, cancelled: Event) -> bytes:
        """Fabrique le son d'une réplique."""
        ...


class Listening(QObject):
    """Lecture à voix haute d'un texte, qu'on met en pause et qu'on reprend."""

    # Position, durée ou état : la barre doit se redessiner.
    changed = Signal()

    _made = Signal(bytes)
    _ended = Signal(bool)

    def __init__(
        self,
        lines: Sequence[Line],
        language: str,
        speaker: Speaker,
        *,
        output: SoundOutput | None = None,
        executor: Executor | None = None,
        parent: QObject | None = None,
    ) -> None:
        """Prépare l'écoute. Rien n'est fabriqué avant `toggle` ou `prepare`.

        Args:
            lines: Ce qu'il faut dire, dans l'ordre.
            language: Langue du texte.
            speaker: Voix.
            output: Sortie du son (haut-parleurs par défaut).
            executor: Exécution de la voix, hors du fil Qt.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._lines, self._language, self._speaker = tuple(lines), language, speaker
        self._output = output or SoundOutput()
        self._executor = executor or ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="iris-voice"
        )
        self._cancelled = Event()
        self._sound = bytearray()
        # Où finit chaque réplique déjà prête, en octets.
        self._ends: list[int] = []
        self._sent = 0
        self._is_making = False
        self.is_playing = False
        self.has_failed = False
        self._timer = QTimer(self)
        self._timer.setInterval(_FEED_INTERVAL_MS)
        self._timer.timeout.connect(self._feed)
        self._made.connect(self._on_made)
        self._ended.connect(self._on_ended)

    @property
    def position_s(self) -> float:
        """Secondes déjà entendues."""
        return max(0, self._sent - self._output.waiting) / _BYTES_PER_S

    @property
    def duration_s(self) -> float:
        """Durée totale, estimée tant que toutes les phrases ne sont pas prêtes."""
        ready, missing = self._lines[: len(self._ends)], self._lines[len(self._ends) :]
        ready_chars = _chars(ready)
        rate = (self._ready_s - _silence_s(ready)) / ready_chars if ready_chars else _S_PER_CHAR
        return self._ready_s + rate * _chars(missing) + _silence_s(missing)

    @property
    def current(self) -> int | None:
        """Rang de la réplique entendue, `None` avant le début et après la fin."""
        heard = max(0, self._sent - self._output.waiting)
        if not heard and not self.is_playing:
            return None
        return min(bisect_right(self._ends, heard), len(self._lines) - 1)

    @property
    def sound(self) -> bytes:
        """Tout le son déjà prêt."""
        return bytes(self._sound)

    @property
    def is_waiting(self) -> bool:
        """L'utilisateur attend le son : la prochaine phrase n'est pas prête."""
        return self.is_playing and not self.is_complete and self.position_s >= self._ready_s

    @property
    def _ready_s(self) -> float:
        return len(self._sound) / _BYTES_PER_S

    @property
    def ready_share(self) -> float:
        """Part du son déjà prête, de 0 à 1."""
        return self._ready_s / self.duration_s if self._lines else 1.0

    @property
    def is_complete(self) -> bool:
        """Tout le son est prêt."""
        return len(self._ends) == len(self._lines)

    def toggle(self) -> None:
        """Lance, met en pause ou reprend."""
        if self.is_playing:
            self._pause()
        else:
            self._play()
        self.changed.emit()

    def seek(self, fraction: float) -> None:
        """Va à cet endroit du texte, au plus loin là où la voix est prête."""
        target = int(min(max(fraction, 0.0), 1.0) * self.duration_s * SAMPLE_RATE) * SAMPLE_BYTES
        was_playing = self.is_playing
        self._pause()
        self._sent = min(target, len(self._sound))
        if was_playing:
            self._play()
        self.changed.emit()

    def pause(self) -> None:
        """Coupe le son. La suite continue de se préparer."""
        if self.is_playing:
            self.toggle()

    def prepare(self) -> None:
        """Fabrique tout le son, sans le jouer."""
        if not self._is_making and not self.is_complete:
            self.has_failed = False
            self._is_making = True
            self._executor.submit(self._make, self._lines[len(self._ends) :])

    def stop(self) -> None:
        """Coupe le son et abandonne les phrases restantes. À appeler avant de l'oublier."""
        self._cancelled.set()
        self._pause()
        self._executor.shutdown(wait=False)

    def _play(self) -> None:
        self.has_failed = not self._output.open()
        if self.has_failed:
            logger.warning("Aucun haut-parleur utilisable.")
            return
        self.is_playing = True
        self._timer.start()
        self.prepare()

    def _pause(self) -> None:
        self._timer.stop()
        # Ce qui n'a pas été entendu sera renvoyé à la reprise.
        self._sent = max(0, self._sent - self._output.waiting)
        self._output.close()
        self.is_playing = False

    def _make(self, lines: Sequence[Line]) -> None:
        """Hors du fil Qt."""
        try:
            for line in lines:
                sound = self._speaker.say(line, self._language, self._cancelled)
                if self._cancelled.is_set():
                    return
                self._made.emit(sound + _silence(line.pause_s))
        except VoiceError as error:
            logger.warning("Voix en échec : %s.", error)
            self._ended.emit(False)
        else:
            self._ended.emit(True)

    def _on_made(self, sound: bytes) -> None:
        self._sound += sound
        self._ends.append(len(self._sound))
        self.changed.emit()

    def _on_ended(self, succeeded: bool) -> None:
        self._is_making = False
        if not succeeded and not self._cancelled.is_set():
            self._pause()
            self.has_failed = True
            self.changed.emit()

    def _feed(self) -> None:
        if not self._output.is_working:
            self._pause()
        self._sent += self._output.write(bytes(self._sound[self._sent : self._sent + _BYTES_PER_S]))
        is_heard = self._sent == len(self._sound) and self._output.waiting == 0
        if self.is_playing and self.is_complete and is_heard:
            self._pause()
            self._sent = 0
        self.changed.emit()


def _chars(lines: Sequence[Line]) -> int:
    return sum(len(line.text) for line in lines)


def _silence_s(lines: Sequence[Line]) -> float:
    return sum(line.pause_s for line in lines)


def _silence(seconds: float) -> bytes:
    return bytes(int(seconds * SAMPLE_RATE) * SAMPLE_BYTES)
