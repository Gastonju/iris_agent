"""Prise de notes : écoute un cours, et en écrit le texte au fur et à mesure."""

from __future__ import annotations

import logging
import time
from enum import Enum, auto
from threading import Event, Thread

from PySide6.QtCore import QObject, Signal

from shared.voice.ear import BYTES_PER_S, Ear, EarError
from shared.voice.sound_queue import SoundQueue, SoundSource

logger = logging.getLogger(__name__)

# Un paragraphe se finit à la première phrase terminée après cette longueur.
_PARAGRAPH_CHARS = 400
_SENTENCE_ENDS = (".", "!", "?", "…")


class NotesState(Enum):
    """Où en est la prise de notes."""

    WRITING = auto()
    DONE = auto()
    # Le son n'a pas pu être lu, ou l'oreille n'a pas marché. Le texte déjà écrit est gardé.
    FAILED = auto()


class NoteTaker(QObject):
    """Un cours écouté du début à la fin."""

    changed = Signal()

    _written = Signal(str, float)
    _ended = Signal(bool)

    def __init__(
        self,
        source: SoundSource,
        ear: Ear,
        parent: QObject | None = None,
    ) -> None:
        """Prépare la prise de notes, arrêtée jusqu'à `start`.

        Args:
            source: D'où vient le son.
            ear: Oreille d'Iris.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._source, self._ear = source, ear
        self._queue = SoundQueue()
        self._cancelled = Event()
        self.state = NotesState.WRITING
        # N'écoute plus, mais écrit encore ce qui a été entendu.
        self.is_finishing = False
        # Un paragraphe par ligne.
        self.text = ""
        self._written_s = 0.0
        self._started_s = 0.0
        self._written.connect(self._on_written)
        self._ended.connect(self._on_ended)

    @property
    def heard_s(self) -> float:
        """Secondes de cours reçues."""
        return self._queue.received_s

    @property
    def is_hearing_nothing(self) -> bool:
        """Rien ne joue en ce moment."""
        return self._queue.is_quiet

    @property
    def share(self) -> float:
        """Part déjà écrite, de 0 à 1. 0 tant que la durée n'est pas connue."""
        duration = self._source.duration_s
        return min(1.0, self._written_s / duration) if duration else 0.0

    @property
    def remaining_s(self) -> float | None:
        """Temps avant la fin, au rythme tenu jusqu'ici. `None` tant qu'il n'est pas connu."""
        if not self.share:
            return None
        return (time.monotonic() - self._started_s) * (1 - self.share) / self.share

    def start(self) -> None:
        """Commence à écouter et à écrire."""
        self._started_s = time.monotonic()
        self._source.start(self._queue)
        Thread(target=self._run, name="note-taker", daemon=True).start()

    def finish(self) -> None:
        """N'écoute plus. Ce qui a été entendu finit de s'écrire."""
        self.is_finishing = True
        self._source.stop()

    def cancel(self) -> None:
        """Arrête tout, tout de suite. Le texte déjà écrit reste."""
        self._cancelled.set()
        self._source.stop()
        if self.state is NotesState.WRITING:
            self.state = NotesState.DONE

    def _run(self) -> None:
        """Hors du fil Qt."""
        try:
            if not self._queue.has_failed:
                # Se prépare pendant que les premiers mots arrivent.
                self._ear.write_down([])
            while sounds := self._queue.take(self._cancelled):
                texts = self._ear.write_down(sounds)
                if self._cancelled.is_set():
                    return
                for text, sound in zip(texts, sounds, strict=True):
                    self._written.emit(text, len(sound) / BYTES_PER_S)
        except EarError as error:
            logger.warning("Prise de notes arrêtée : %s.", error)
            if not self._cancelled.is_set():
                self._ended.emit(False)
        else:
            if not self._cancelled.is_set():
                self._ended.emit(not self._queue.has_failed)

    def _on_written(self, text: str, seconds: float) -> None:
        if self._cancelled.is_set():
            # Écrit juste avant l'arrêt. L'annoncer ferait repartir l'enregistrement, Tutor éteint.
            return
        self._written_s += seconds
        self.text = _continued(self.text, text)
        self.changed.emit()

    def _on_ended(self, succeeded: bool) -> None:
        if self.state is NotesState.WRITING:
            # Sinon la source continuerait de remplir la file pour rien.
            self._source.stop()
            self.state = NotesState.DONE if succeeded else NotesState.FAILED
            self.changed.emit()


def _continued(text: str, more: str) -> str:
    """La suite du texte, sur la même ligne tant que le paragraphe n'est pas fini."""
    if not text or not more:
        return text or more
    if more[0].islower() and text.endswith("."):
        # Le son a été coupé au milieu d'une phrase, ou le professeur cherchait ses mots (« … »).
        text = text.rstrip(".")
    paragraph = text.rpartition("\n")[2]
    is_finished = len(paragraph) >= _PARAGRAPH_CHARS and paragraph.endswith(_SENTENCE_ENDS)
    return f"{text}\n{more}" if is_finished else f"{text} {more}"
