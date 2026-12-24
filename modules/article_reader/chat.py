"""Questions de l'utilisateur sur le texte qui vient d'être lu.

La discussion reste en mémoire vive et disparaît à la fermeture du panneau.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from concurrent.futures import Executor
from dataclasses import dataclass, field
from functools import partial
from threading import Event
from typing import Protocol

from PySide6.QtCore import QObject, Signal

from modules.article_reader.chat_view import ConversationView, ExchangeView, QuestionBar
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
    """Discussion en cours. `cancelled` est levé à sa fermeture."""

    source: SourceText
    reading: Reading
    view: ConversationView
    bar: QuestionBar
    history: list[Exchange] = field(default_factory=list, repr=False)
    cancelled: Event = field(default_factory=Event)


@dataclass(frozen=True)
class _Question:
    text: str = field(repr=False)
    conversation: _Conversation
    view: ExchangeView


class Chat(QObject):
    """Affiche une lecture terminée et répond aux questions, une à la fois."""

    _answered = Signal(object, object)
    _failed = Signal(object, object)
    _paused = Signal(object, int)

    def __init__(
        self,
        panel: SidePanel,
        make_answerer: Callable[[], QuestionAnswerer],
        is_allowed: Callable[[], bool],
        executor: Executor,
        parent: QObject | None = None,
    ) -> None:
        """Prépare la discussion, vide jusqu'à `open`.

        Args:
            panel: Panneau où afficher.
            make_answerer: Accès à l'IA, créé hors du fil Qt.
            is_allowed: Accord de l'utilisateur, relu avant chaque envoi.
            executor: Exécution des demandes, hors du fil Qt.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._panel = panel
        self._make_answerer = make_answerer
        self._is_allowed = is_allowed
        self._executor = executor
        self._conversation: _Conversation | None = None
        self._answered.connect(self._on_answered)
        self._failed.connect(self._on_failed)
        self._paused.connect(self._on_paused)

    def open(self, source: SourceText, reading: Reading) -> None:
        """Affiche `reading` dans le panneau, avec le champ de question."""
        self.close()
        reading_view = ReadingView(reading, is_excerpt=source.is_excerpt)
        reading_view.resized.connect(self._panel.refit)
        bar = QuestionBar()
        bar.submitted.connect(self._on_submitted)
        view = ConversationView(reading_view)
        self._conversation = _Conversation(source, reading, view, bar)
        self._panel.set_bottom(bar)
        self._panel.set_content(view)

    def close(self) -> None:
        """Abandonne la réponse en cours et oublie la discussion."""
        if self._conversation is not None:
            self._conversation.cancelled.set()
            self._conversation = None
            self._panel.set_bottom(None)

    def _on_submitted(self, text: str) -> None:
        conversation = self._conversation
        if conversation is not None:
            self._ask(_Question(text, conversation, conversation.view.add_question(text)))

    def _ask(self, question: _Question) -> None:
        if not self._is_allowed():
            self._on_failed(question, Problem.NOT_ALLOWED)
            return
        question.conversation.bar.set_busy(True)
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
        question.conversation.bar.set_busy(False)
        question.view.show_answer(answer)
        self._reveal(question)

    def _on_failed(self, question: _Question, problem: Problem) -> None:
        if question.conversation is not self._conversation:
            return
        question.conversation.bar.set_busy(False)
        question.view.show_problem(problem, partial(self._retry, question))
        self._reveal(question)

    def _on_paused(self, question: _Question, seconds: int) -> None:
        if question.conversation is self._conversation:
            question.view.show_waiting(seconds)
            self._panel.refit()

    def _retry(self, question: _Question) -> None:
        # Une autre question a pu partir entre-temps : une seule à la fois.
        if question.conversation.bar.send_button.isEnabled():
            self._ask(question)

    def _reveal(self, question: _Question) -> None:
        self._panel.refit()
        self._panel.scroll_to(question.view)
