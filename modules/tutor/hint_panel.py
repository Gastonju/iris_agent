"""Panneau de droite : des pistes sur un exercice, puis la relecture de chaque réponse."""

from __future__ import annotations

from collections.abc import Callable, Hashable
from dataclasses import dataclass, field
from functools import partial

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
    ExerciseListView,
    HintView,
    ProblemView,
    SuccessView,
    WaitingView,
)
from modules.tutor.study_page import Exercise, as_written_in_pdf
from modules.tutor.teacher import Teacher
from shared.ask_ai import AiError, AiProblem
from shared.side_panel.ai_off_view import AiOffView
from shared.side_panel.side_panel import SidePanel

_TITLE = "Tutor"
_OTHER_EXERCISE = "Un autre exercice"
_NEXT_QUESTION = "Question suivante"
_FOOTER = "Actif parce que tu l'as autorisé dans tes consentements."
# Une phrase entière ne tient pas dans le titre « Tu y es : … ».
_MAX_TITLE_ANSWER_CHARS = 24


@dataclass
class _Help:
    """Aide déjà donnée sur un exercice : on la retrouve en y revenant."""

    key: Hashable
    exercise: Exercise = field(repr=False)
    first: FirstHint | None = None
    hints: list[Hint] = field(default_factory=list)
    # Réponse arrivée avant la première piste.
    early_attempt: str | None = field(default=None, repr=False)
    # Dernière piste, ou la réussite.
    show_again: Callable[[], None] | None = None
    is_solved: bool = False


