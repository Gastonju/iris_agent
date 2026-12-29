"""Parler à Iris au lieu d'écrire, et l'entendre poser ses questions. Tout reste sur ce PC.

Le micro ne s'ouvre qu'au clic, une demi-minute au plus. Rien n'est confirmé à la voix : ce qui est
entendu devient une demande, comme si elle avait été écrite. Et rien ne part sans un clic : quand
Iris arrête d'écouter toute seule, la personne relit d'abord.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from threading import Thread
from typing import Protocol

from PySide6.QtCore import QObject, QTimer, Signal

from shared.app_settings import SettingsStore
from shared.i18n import translator
from shared.launcher.actions_controls import VoiceState
from shared.voice.ear import Ear
from shared.voice.ear_download import EAR_SIZE_MB, EarDownload
from shared.voice.listening import Listening
from shared.voice.microphone import Microphone
from shared.voice.note_taker import NotesState, NoteTaker
from shared.voice.sound_queue import SoundQueue
from shared.voice.spoken_text import spoken
from shared.voice.voice import Line, Voice

logger = logging.getLogger(__name__)

_MAX_LISTENING_MS = 30_000
# Le modèle prend un gigaoctet, et quelques secondes à charger : gardé entre deux demandes proches.
_REST_AFTER_MS = 2 * 60_000
_SPEAKS_SETTING = "actions_speaks"


class _Source(Protocol):
    """Un `SoundSource` qui sait dire qu'il n'y a pas de micro."""

    is_missing: bool

    @property
    def duration_s(self) -> float: ...

    def start(self, queue: SoundQueue) -> None: ...

    def stop(self) -> None: ...


class VoiceRequest(QObject):
    """Voir `VoiceControls`."""

    changed = Signal()
    # Ce que la personne a dit, une fois l'écoute finie d'un clic.
    heard = Signal(str)

    def __init__(
        self,
        settings: SettingsStore,
        parent: QObject | None = None,
        *,
        ear: Ear | None = None,
        voice: Voice | None = None,
        microphone: _Source | None = None,
        listening_to: Callable[[str, str, Voice], Listening] | None = None,
    ) -> None:
        """Prépare la voix : rien n'est ouvert ni chargé.

        Args:
            settings: Où retenir si Iris parle.
            parent: Parent Qt, le cas échéant.
            ear: Oreille d'Iris.
            voice: Voix d'Iris.
            microphone: Micro, encore fermé.
            listening_to: Prépare la lecture d'un texte dans une langue.
        """
        super().__init__(parent)
        self._settings = settings
        self._ear, self._voice = ear or Ear(), voice or Voice()
        self._microphone = microphone or Microphone(self)
        self._listening_to = listening_to or _listening_to
        self._download = EarDownload(self._ear, parent=self)
        self._download.changed.connect(self._on_download)
        self._notes: NoteTaker | None = None
        self._speech: Listening | None = None
        self._problem: VoiceState | None = None
        # Terminé d'un clic : ce qui est dit part. Sinon, `_unsent` attend d'être relu.
        self._is_sent = False
        self._unsent = ""
        self._limit = _timer(self, _MAX_LISTENING_MS, self._stop_listening)
        self._rest_soon = _timer(self, _REST_AFTER_MS, self._rest)

    @property
    def state(self) -> VoiceState:
        """Voir `VoiceControls.state`."""
        if self._notes is not None:
            return VoiceState.WRITING if self._notes.is_finishing else VoiceState.LISTENING
        if self._download.share is not None:
            return VoiceState.DOWNLOADING
        if self._unsent:
            return VoiceState.HEARD
        if self._problem is not None:
            return self._problem
        return VoiceState.READY if self._ear.is_installed else VoiceState.NOT_INSTALLED

    @property
    def text(self) -> str:
        """Voir `VoiceControls.text`."""
        return self._unsent if self._notes is None else " ".join(self._notes.text.split())

    @property
    def download_share(self) -> float:
        """Voir `VoiceControls.download_share`."""
        return self._download.share or 0.0

    @property
    def download_mb(self) -> int:
        """Voir `VoiceControls.download_mb`."""
        return EAR_SIZE_MB

    def download(self) -> None:
        """Voir `VoiceControls.download`."""
        self._problem = None
        if self._ear.is_installed:
            # Le Tutor l'a téléchargée entre-temps : l'écran l'apprend.
            self.changed.emit()
        else:
            self._download.start()

    def listen(self) -> None:
        """Voir `VoiceControls.listen`. Sans l'oreille, propose de nouveau de la télécharger."""
        if self._notes is not None or self._download.share is not None:
            return
        self._problem, self._is_sent, self._unsent = None, False, ""
        if self._ear.is_installed:
            self._hush()
            self._rest_soon.stop()
            self._notes = NoteTaker(self._microphone, self._ear, self)
            self._notes.changed.connect(self._on_notes)
            self._notes.start()
            self._limit.start()
            if self._microphone.is_missing:
                self._end(VoiceState.NO_MICROPHONE)
        self.changed.emit()

    def finish(self) -> None:
        """Voir `VoiceControls.finish`."""
        if self._notes is not None and not self._notes.is_finishing:
            self._is_sent = True
            self._stop_listening()

    def take(self) -> str:
        """Voir `VoiceControls.take`."""
        text, self._unsent = self._unsent, ""
        if text:
            self.changed.emit()
        return text

    def cancel(self) -> None:
        """Voir `VoiceControls.cancel`. Iris se tait, et un téléchargement reprendra plus tard."""
        self._download.stop()
        self._end(None)
        self._hush()
        self.changed.emit()

    @property
    def can_speak(self) -> bool:
        """Voir `VoiceControls.can_speak`."""
        return self._voice.speaks(translator.language)

    @property
    def speaks(self) -> bool:
        """Voir `VoiceControls.speaks`."""
        return self._settings.get(_SPEAKS_SETTING) is True

    def set_speaks(self, speaks: bool) -> None:
        """Voir `VoiceControls.set_speaks`."""
        self._settings.set(_SPEAKS_SETTING, speaks)
        if not speaks:
            self._hush()
        self.changed.emit()

    def say(self, text: str) -> None:
        """Lit un texte à voix haute, si la personne l'a demandé et si le micro est fermé."""
        self._hush()
        words = spoken(text, translator.language)
        if words and self.speaks and self.can_speak and self._notes is None:
            self._speech = self._listening_to(words, translator.language, self._voice)
            self._speech.setParent(self)
            self._speech.toggle()

    def _hush(self) -> None:
        speech, self._speech = self._speech, None
        if speech is not None:
            speech.stop()
            speech.deleteLater()

    def _on_download(self) -> None:
        if self._download.has_failed:
            self._problem = VoiceState.FAILED
        self.changed.emit()

    def _stop_listening(self) -> None:
        """N'écoute plus. Ce qui a été dit finit de s'écrire."""
        self._limit.stop()
        if self._notes is not None:
            self._notes.finish()
            self.changed.emit()

    def _on_notes(self) -> None:
        if self._notes is None:
            return
        if self._notes.state is NotesState.WRITING:
            self.changed.emit()
            return
        text = self.text
        # Un micro perdu en route n'efface pas ce qui a déjà été entendu.
        self._end(None if text else VoiceState.FAILED)
        if self._is_sent and text:
            self.changed.emit()
            self.heard.emit(text)
        else:
            self._unsent = text
            self.changed.emit()

    def _end(self, problem: VoiceState | None) -> None:
        """Ferme le micro et oublie ce qui a été dit."""
        self._limit.stop()
        self._problem, self._unsent = problem, ""
        notes, self._notes = self._notes, None
        if notes is not None:
            notes.cancel()
            # Plus tard : son fil finit peut-être un morceau.
            QTimer.singleShot(_REST_AFTER_MS, notes, notes.deleteLater)
            self._rest_soon.start()

    def _rest(self) -> None:
        # À part : l'oreille finit peut-être un morceau.
        Thread(target=self._ear.rest, name="ear-rest", daemon=True).start()


def _listening_to(words: str, language: str, voice: Voice) -> Listening:
    return Listening([Line(words)], language, voice)


def _timer(parent: QObject, delay_ms: int, then: Callable[[], None]) -> QTimer:
    timer = QTimer(parent)
    timer.setSingleShot(True)
    timer.setInterval(delay_ms)
    timer.timeout.connect(then)
    return timer
