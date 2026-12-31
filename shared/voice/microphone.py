"""Le micro de l'ordinateur, au format de l'oreille d'Iris.

Le son reste en mémoire, le temps d'être écrit : jamais sur le disque ni sur Internet.
`QtMultimedia` n'est chargé qu'à la première écoute : sous Linux, il demande des bibliothèques du
système, et Iris doit démarrer sans elles.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QIODevice, QObject

from shared.voice.ear import SAMPLE_BYTES, SAMPLE_RATE

if TYPE_CHECKING:
    from PySide6.QtMultimedia import QAudioDevice, QAudioSource

logger = logging.getLogger(__name__)


class SoundSink(Protocol):
    """Ce qui reçoit le son. Une `SoundQueue` en est un."""

    @property
    def received_s(self) -> float:
        """Durée du son déjà reçu."""
        ...

    def add(self, sound: bytes) -> None:
        """Apporte la suite."""
        ...

    def end(self, *, failed: bool = False) -> None:
        """Plus rien n'arrivera."""
        ...


class Microphone(QObject):
    """Voir `SoundSource`. Sert autant de fois qu'on veut, toujours depuis le fil Qt."""

    duration_s = 0.0

    def __init__(self, parent: QObject | None = None) -> None:
        """Prépare le micro, sans l'ouvrir."""
        super().__init__(parent)
        self._source: QAudioSource | None = None
        self._sound: QIODevice | None = None
        self._queue: SoundSink | None = None
        self._channels = 1
        # Aucun micro utilisable, ou le système en refuse l'accès.
        self.is_missing = False

    def start(self, queue: SoundSink) -> None:
        """Voir `SoundSource.start`. Le système montre lui-même que le micro est ouvert."""
        self._queue = queue
        was_missing, self.is_missing = self.is_missing, not self._open()
        if self.is_missing:
            if not was_missing:
                logger.info("Aucun micro utilisable.")
            self._close(failed=True)

    def stop(self) -> None:
        """Voir `SoundSource.stop`."""
        self._read()
        self._close(failed=False)

    def _open(self) -> bool:
        device = _default_microphone()
        if device is None:
            return False
        from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QtAudio

        self._channels = max(1, device.minimumChannelCount())
        sound_format = QAudioFormat()
        sound_format.setSampleRate(SAMPLE_RATE)
        sound_format.setChannelCount(self._channels)
        sound_format.setSampleFormat(QAudioFormat.SampleFormat.Float)
        if not device.isFormatSupported(sound_format):
            return False
        self._source = QAudioSource(device, sound_format, self)
        self._sound = self._source.start()
        if self._sound is None or self._source.error() != QtAudio.Error.NoError:
            return False
        self._source.stateChanged.connect(self._on_state)
        self._sound.readyRead.connect(self._read)
        return True

    def _read(self) -> None:
        if self._sound is None or self._queue is None:
            return
        sound = bytes(self._sound.readAll().data())
        if sound:
            self._queue.add(_one_channel(sound, self._channels))

    def _on_state(self) -> None:
        """Micro débranché en cours de route : ce qui a été dit s'écrit quand même."""
        from PySide6.QtMultimedia import QtAudio

        if self._source is not None and self._source.error() != QtAudio.Error.NoError:
            logger.info("Micro perdu.")
            self._close(failed=self._queue is None or not self._queue.received_s)

    def _close(self, *, failed: bool) -> None:
        source, self._source, self._sound = self._source, None, None
        if source is not None:
            source.stop()
            source.deleteLater()
        queue, self._queue = self._queue, None
        if queue is not None:
            queue.end(failed=failed)


def _default_microphone() -> QAudioDevice | None:
    """Le micro choisi dans le système, `None` s'il n'y en a pas."""
    try:
        from PySide6.QtMultimedia import QMediaDevices
    except ImportError:
        return None
    device = QMediaDevices.defaultAudioInput()
    return None if device.isNull() else device


def _one_channel(sound: bytes, channels: int) -> bytes:
    """Mélange les voies d'un micro qui en a plusieurs."""
    if channels == 1:
        return sound
    import numpy

    points = numpy.frombuffer(sound[: len(sound) // SAMPLE_BYTES * SAMPLE_BYTES], numpy.float32)
    whole = len(points) // channels * channels
    mixed = points[:whole].reshape(-1, channels).mean(axis=1, dtype=numpy.float32)
    return bytes(mixed.tobytes())
