"""Micro ouvert en attendant « Hi Iris ». Tout se passe sur ce PC, et rien n'est gardé.

L'oreille d'Iris n'écrit que les phrases courtes : une vidéo, un cours ou une conversation qui dure
ne lui sont pas donnés. Ce qui ne s'adresse pas à Iris est oublié aussitôt, sans jamais être noté.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from queue import SimpleQueue
from threading import Thread
from typing import Protocol

from PySide6.QtCore import QObject, QTimer, Signal

from shared.launcher.actions_controls import WakeState
from shared.voice.ear import BYTES_PER_S, PIECE_S, Ear, EarError
from shared.voice.microphone import Microphone, SoundSink
from shared.voice.speech_end import SpeechEnd

logger = logging.getLogger(__name__)

# Micro débranché, ou pris par la mise en veille : Iris le reprend toute seule.
_RETRY_MS = 15_000
_NAME = "wake-word"


class WakeMicrophone(Protocol):
    """Un `Microphone`."""

    is_missing: bool

    def start(self, queue: SoundSink) -> None: ...

    def stop(self) -> None: ...


class _Sound:
    """Le son d'une écoute, porté du fil Qt à celui qui l'écrit."""

    def __init__(self) -> None:
        self.received_s = 0.0
        self.is_ended = False
        self._pieces: SimpleQueue[bytes | None] = SimpleQueue()

    def add(self, sound: bytes) -> None:
        self.received_s += len(sound) / BYTES_PER_S
        self._pieces.put(sound)

    def end(self, *, failed: bool = False) -> None:
        del failed
        self.is_ended = True
        self._pieces.put(None)

    def take(self) -> bytes | None:
        """La suite, `None` à la fin. Bloquant."""
        return self._pieces.get()

    @property
    def is_waiting(self) -> bool:
        """Du son attend encore d'être écouté."""
        return not self._pieces.empty()


class WakeWord(QObject):
    """À n'utiliser que sur le fil Qt."""

    changed = Signal()
    # Une phrase entendue, telle que l'oreille l'a écrite. Ne jamais la noter dans un journal.
    said = Signal(str)

    # L'écoute, puis la phrase. `None` : l'oreille est prête. `False` : elle a échoué.
    _written = Signal(object, object)
    # L'écoute, puis si quelqu'un parle. Dans l'ordre des phrases : « non » suit la dernière.
    _heard = Signal(object, bool)

    def __init__(
        self, ear: Ear, parent: QObject | None = None, *, microphone: WakeMicrophone | None = None
    ) -> None:
        """Prépare l'écoute, micro fermé.

        Args:
            ear: Oreille d'Iris, partagée avec les autres écoutes.
            parent: Parent Qt, le cas échéant.
            microphone: Micro, encore fermé.
        """
        super().__init__(parent)
        self._ear, self._microphone = ear, microphone or Microphone(self)
        self._sound: _Sound | None = None
        self._state = WakeState.OFF
        # Quelqu'un parle, ou sa phrase n'est pas encore écrite : elle dit peut-être « stop ».
        self.is_hearing = False
        self._received_s = 0.0
        self._retry = _timer(self, self._listen)
        self._watch = _timer(self, self._check_microphone)
        self._written.connect(self._on_written)
        self._heard.connect(self._on_heard)

    @property
    def state(self) -> WakeState:
        """Où en est l'écoute."""
        return self._state

    def start(self) -> None:
        """Ouvre le micro et le garde ouvert, jusqu'à `stop`. Sans effet s'il l'est déjà."""
        if self._state not in (WakeState.OFF, WakeState.NO_EAR):
            return
        if not self._ear.is_installed:
            self._go(WakeState.NO_EAR)
            return
        self._listen()

    def stop(self) -> None:
        """Ferme le micro, oublie ce qui attendait d'être écrit, et rend la mémoire."""
        self._retry.stop()
        self._watch.stop()
        self.is_hearing = False
        sound, self._sound = self._sound, None
        if sound is not None:
            self._microphone.stop()
        self._ear.awake_for.discard(_NAME)
        if self._state is not WakeState.OFF:
            self._go(WakeState.OFF)
            # À part : l'oreille finit peut-être un morceau.
            Thread(target=self._ear.rest, name="ear-rest", daemon=True).start()

    def _listen(self) -> None:
        self._sound = sound = _Sound()
        self._microphone.start(sound)
        if self._microphone.is_missing:
            self._lose_microphone()
            return
        self._ear.awake_for.add(_NAME)
        self._received_s = 0.0
        self._watch.start()
        self._go(WakeState.STARTING)
        Thread(target=self._work, args=(sound,), name=_NAME, daemon=True).start()

    def _check_microphone(self) -> None:
        """Après une mise en veille, un micro se tait parfois sans le dire : il est repris."""
        if self._sound is None:
            return
        if self._sound.received_s > self._received_s:
            self._received_s = self._sound.received_s
            self._watch.start()
            return
        self._sound = None
        self._microphone.stop()
        self._lose_microphone()

    def _lose_microphone(self) -> None:
        self._sound, self.is_hearing = None, False
        self._watch.stop()
        self._retry.start()
        self._go(WakeState.NO_MICROPHONE)

    def _work(self, sound: _Sound) -> None:
        try:
            self._ear.write_down([])
            self._written.emit(sound, None)
            speech, was_long, is_hearing = SpeechEnd(), False, False
            while (piece := sound.take()) is not None:
                sentences = speech.add(piece)
                if (sentences or speech.is_speaking) and not is_hearing:
                    is_hearing = True
                    self._heard.emit(sound, True)
                for sentence in sentences:
                    # Coupée parce qu'elle durait : ni elle, ni sa fin, ne s'adressent à Iris.
                    is_long = len(sentence) >= PIECE_S * BYTES_PER_S
                    if not (is_long or was_long) and sound is self._sound:
                        self._written.emit(sound, self._ear.write_down([sentence])[0])
                    was_long = is_long
                if speech.is_silent:
                    was_long = False
                if is_hearing and not speech.is_speaking and not sound.is_waiting:
                    is_hearing = False
                    self._heard.emit(sound, False)
        except EarError as error:
            logger.warning("« Hi Iris » : l'oreille ne répond pas (%s).", error)
            self._written.emit(sound, False)
            return
        self._written.emit(sound, "")

    def _on_written(self, sound: _Sound, text: str | bool | None) -> None:
        if sound is not self._sound:
            return
        if text is False:
            self.stop()
            self._go(WakeState.FAILED)
        elif sound.is_ended:
            self._lose_microphone()
        elif text is None:
            self._go(WakeState.LISTENING)
        elif text:
            self.said.emit(text)

    def _on_heard(self, sound: _Sound, is_hearing: bool) -> None:
        if sound is self._sound:
            self.is_hearing = is_hearing

    def _go(self, state: WakeState) -> None:
        if state is not self._state:
            self._state = state
            self.changed.emit()


def _timer(parent: QObject, then: Callable[[], None]) -> QTimer:
    timer = QTimer(parent)
    timer.setSingleShot(True)
    timer.setInterval(_RETRY_MS)
    timer.timeout.connect(then)
    return timer
