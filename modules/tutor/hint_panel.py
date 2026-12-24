"""Panneau de droite : des pistes sur un exercice, puis la relecture de chaque réponse."""

from __future__ import annotations

from collections.abc import Callable, Hashable

from PySide6.QtCore import QObject
from PySide6.QtGui import QScreen
from PySide6.QtWidgets import QWidget

from modules.tutor.ai_desk import AiDesk
from modules.tutor.answer_check import is_right, read_answer
from modules.tutor.lesson import FirstHint, Hint, Review
from modules.tutor.notebook import Notebook
from modules.tutor.panel_views import (
    AI_OFF_TEXTS,
    PAUSE_TEXT,
    AnswerBox,
    HintView,
    ProblemView,
    SuccessView,
    WaitingView,
)
from modules.tutor.study_page import Exercise
from shared.ask_ai import AiProblem
from shared.side_panel.ai_off_view import AiOffView
from shared.side_panel.side_panel import SidePanel

_TITLE = "Tutor"
_FOOTER = "Actif parce que tu l'as autorisé dans tes consentements."
# Une phrase entière ne tient pas dans le titre « Tu y es : … ».
_MAX_TITLE_ANSWER_CHARS = 24


class HintPanel(QObject):
    """Aide sur un exercice à la fois."""

    def __init__(
        self,
        notebook: Notebook,
        desk: AiDesk,
        *,
        on_solved: Callable[[], None],
        on_open_room: Callable[[int], None],
        on_open_settings: Callable[[], None],
    ) -> None:
        """Prépare le panneau, masqué.

        Args:
            notebook: Carnet de l'élève.
            desk: Accès à l'IA, réservé à ce panneau.
            on_solved: Appelé quand l'exercice est réussi.
            on_open_room: Ouvre la fenêtre du Tutor sur une matière.
            on_open_settings: Montre les réglages du module dans Iris.
        """
        super().__init__()
        self._notebook = notebook
        self._desk = desk
        self._on_solved = on_solved
        self._on_open_room = on_open_room
        self._on_open_settings = on_open_settings
        self._key: Hashable = None
        self._exercise: Exercise | None = None
        self._first: FirstHint | None = None
        self._hints: list[Hint] = []
        # Réponse arrivée avant la première piste.
        self._early_attempt: str | None = None
        self.window = SidePanel(_TITLE)
        desk.paused.connect(lambda pause_s: self._show(WaitingView(PAUSE_TEXT, pause_s)))

    def help_with(self, key: Hashable, exercise: Exercise, screen: QScreen) -> None:
        """Ouvre le panneau sur un exercice, là où l'élève en était s'il l'a déjà commencé.

        Args:
            key: Identifie l'exercice, sur sa page.
            exercise: Énoncé et réponses déjà écrites.
            screen: Écran où se trouve la page.
        """
        if key == self._key and self._hints:
            self.window.open_on(screen)
            return
        self._key, self._exercise = key, exercise
        self._first, self._hints, self._early_attempt = None, [], None
        if self._desk.is_allowed:
            # Un PDF n'a pas de champ : la réponse s'écrit dans le panneau.
            in_page = bool(exercise.fields)
            box = None if in_page else AnswerBox(lambda text: self.read(key, exercise, text))
            self.window.set_bottom(box)
            self._ask_first_hint()
        else:
            self.window.set_bottom(None)
            self.window.set_footer("")
            self.window.set_content(AiOffView(*AI_OFF_TEXTS, self._open_settings))
        self.window.open_on(screen)

    def read(self, key: Hashable, exercise: Exercise, attempt: str) -> None:
        """Relit une réponse de l'élève. Sans effet s'il a fermé le panneau."""
        if key != self._key or not self.window.isVisible():
            return
        self._exercise = exercise
        first = self._first
        if first is None:
            self._early_attempt = attempt
            return
        hints = tuple(self._hints)
        self._wait("Iris regarde ta réponse…")
        self._desk.ask(
            lambda teacher: teacher.review(exercise, attempt, hints, first.expected, first.notion),
            lambda review: self._on_review(first, attempt, review),
            lambda problem: self._on_problem(lambda: self.read(key, exercise, attempt), problem),
        )

    def close(self) -> None:
        """Ferme le panneau."""
        self.window.dismiss()

    # ─── Demandes à l'IA ──────────────────────────────────────────────────────

    def _ask_first_hint(self) -> None:
        exercise = self._exercise
        if exercise is None:
            return
        subjects = [subject.name for subject in self._notebook.subjects()]
        notions = self._notebook.notion_names()
        self._wait("Iris regarde l'exercice…")
        self._desk.ask(
            lambda teacher: teacher.first_hint(exercise, subjects, notions),
            self._on_first_hint,
            lambda problem: self._on_problem(self._ask_first_hint, problem),
        )

    def _ask_next_hint(self) -> None:
        exercise, first, hints = self._exercise, self._first, tuple(self._hints)
        if exercise is None or first is None:
            return
        self._wait("Iris cherche une autre piste…")
        self._desk.ask(
            lambda teacher: teacher.next_hint(exercise, hints, first.expected),
            self._on_hint,
            lambda problem: self._on_problem(self._ask_next_hint, problem),
        )

    # ─── Réponses ─────────────────────────────────────────────────────────────

    def _on_first_hint(self, first: FirstHint) -> None:
        self._first = first
        self._on_hint(first.hint)
        attempt, self._early_attempt = self._early_attempt, None
        if attempt is not None and self._exercise is not None:
            self.read(self._key, self._exercise, attempt)

    def _on_hint(self, hint: Hint) -> None:
        self._hints.append(hint)
        self._show(HintView(len(self._hints), hint, self._ask_next_hint))

    def _on_review(self, first: FirstHint, attempt: str, review: Review) -> None:
        subject_id = self._notebook.record_answer(
            first.subject,
            first.notion,
            is_right=review.is_right,
            with_help=True,
            weak_point=review.weak_point,
        )
        if not review.is_right:
            self._on_hint(review.hint)
            return
        if review.card is not None:
            self._notebook.add_cards(first.subject, [review.card])
        self.window.set_bottom(None)
        answer = _answer_to_show(attempt, review.hint)
        self._show(
            SuccessView(answer, review.hint, review.card, lambda: self._open_room(subject_id))
        )
        self._on_solved()

    def _on_problem(self, retry: Callable[[], None], problem: AiProblem) -> None:
        self._show(ProblemView(problem, retry))

    def _open_settings(self) -> None:
        self.close()
        self._on_open_settings()

    def _open_room(self, subject_id: int) -> None:
        self.close()
        self._on_open_room(subject_id)

    def _wait(self, text: str) -> None:
        self._show(WaitingView(text))

    def _show(self, content: QWidget) -> None:
        self.window.set_footer(_FOOTER)
        self.window.set_content(content)


def _answer_to_show(attempt: str, hint: Hint) -> str:
    """La réponse avec son unité si la ligne de points la donne, sinon telle quelle."""
    number = read_answer(attempt)
    for point in hint.points:
        value = read_answer(point.value) if point.is_sought else None
        if number is not None and value is not None and is_right(number, value.value):
            return point.value
    return attempt if len(attempt) <= _MAX_TITLE_ANSWER_CHARS else ""