class HintPanel(QObject):
    """Aide sur un exercice à la fois, et passe de l'un à l'autre."""

    def __init__(
        self,
        notebook: Notebook,
        desk: AiDesk,
        *,
        on_choose: Callable[[Exercise], None],
        on_solved: Callable[[], None],
        on_open_room: Callable[[int], None],
        on_open_settings: Callable[[], None],
    ) -> None:
        """Prépare le panneau, masqué.

        Args:
            notebook: Carnet de l'élève.
            desk: Accès à l'IA, réservé à ce panneau.
            on_choose: Reçoit l'exercice choisi dans la liste.
            on_solved: Appelé quand l'exercice est réussi.
            on_open_room: Ouvre la fenêtre du Tutor sur une matière.
            on_open_settings: Montre les réglages du module dans Iris.
        """
        super().__init__()
        self._notebook = notebook
        self._desk = desk
        self._on_choose = on_choose
        self._on_solved = on_solved
        self._on_open_room = on_open_room
        self._on_open_settings = on_open_settings
        # Exercices de la page, et l'aide donnée sur chacun de ceux déjà ouverts.
        self._exercises: tuple[Exercise, ...] = ()
        self._helps: dict[Hashable, _Help] = {}
        self._help: _Help | None = None
        self.window = SidePanel(_TITLE)
        desk.paused.connect(lambda pause_s: self._show(WaitingView(PAUSE_TEXT, pause_s)))

    def choose_among(self, exercises: tuple[Exercise, ...], screen: QScreen) -> None:
        """Ouvre le panneau sur la liste des exercices de la page."""
        self._exercises = exercises
        if self._desk.is_allowed:
            self._show_exercises()
        else:
            self._show_ai_off()
        self.window.open_on(screen)

    def help_with(
        self,
        key: Hashable,
        exercise: Exercise,
        screen: QScreen,
        exercises: tuple[Exercise, ...] = (),
    ) -> None:
        """Ouvre le panneau sur un exercice, là où l'élève en était s'il l'a déjà commencé.

        Args:
            key: Identifie l'exercice, sur sa page.
            exercise: Énoncé et réponses déjà écrites.
            screen: Écran où se trouve la page.
            exercises: Tous ceux de la page, pour passer de l'un à l'autre.
        """
        self._exercises = exercises
        if self._desk.is_allowed:
            self._help = self._helps.setdefault(key, _Help(key, exercise))
            # Sinon rien ne dit de quel exercice parle la piste.
            self.window.set_title(exercise.name if len(exercises) > 1 else _TITLE)
            self._show_help(self._help)
        else:
            self._show_ai_off()
        self.window.open_on(screen)

    def read(self, key: Hashable, exercise: Exercise, attempt: str) -> None:
        """Relit une réponse écrite sur la page. Sans effet s'il a fermé le panneau."""
        if self._help is not None and self._help.key == key and self.window.isVisible():
            self._help.exercise = exercise
            self._read(self._help, attempt)

    def close(self) -> None:
        """Ferme le panneau."""
        self.window.dismiss()

    # ─── Choix de l'exercice ──────────────────────────────────────────────────

    def _show_exercises(self) -> None:
        # Une piste en route n'a pas à remplacer la liste.
        self._desk.forget()
        self._help = None
        self.window.set_title(_TITLE)
        self.window.set_bottom(None)
        self._show(ExerciseListView(self._exercises, self._on_choose))

    def _show_help(self, current: _Help) -> None:
        self._desk.forget()
        # Un PDF n'a pas de champ : la réponse s'écrit dans le panneau.
        needs_box = not current.exercise.fields and not current.is_solved
        box = AnswerBox(lambda text: self._read(current, text)) if needs_box else None
        self.window.set_bottom(box)
        if current.show_again is None:
            self._ask_first_hint(current)
        else:
            current.show_again()

    # ─── Demandes à l'IA ──────────────────────────────────────────────────────

    def _ask_first_hint(self, current: _Help) -> None:
        subjects = [subject.name for subject in self._notebook.subjects()]
        notions = self._notebook.notion_names()
        cancelled = self._desk.cancelled

        def _look(teacher: Teacher) -> tuple[Exercise, FirstHint]:
            exercise = as_written_in_pdf(current.exercise, cancelled)
            if cancelled.is_set():
                # Panneau fermé pendant la lecture : inutile de déranger l'IA.
                raise AiError(AiProblem.FAILED)
            return exercise, teacher.first_hint(exercise, subjects, notions)

        self._wait("Iris regarde l'exercice…")
        self._desk.ask(
            _look,
            lambda found: self._on_first_hint(current, *found),
            lambda problem: self._on_problem(lambda: self._ask_first_hint(current), problem),
        )

    def _ask_next_hint(
        self, current: _Help, first: FirstHint, *, next_question: bool = False
    ) -> None:
        exercise, hints = current.exercise, tuple(current.hints)
        retry = partial(self._ask_next_hint, current, first, next_question=next_question)
        self._wait("Iris cherche une autre piste…")
        self._desk.ask(
            lambda teacher: teacher.next_hint(
                exercise, hints, first.expected, next_question=next_question
            ),
            lambda hint: self._on_hint(current, first, hint),
            lambda problem: self._on_problem(retry, problem),
        )

    def _read(self, current: _Help, attempt: str) -> None:
        exercise, first, hints = current.exercise, current.first, tuple(current.hints)
        if first is None:
            current.early_attempt = attempt
            return
        self._wait("Iris regarde ta réponse…")
        self._desk.ask(
            lambda teacher: teacher.review(exercise, attempt, hints, first.expected, first.notion),
            lambda review: self._on_review(current, first, attempt, review),
            lambda problem: self._on_problem(lambda: self._read(current, attempt), problem),
        )

    # ─── Réponses ─────────────────────────────────────────────────────────────

    def _on_first_hint(self, current: _Help, exercise: Exercise, first: FirstHint) -> None:
        if exercise.pdf is not None:
            current.exercise = exercise
        current.first = first
        self._on_hint(current, first, first.hint)
        attempt, current.early_attempt = current.early_attempt, None
        if attempt is not None:
            self._read(current, attempt)

    def _on_hint(self, current: _Help, first: FirstHint, hint: Hint) -> None:
        current.hints.append(hint)
        number = len(current.hints)
        choices: list[tuple[str, Callable[[], None]]] = [
            ("Encore un indice", partial(self._ask_next_hint, current, first))
        ]
        if current.exercise.has_several_questions:
            choices.append((_NEXT_QUESTION, self._next_question(current, first)))
        if (other := self._other_exercise()) is not None:
            choices.append((_OTHER_EXERCISE, other))
        current.show_again = lambda: self._show(HintView(number, hint, choices))
        current.show_again()

    def _on_review(self, current: _Help, first: FirstHint, attempt: str, review: Review) -> None:
        subject_id = self._notebook.record_answer(
            first.subject,
            first.notion,
            is_right=review.is_right,
            with_help=True,
            weak_point=review.weak_point,
        )
        if not review.is_right:
            self._on_hint(current, first, review.hint)
            return
        if review.card is not None:
            self._notebook.add_cards(first.subject, [review.card])
        answer = _answer_to_show(attempt, review.hint)
        open_room = partial(self._open_room, subject_id)
        go_on: tuple[str, Callable[[], None]] | None = None
        if current.exercise.has_several_questions:
            go_on = _NEXT_QUESTION, self._next_question(current, first)
        else:
            current.is_solved = True
            self.window.set_bottom(None)
            if (other := self._other_exercise()) is not None:
                go_on = _OTHER_EXERCISE, other
        current.show_again = lambda: self._show(
            SuccessView(answer, review.hint, review.card, open_room, go_on)
        )
        current.show_again()
        if current.is_solved:
            self._on_solved()

    def _on_problem(self, retry: Callable[[], None], problem: AiProblem) -> None:
        self._show(ProblemView(problem, retry))

    def _next_question(self, current: _Help, first: FirstHint) -> Callable[[], None]:
        return partial(self._ask_next_hint, current, first, next_question=True)

    def _other_exercise(self) -> Callable[[], None] | None:
        """De quoi changer d'exercice, `None` s'il n'y en a pas d'autre."""
        return self._show_exercises if len(self._exercises) > 1 else None

    def _show_ai_off(self) -> None:
        self.window.set_title(_TITLE)
        self.window.set_bottom(None)
        self.window.set_footer("")
        self.window.set_content(AiOffView(*AI_OFF_TEXTS, self._open_settings))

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
