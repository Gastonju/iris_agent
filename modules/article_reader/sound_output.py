"""Envoi du son aux haut-parleurs.

`QtMultimedia` n'est chargé qu'à la première écoute : sous Linux, il demande des
bibliothèques du système, et Iris doit démarrer sans elles.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QIODevice

from modules.article_reader.voice import SAMPLE_BYTES, SAMPLE_RATE

if TYPE_CHECKING:
    from PySide6.QtMultimedia import QAudioSink

# Une demi-seconde d'avance : l'interface peut être occupée sans couper la voix.
_BUFFER_BYTES = SAMPLE_RATE * SAMPLE_BYTES // 2


class SoundOutput:
    """Haut-parleurs choisis dans le système, au format de la voix d'Iris."""

    def __init__(self) -> None:
        """Prépare la sortie, fermée."""
        self._sink: QAudioSink | None = None
        self._device: QIODevice | None = None

    def open(self) -> bool:
        """Ouvre la sortie. Faux si l'ordinateur n'a pas de haut-parleurs utilisables."""
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices

        self.close()
        sound_format = QAudioFormat()
        sound_format.setSampleRate(SAMPLE_RATE)
        sound_format.setChannelCount(1)
        sound_format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        speakers = QMediaDevices.defaultAudioOutput()
        if speakers.isNull() or not speakers.isFormatSupported(sound_format):
            return False
        self._sink = QAudioSink(speakers, sound_format)
        self._sink.setBufferSize(_BUFFER_BYTES)
        self._device = self._sink.start()
        return self.is_working

    @property
    def is_working(self) -> bool:
        """Faux si la sortie est fermée, ou perdue (casque débranché)."""
        if self._sink is None:
            return False
        from PySide6.QtMultimedia import QtAudio

        # Manquer de son un instant n'est pas une panne : la phrase suivante arrive.
        return self._sink.error() in (QtAudio.Error.NoError, QtAudio.Error.UnderrunError)

    def write(self, sound: bytes) -> int:
        """Envoie le début de `sound`, selon la place libre. Rend le nombre d'octets pris."""
        if self._sink is None or self._device is None:
            return 0
        room = self._sink.bytesFree() // SAMPLE_BYTES * SAMPLE_BYTES
        return max(0, int(self._device.write(sound[:room]))) if room and sound else 0

    @property
    def waiting(self) -> int:
        """Nombre d'octets pris mais pas encore entendus."""
        return 0 if self._sink is None else self._sink.bufferSize() - self._sink.bytesFree()

    def close(self) -> None:
        """Coupe le son tout de suite."""
        if self._sink is not None:
            self._sink.reset()
            self._sink.deleteLater()
        self._sink = self._device = None
