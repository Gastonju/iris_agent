"""Son d'un enregistrement ou d'une vidéo de l'élève, lu avec le décodeur de Qt.

`QtMultimedia` n'est chargé qu'au premier fichier : sous Linux, il demande des bibliothèques du
système, et Iris doit démarrer sans elles.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, QTimer, QUrl

from modules.tutor.ear import SAMPLE_RATE
from modules.tutor.sound_queue import SoundQueue

if TYPE_CHECKING:
    from PySide6.QtMultimedia import QAudioDecoder

logger = logging.getLogger(__name__)

_RETRY_MS = 1000


class Recording(QObject):
    """Voir `SoundSource`. Le décodeur attend quand la file est pleine."""

    def __init__(self, path: Path, parent: QObject | None = None) -> None:
        """Retient le fichier, sans l'ouvrir."""
        super().__init__(parent)
        self._path = path
        self._decoder: QAudioDecoder | None = None
        self._queue: SoundQueue | None = None
        self._duration_ms = 0

    @property
    def duration_s(self) -> float:
        """Voir `SoundSource.duration_s`."""
        return self._duration_ms / 1000

    def start(self, queue: SoundQueue) -> None:
        """Voir `SoundSource.start`. À appeler depuis le fil Qt."""
        from PySide6.QtMultimedia import QAudioDecoder, QAudioFormat

        self._queue = queue
        sound_format = QAudioFormat()
        sound_format.setSampleRate(SAMPLE_RATE)
        sound_format.setChannelCount(1)
        sound_format.setSampleFormat(QAudioFormat.SampleFormat.Float)
        self._decoder = QAudioDecoder(self)
        self._decoder.setAudioFormat(sound_format)
        self._decoder.setSource(QUrl.fromLocalFile(str(self._path)))
        self._decoder.durationChanged.connect(self._on_duration)
        self._decoder.bufferReady.connect(self._read)
        self._decoder.finished.connect(self.stop)
        self._decoder.error.connect(self._on_error)
        self._decoder.start()

    def stop(self) -> None:
        """Voir `SoundSource.stop`."""
        decoder, self._decoder = self._decoder, None
        if decoder is None or self._queue is None:
            return
        decoder.stop()
        decoder.deleteLater()
        # Une vidéo sans piste sonore se lit jusqu'au bout sans rien donner.
        self._queue.end(failed=self._queue.received_s == 0)

    def _on_duration(self, duration_ms: int) -> None:
        # Le décodeur annonce -1 une fois le fichier fini.
        self._duration_ms = max(self._duration_ms, duration_ms)

    def _read(self) -> None:
        if self._decoder is None or self._queue is None:
            return
        if self._queue.is_full:
            # Tant que ce son n'est pas pris, le décodeur n'en prépare pas d'autre.
            QTimer.singleShot(_RETRY_MS, self, self._read)
            return
        self._queue.add(bytes(self._decoder.read().constData()))

    def _on_error(self, error: QAudioDecoder.Error) -> None:
        # Pas le message de Qt : il contient le nom du fichier.
        logger.info("Enregistrement illisible : %s.", error.name)
        self.stop()
