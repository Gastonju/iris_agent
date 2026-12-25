"""Fait vivre la fenêtre du Tutor : cours, fiches, explications, questions et réponses de l'IA."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import TypeVar

from PySide6.QtCore import QObject
from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import QWidget

from modules.tutor.add_course_view import PDF_PROBLEM_MESSAGES, AddCourseView
from modules.tutor.ai_desk import AiDesk
from modules.tutor.course import (
    Course,
    CoursePart,
    course_from_pdf,
    course_from_text,
    course_from_web,
    pages_around,
    part_about,
    part_from,
    pdf_key,
    text_key,
    with_figures,
)
from modules.tutor.explain_view import ExplainView
from modules.tutor.flash_card import CARD_WIDTH_PX
from modules.tutor.lesson import Deck, Exchange, Explanation, PracticeStep, StudyMode, Turn
from modules.tutor.notebook import Card, Notebook, StudiedCourse
from modules.tutor.panel_views import (
    AI_OFF_TEXTS,
    PAUSE_TEXT,
    ProblemView,
    RemovalView,
    WaitingView,
)
from modules.tutor.practice_view import PracticeView
from modules.tutor.revision_view import RevisionActions, RevisionView
from modules.tutor.teacher import Teacher
from modules.tutor.tutor_window import RoomSummary, TutorWindow, WindowActions
from shared.ask_ai import AiError, AiProblem
from shared.i18n.translator import tr, translator
from shared.pdf_text.pdf_file import PdfError, PdfProblem
from shared.side_panel.ai_off_view import AiOffView
from shared.ui_theme.theme import theme_manager

T = TypeVar("T")
# Un cours lu, et les fiches de sa première partie.
_Prepared = tuple[Course, Deck]

# De chaque côté du contenu : l'ombre de la fiche y tient sans être coupée.
_SHADOW_ROOM_PX = 30
_EXPLAIN_PAGES = "Explique-moi les idées importantes de ces pages, dans l'ordre."
_EXPLAIN_CARD = "Explique-moi cette fiche.\nQuestion : {question}\nRéponse : {answer}"


class StudyRoom(QObject):
    """Garde l'état de la fenêtre : la redessiner ne perd ni la question ni la réponse de l'IA."""

    def __init__(
        self, notebook: Notebook, desk: AiDesk, *, on_open_settings: Callable[[], None]
    ) -> None:
        """Prépare la fenêtre, masquée.

        Args:
            notebook: Carnet de l'élève.
            desk: Accès à l'IA, réservé à cette fenêtre.
            on_open_settings: Montre les réglages du module dans Iris.
        """
        super().__init__()
        self._notebook = notebook
        self._desk = desk
        self._on_open_settings = on_open_settings
        # Demande arrêtée parce que l'IA est coupée.
        self._waiting_for_ai: Callable[[], None] | None = None
        self._subject_id: int | None = None
        self._mode = StudyMode.CARDS
        self._turns: list[Turn] = []
        self._asked_notion = ""
        self._exchanges: list[Exchange] = []
        # Construit le contenu du milieu, à chaque fois que la fenêtre se redessine.
        self._make_center: Callable[[], QWidget] = self._add_course_view
        self.window = TutorWindow(
            WindowActions(
                choose_subject=self.choose_subject,
                add_course=self.ask_for_course,
                remove_subject=self._confirm_removal,
                choose_mode=self.choose_mode,
            )
        )
        desk.paused.connect(self._on_paused)
        theme_manager.theme_changed.connect(self._on_appearance_changed)
        translator.language_changed.connect(self._on_appearance_changed)

    # ─── Ouverture ────────────────────────────────────────────────────────────

    def open(self, screen: QScreen | None = None, subject_id: int | None = None) -> None:
        """Ouvre la fenêtre sur les fiches.

        Args:
            screen: Écran où l'ouvrir, celui du dernier usage par défaut.
            subject_id: Matière à montrer, la dernière travaillée par défaut.
        """
        subjects = self._notebook.subjects()
        if subject_id is None and subjects:
            subject_id = subjects[0].id
        if subject_id is None:
            self.ask_for_course()
        else:
            self.choose_subject(subject_id)
        self.window.open_on(screen or self.window.screen() or QGuiApplication.primaryScreen())

    def open_with_page(self, title: str, text: str, address: str, screen: QScreen) -> None:
        """Ouvre la fenêtre sur les fiches d'une page web, préparées si elles ne le sont pas."""
        self._study(title, lambda: course_from_web(title, text, address))
        self.window.open_on(screen)

    def open_with_pdf(self, path: Path, screen: QScreen) -> None:
        """Ouvre la fenêtre sur les fiches d'un PDF, préparées si elles ne le sont pas."""
        self.add_pdf(path)
        self.window.open_on(screen)

    def resume(self) -> None:
        """Reprend la demande arrêtée, une fois l'IA allumée dans les réglages."""
        ask = self._waiting_for_ai
        if ask is not None and self.window.isVisible():
            ask()

    # ─── Choix de l'élève ─────────────────────────────────────────────────────

    def choose_subject(self, subject_id: int) -> None:
        """Montre les fiches d'une matière."""
        if subject_id != self._subject_id:
            self._exchanges = []
        self._subject_id = subject_id
        self._show_cards()

    def ask_for_course(self, warning: str = "") -> None:
        """Propose de choisir un PDF ou de coller un texte.

        Args:
            warning: Pourquoi le cours n'a pas pu être lu (texte source en français).
        """
        self._desk.forget()
        self._subject_id = None
        self._mode = StudyMode.CARDS
        self._show(lambda: self._add_course_view(warning))

    def add_pdf(self, path: Path) -> None:
        """Prépare les fiches d'un fichier PDF."""
        try:
            key = pdf_key(path)
        except OSError:
            self.ask_for_course(PDF_PROBLEM_MESSAGES[PdfProblem.UNREADABLE])
            return
        self._study(key, lambda: course_from_pdf(key, path))

    def add_text(self, text: str) -> None:
        """Prépare les fiches d'un texte collé."""
        key = text_key(text)
        self._study(key, lambda: course_from_text(key, "", text))

    def choose_mode(self, mode: StudyMode) -> None:
        """Passe des fiches aux explications ou aux questions."""
        if self._subject_id is None:
            return
        if mode is StudyMode.CARDS:
            self._show_cards()
            return
        self._desk.forget()
        self._mode = mode
        if mode is StudyMode.EXPLAIN:
            self._with_ai(lambda: self._show(self._explain_view))
            return
        self._turns = []
        self._with_ai(self._ask_step)

    def _confirm_removal(self) -> None:
        subject_id = self._subject_id
        if subject_id is None:
            return
        name = self._subject_name(subject_id)
        self._desk.forget()
        self._show(lambda: RemovalView(name, lambda: self._remove(subject_id), self._show_cards))

    def _remove(self, subject_id: int) -> None:
        self._notebook.forget_subject(subject_id)
        self._subject_id = None
        self.open(self.window.screen())

    # ─── Contenu du milieu ────────────────────────────────────────────────────

    def _show_cards(self) -> None:
        self._desk.forget()
        self._mode = StudyMode.CARDS
        self._show(self._revision)

    def _add_course_view(self, warning: str = "") -> QWidget:
        return AddCourseView(self.add_pdf, self.add_text, warning)

    def _revision(self) -> QWidget:
        if self._subject_id is None:
            return self._add_course_view()
        studied, following = self._studied(), None
        if studied is not None:
            current = part_from(studied.course, studied.first)
            following = part_from(studied.course, current.last + 1) if current else None
        actions = RevisionActions(
            on_graded=self._on_graded,
            on_explain=self._explain_card,
            on_add_course=self.ask_for_course,
        )
        if studied is None or following is None:
            return RevisionView(self._notebook, self._subject_id, actions)
        course, part = studied, following
        label = tr("Continuer le cours")
        if course.course.is_numbered:
            label = tr("Continuer le cours : {pages}").format(pages=_pages_label(part))
        actions = replace(
            actions, next_pages=label, on_continue=lambda: self._continue(course, part)
        )
        return RevisionView(self._notebook, self._subject_id, actions)

    def _explain_view(self) -> QWidget:
        studied = self._studied()
        part = None if studied is None else part_from(studied.course, studied.first)
        if studied is None or part is None:
            return ExplainView(self._exchanges, self._explain_question)
        is_numbered = studied.course.is_numbered
        label = tr("Explique-moi mon cours")
        if is_numbered:
            label = tr("Explique-moi les {pages}").format(pages=_pages_label(part))
        title, pages = studied.course.title, part
        return ExplainView(
            self._exchanges,
            self._explain_question,
            label,
            lambda: self._explain(label, _EXPLAIN_PAGES, title, lambda: pages),
            is_numbered=is_numbered,
        )

    def _show(self, make_center: Callable[[], QWidget]) -> None:
        self._waiting_for_ai = None
        self._make_center = make_center
        self._render()

    def _render(self) -> None:
        subject_id = self._subject_id
        summary = RoomSummary(
            subjects=self._notebook.subjects(),
            subject_id=subject_id,
            sessions=self._notebook.sessions_this_week(),
            notions=() if subject_id is None else self._notebook.notions(subject_id),
            weak_point="" if subject_id is None else self._notebook.weak_point(subject_id),
        )
        center = self._make_center()
        center.setContentsMargins(_SHADOW_ROOM_PX, 0, _SHADOW_ROOM_PX, 0)
        center.setFixedWidth(CARD_WIDTH_PX + 2 * _SHADOW_ROOM_PX)
        self.window.show_room(summary, center, self._mode)
        if center.focusProxy() is not None:
            center.setFocus()

    def _on_graded(self) -> None:
        if self._subject_id is not None:
            self.window.update_mastery(self._notebook.notions(self._subject_id))

    def _on_appearance_changed(self, choice: object) -> None:
        del choice
        if self.window.isVisible():
            self._render()

    def _studied(self) -> StudiedCourse | None:
        return None if self._subject_id is None else self._notebook.last_course(self._subject_id)

    def _subject_name(self, subject_id: int) -> str:
        names = {subject.id: subject.name for subject in self._notebook.subjects()}
        return names.get(subject_id, "")

    # ─── IA ───────────────────────────────────────────────────────────────────

    def _with_ai(self, ask: Callable[[], None]) -> None:
        """Lance `ask`, ou explique que l'IA est coupée."""
        if self._desk.is_allowed:
            ask()
            return
        self._show(lambda: AiOffView(*AI_OFF_TEXTS, self._on_open_settings))
        self._waiting_for_ai = ask

    def _on_paused(self, pause_s: int) -> None:
        self._show(lambda: WaitingView(PAUSE_TEXT, pause_s))

    def _on_problem(self, retry: Callable[[], None], problem: AiProblem) -> None:
        self._show(lambda: ProblemView(problem, retry))

    # ─── Fiches ───────────────────────────────────────────────────────────────

    def _study(self, key: str, load: Callable[[], Course]) -> None:
        """Montre les fiches d'un cours, préparées avec sa première partie s'il est nouveau."""
        known = self._notebook.subject_with_course(key)
        if known is not None:
            self.choose_subject(known)
            return
        self._desk.forget()
        self._subject_id = None
        self._mode = StudyMode.CARDS
        self._exchanges = []
        # L'IA peut demander d'attendre : le cours n'est lu qu'une fois.
        load = lru_cache(maxsize=1)(load)

        def make(
            teacher: Teacher, subjects: list[str], notions: tuple[str, ...]
        ) -> _Prepared | PdfProblem:
            try:
                course = with_figures(load(), 1)
            except PdfError as error:
                return error.problem
            part = part_from(course, 1)
            if part is None:
                raise AiError(AiProblem.FAILED)
            return course, teacher.make_cards(course.title, part, subjects, notions)

        def on_done(prepared: _Prepared | PdfProblem) -> None:
            if isinstance(prepared, PdfProblem):
                self.ask_for_course(PDF_PROBLEM_MESSAGES[prepared])
                return
            course, deck = prepared
            self._subject_id = self._notebook.add_course(deck.subject, course, deck.cards)
            self._show(self._revision)

        self._ask_for_cards("Iris lit ton cours et prépare tes fiches…", make, on_done)

    def _continue(self, studied: StudiedCourse, part: CoursePart) -> None:
        """Prépare les fiches de la partie suivante du cours."""

        def make(teacher: Teacher, subjects: list[str], notions: tuple[str, ...]) -> _Prepared:
            course = with_figures(studied.course, part.first)
            pages = part_from(course, part.first) or part
            return course, teacher.make_cards(course.title, pages, subjects, notions)

        def on_done(prepared: _Prepared) -> None:
            course, deck = prepared
            self._notebook.continue_course(studied.id, course, part.first, deck.cards)
            self._show(self._revision)

        self._ask_for_cards("Iris prépare la suite de tes fiches…", make, on_done)

    def _ask_for_cards(
        self,
        waiting: str,
        make: Callable[[Teacher, list[str], tuple[str, ...]], T],
        on_done: Callable[[T], None],
    ) -> None:
        def ask() -> None:
            subjects = [subject.name for subject in self._notebook.subjects()]
            notions = self._notebook.notion_names()
            self._show(lambda: WaitingView(waiting))
            self._desk.ask(
                lambda teacher: make(teacher, subjects, notions),
                on_done,
                lambda problem: self._on_problem(ask, problem),
            )

        self._with_ai(ask)

    # ─── Explications ─────────────────────────────────────────────────────────

    def _explain_card(self, card: Card) -> None:
        source = None if card.course_id is None else self._notebook.course(card.course_id)
        request = _EXPLAIN_CARD.format(question=card.question, answer=card.answer)
        self._mode = StudyMode.EXPLAIN
        if source is None or not card.page:
            subject = self._subject_name(card.subject_id)
            self._explain(card.question, request, subject, lambda: None)
            return
        course = source.course
        self._explain(card.question, request, course.title, lambda: pages_around(course, card.page))

    def _explain_question(self, question: str) -> None:
        studied = self._studied()
        if studied is None:
            subject = "" if self._subject_id is None else self._subject_name(self._subject_id)
            self._explain(question, question, subject, lambda: None)
            return
        course, first = studied.course, studied.first
        self._explain(question, question, course.title, lambda: part_about(course, first, question))

    def _explain(
        self, shown: str, request: str, title: str, find_pages: Callable[[], CoursePart | None]
    ) -> None:
        """Demande une explication.

        Args:
            shown: Demande, telle qu'elle est affichée au-dessus de l'explication.
            request: Demande, telle que l'IA la reçoit.
            title: Titre du cours, ou matière.
            find_pages: Choisit les pages à relire. Exécuté hors du fil Qt.
        """
        exchanges = tuple(self._exchanges)

        def ask() -> None:
            self._show(lambda: WaitingView("Iris cherche comment te l'expliquer…"))
            self._desk.ask(
                lambda teacher: teacher.explain(request, title, find_pages(), exchanges),
                on_done,
                lambda problem: self._on_problem(ask, problem),
            )

        def on_done(explanation: Explanation) -> None:
            self._exchanges.append(Exchange(shown, explanation))
            self._show(self._explain_view)

        self._with_ai(ask)

    # ─── Questions ────────────────────────────────────────────────────────────

    def _ask_step(self) -> None:
        mode, subject_id = self._mode, self._subject_id
        if subject_id is None:
            return
        subject = self._subject_name(subject_id)
        notions = [notion.name for notion in self._notebook.notions(subject_id)]
        turns = tuple(self._turns)
        studied = self._studied()
        part = None if studied is None else part_from(studied.course, studied.first)
        self._show(lambda: WaitingView("Iris prépare la question…"))
        self._desk.ask(
            lambda teacher: teacher.practise(mode, subject, notions, turns, part),
            lambda step: self._on_step(subject, step),
            lambda problem: self._on_problem(self._ask_step, problem),
        )

    def _on_step(self, subject: str, step: PracticeStep) -> None:
        if self._turns:
            self._notebook.record_answer(subject, self._asked_notion, is_right=step.is_right)
        self._asked_notion = step.notion
        number = len(self._turns) + 1

        def on_answer(answer: str) -> None:
            self._turns.append(Turn(step.question, answer))
            self._ask_step()

        def on_restart() -> None:
            self.choose_mode(self._mode)

        self._show(lambda: PracticeView(step, number, on_answer, on_restart))


def _pages_label(part: CoursePart) -> str:
    if part.first == part.last:
        return tr("page {page}").format(page=part.first)
    return tr("pages {first} à {last}").format(first=part.first, last=part.last)
