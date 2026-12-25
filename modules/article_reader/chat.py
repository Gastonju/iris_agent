"""Questions de l'utilisateur sur le texte qui vient d'être lu.

La discussion reste en mémoire vive et disparaît à la fermeture du panneau, sauf si
l'utilisateur la garde dans ses notes.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Sequence
from concurrent.futures import Executor
from dataclasses import dataclass, field, replace
from functools import partial
from threading import Event
from typing import Protocol

from PySide6.QtCore import QObject, Signal

from modules.article_reader.audio_bar import AudioBar
from modules.article_reader.chat_view import BottomBar, ConversationView, ExchangeView
from modules.article_reader.notebook import Notebook
from modules.article_reader.reading import (
    Answer,
    Exchange,
    Problem,
    Reading,
    ReadingError,
    SourceText,
)
from modules.article_reader.reading_view import ReadingView
from shared.side_panel.side_panel import SidePanel

logger = logging.getLogger(__name__)


class QuestionAnswerer(Protocol):
    """Répond à une question sur un texte (implémenté par `GroqReader`)."""

    def answer(
        self,
        source: SourceText,
        reading: Reading,
        history: Sequence[Exchange],
        question: str,
        *,
        cancelled: Event,
        on_pause: Callable[[int], None],
    ) -> Answer:
        """Voir `GroqReader.answer`."""
        ...


@dataclass
class _Conversation:
    """Discussion en cours. `cancelled` est levé à sa fermeture.

    `note_id` est le numéro de la note, une fois la discussion gardée.
    """

    source: SourceText
    title: str = field(repr=False)
    reading: Reading
    view: ConversationView
    bottom: BottomBar
    note_id: int | None = None
    history: list[Exchange] = field(default_factory=list, repr=False)
    cancelled: Event = field(default_factory=Event)


@dataclass(frozen=True)
class _Question:
    text: str = field(repr=False)
    conversation: _Conversation
    view: ExchangeView


class Chat(QObject):
    """Affiche une lecture terminée et répond aux questions, une à la fois."""

    # Les notes de l'utilisateur ont changé.
    kept = Signal()

    _answered = Signal(object, object)
    _failed = Signal(object, object)
    _paused = Signal(object, int)

    def __init__(
        self,
        panel: SidePanel,
        make_answerer: Callable[[], QuestionAnswerer],
        is_allowed: Callable[[], bool],
        executor: Executor,
        notebook: Notebook,
        parent: QObject | None = None,
    ) -> None:
        """Prépare la discussion, vide jusqu'à `open`.

        Args:
            panel: Panneau où afficher.
            make_answerer: Accès à l'IA, créé hors du fil Qt.
            is_allowed: Accord de l'utilisateur, relu avant chaque envoi.
            executor: Exécution des demandes, hors du fil Qt.
            notebook: Notes de l'utilisateur.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._panel = panel
        self._make_answerer = make_answerer
        self._is_allowed = is_allowed
        self._executor = executor
        self._notebook = notebook
        self._conversation: _Conversation | None = None
        self._answered.connect(self._on_answered)
        self._failed.connect(self._on_failed)
        self._paused.connect(self._on_paused)

    def open(
        self,
        source: SourceText,
        reading: Reading,
        title: str,
        audio_bar: AudioBar | None = None,
    ) -> None:
        """Affiche `reading` dans le panneau, avec de quoi la garder et poser une question.

        Args:
            source: Texte lu.
            reading: Résumé ou explication.
            title: Nom du document ou de la page, vide s'il est inconnu.
            audio_bar: Barre d'écoute de `reading`, le cas échéant.
        """
        self.close()
        figures, seen = source.figure_counts
        reading = replace(
            reading,
            is_excerpt=source.is_excerpt,
            figures=figures,
            figures_seen=seen,
            figures_missing=source.figures_missing,
        )
        reading_view = ReadingView(reading)
        reading_view.resized.connect(self._panel.refit)
        bottom = BottomBar(audio_bar)
        bottom.question_bar.submitted.connect(self._on_submitted)
        bottom.keep_button.clicked.connect(self._keep)
        view = ConversationView(reading_view)
        self._conversation = _Conversation(source, title, reading, view, bottom)
        self._panel.set_bottom(bottom)
        self._panel.set_content(view)

    def close(self) -> None:
        """Abandonne la réponse en cours et oublie la discussion."""
        if self._conversation is not None:
            self._conversation.cancelled.set()
            self._conversation = None
            self._panel.set_bottom(None)

    def note_removed(self, note_id: int) -> None:
        """Propose de garder à nouveau la discussion affichée si sa note a été supprimée."""
        conversation = self._conversation
        if conversation is not None and conversation.note_id == note_id:
            conversation.note_id = None
            conversation.bottom.keep_button.show_ready()

    def _keep(self) -> None:
        """Garde la discussion, ou met à jour sa note."""
        conversation = self._conversation
        if conversation is None:
            return
        try:
            if conversation.note_id is None:
                conversation.note_id = self._notebook.keep(
                    conversation.title, conversation.reading, conversation.history
                )
            else:
                self._notebook.update(
                    conversation.note_id, conversation.reading, conversation.history
                )
        except sqlite3.Error as error:
            logger.warning("Note non gardée : %s.", type(error).__name__)
            conversation.bottom.keep_button.show_failure()
            return
        conversation.bottom.keep_button.show_kept()
        self.kept.emit()

    def _on_submitted(self, text: str) -> None:
        conversation = self._conversation
        if conversation is not None:
            self._ask(_Question(text, conversation, conversation.view.add_question(text)))

    def _ask(self, question: _Question) -> None:
        if not self._is_allowed():
            self._on_failed(question, Problem.NOT_ALLOWED)
            return
        question.conversation.bottom.question_bar.set_busy(True)
        question.view.show_waiting()
        self._reveal(question)
        history = tuple(question.conversation.history)
        self._executor.submit(self._work, question, history)

    def _work(self, question: _Question, history: Sequence[Exchange]) -> None:
        """Hors du fil Qt."""
        conversation = question.conversation
        try:
            answer = self._make_answerer().answer(
                conversation.source,
                conversation.reading,
                history,
                question.text,
                cancelled=conversation.cancelled,
                on_pause=partial(self._paused.emit, question),
            )
        except ReadingError as error:
            self._failed.emit(question, error.problem)
        except Exception as error:
            # Jamais la trace : elle peut contenir la question ou le texte.
            logger.error("Réponse en échec : %s.", type(error).__name__)
            self._failed.emit(question, Problem.FAILED)
        else:
            self._answered.emit(question, answer)

    def _on_answered(self, question: _Question, answer: Answer) -> None:
        if question.conversation is not self._conversation:
            return
        question.conversation.history.append(Exchange(question.text, answer))
        question.conversation.bottom.question_bar.set_busy(False)
        if question.conversation.note_id is not None:
            self._keep()
        question.view.show_answer(answer)
        self._reveal(question)

    def _on_failed(self, question: _Question, problem: Problem) -> None:
        if question.conversation is not self._conversation:
            return
        question.conversation.bottom.question_bar.set_busy(False)
        question.view.show_problem(problem, partial(self._retry, question))
        self._reveal(question)

    def _on_paused(self, question: _Question, seconds: int) -> None:
        if question.conversation is self._conversation:
            question.view.show_waiting(seconds)
            self._panel.refit()

    def _retry(self, question: _Question) -> None:
        # Une autre question a pu partir entre-temps : une seule à la fois.
        if question.conversation.bottom.question_bar.send_button.isEnabled():
            self._ask(question)

    def _reveal(self, question: _Question) -> None:
        self._panel.refit()
        self._panel.scroll_to(question.view)
