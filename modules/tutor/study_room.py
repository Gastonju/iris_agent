"""Fait vivre la fenêtre du Tutor : plan, carte, guide, fiches, leçons, podcast, quiz, oral."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date
from functools import lru_cache, partial
from pathlib import Path
from threading import Event
from typing import TypeVar

from PySide6.QtCore import QObject
from PySide6.QtGui import QGuiApplication, QScreen
from PySide6.QtWidgets import QWidget

from modules.tutor.add_course_view import (
    MISSING_FILE_TEXT,
    PDF_PROBLEM_MESSAGES,
    TOO_SHORT_TEXT,
    AddCourseView,
    DraftActions,
)
from modules.tutor.ai_desk import AiDesk
from modules.tutor.course import (
    Course,
    CoursePart,
    course_from_pdf,
    course_from_web,
    pages_around,
    pages_with,
    part_about,
    part_from,
    pdf_key,
    with_figures,
)
from modules.tutor.course_documents import DocumentError, course_from_documents
from modules.tutor.course_draft import CourseDraft
from modules.tutor.course_reading import CourseReading
from modules.tutor.explain_view import ExplainView, Topic
from modules.tutor.flash_card import CARD_WIDTH_PX
from modules.tutor.learning_path import LearningPath, mistakes_in, theme_names
from modules.tutor.lesson import (
    Deck,
    Exchange,
    Explanation,
    Lesson,
    PracticeStep,
    StudyMode,
    Turn,
)
from modules.tutor.lesson_view import LessonView
from modules.tutor.listening_panel import ListeningPanel
from modules.tutor.mind_map import MapChoices, MindMap
from modules.tutor.notebook import Card, Notebook, StudiedCourse, Subject
from modules.tutor.outline import Idea, Theme
from modules.tutor.outline_view import OutlineActions, OutlineView
from modules.tutor.panel_views import (
    AI_OFF_TEXTS,
    PAUSE_TEXT,
    ProblemView,
    RemovalView,
    WaitingView,
)
from modules.tutor.plan_view import PlanView
from modules.tutor.podcast import Episode, episodes_of, has_voices, listening_to
from modules.tutor.podcast_view import EpisodeActions, EpisodesView, EpisodeView
from modules.tutor.practice_choice import PracticeChoice
from modules.tutor.practice_view import PracticeView
from modules.tutor.progress import Step, StepKind, ThemeProgress, weakest_theme
from modules.tutor.quiz import Choice, QuizQuestion, QuizSeries, ideas_to_ask
from modules.tutor.quiz_view import QuizActions, QuizReport, QuizView
from modules.tutor.revision_view import RevisionActions, RevisionView
from modules.tutor.study_guide import StudyGuide
from modules.tutor.teacher import PRACTICE_QUESTIONS, Teacher
from modules.tutor.tutor_window import RoomSummary, TutorWindow, WindowActions
from shared.ask_ai import AiError, AiProblem
from shared.i18n.translator import long_date, tr, translator
from shared.pdf_text.pdf_file import PdfError, PdfProblem
from shared.side_panel.ai_off_view import AiOffView
from shared.ui_theme.theme import theme_manager
from shared.voice.listening import Listening

T = TypeVar("T")
# Un cours lu, et les fiches de sa première partie.
_Prepared = tuple[Course, Deck]
# Un cours, et l'un de ses thèmes (ou une partie d'un long).
_Part = tuple[int, Theme]

# De chaque côté du contenu et dessous : l'ombre de la fiche y tient sans être coupée.
_SHADOW_ROOM_PX = 30
_EXPLAIN_MANY = "Explique-moi les {pages}"
_EXPLAIN_PAGES = "Explique-moi les idées importantes de ces pages, dans l'ordre."
_EXPLAIN_CARD = "Explique-moi cette fiche.\nQuestion : {question}\nRéponse : {answer}"
_EXPLAIN_IDEA = "Explique-moi cette idée du cours : {title}.\nCe que j'en ai retenu : {text}"
_EXPLAIN_QUIZ = (
    "Explique-moi cette question de quiz.\nQuestion : {question}\nMa réponse : {chosen}\n"
    "Bonne réponse : {right}\nIdée du cours : {title}. {text}"
)
_NO_COURSE_TEXT = "Ton plan, la carte et les quiz se font à partir d'un cours. Ajoute le tien."
_QUIZ_WAITING = "Iris prépare tes questions…"
# Vues tirées de la lecture du cours entier.
_OUTLINE_MODES = (StudyMode.PLAN, StudyMode.MAP, StudyMode.GUIDE)
# Une question de plus par erreur à corriger, sans que la séance devienne trop longue.
_MAX_PRACTICE_QUESTIONS = 10


class StudyRoom(QObject):
    """Garde l'état de la fenêtre : la redessiner ne perd ni la question ni la réponse de l'IA."""

    def __init__(
        self,
        notebook: Notebook,
        desk: AiDesk,
        reading: CourseReading,
        draft: CourseDraft,
        *,
        on_open_settings: Callable[[], None],
    ) -> None:
        """Prépare la fenêtre, masquée.

        Args:
            notebook: Carnet de l'élève.
            desk: Accès à l'IA, réservé à cette fenêtre.
            reading: Lecture des cours entiers, qui continue fenêtre fermée.
            draft: Cours en préparation, qui continue fenêtre fermée.
            on_open_settings: Montre les réglages du module dans Iris.
        """
        super().__init__()
        self._notebook = notebook
        self._path = LearningPath(notebook)
        self._desk = desk
        self._reading = reading
        self._draft = draft
        self.listening = ListeningPanel(draft, lambda: self._open_draft(self.listening.window))
        # L'élève ajoute un cours, ou attend ses premières fiches.
        self._is_adding = False
        self._on_open_settings = on_open_settings
        # Demande arrêtée parce que l'IA est coupée.
        self._waiting_for_ai: Callable[[], None] | None = None
        self._subject_id: int | None = None
        self._mode = StudyMode.CARDS
        self._turns: list[Turn] = []
        self._asked_notion = ""
        # Erreurs à corriger pendant l'entraînement en cours.
        self._mistakes: tuple[str, ...] = ()
        # Quiz en cours ou fini, et son thème (`None` pour tout le cours).
        self._series: QuizSeries | None = None
        self._quiz_theme: Theme | None = None
        # Leçons déjà reçues, par cours et par thème : les relire ne redemande rien à l'IA.
        self._lessons: dict[_Part, Lesson] = {}
        # De même pour les épisodes. Un seul garde son écoute : le son prend de la place.
        self._episodes: dict[_Part, Episode] = {}
        self._heard: tuple[_Part, Listening] | None = None
        self._exchanges: list[Exchange] = []
        # Plan, carte ou guide affiché, `None` ailleurs. Par cours, ce qui est ouvert sur la carte.
        self._outline_view: OutlineView | None = None
        # Écran « Ajoute ton cours » affiché, `None` ailleurs.
        self._draft_view: AddCourseView | None = None
        self._map_choices: dict[int, MapChoices] = {}
        # Construit le contenu du milieu, à chaque fois que la fenêtre se redessine.
        self._make_center: Callable[[], QWidget] = self._add_course_view
        self.window = TutorWindow(
            WindowActions(
                choose_subject=self._on_subject_chosen,
                add_course=self.ask_for_course,
                remove_subject=self._confirm_removal,
                choose_mode=self.choose_mode,
            )
        )
        desk.paused.connect(self._on_paused)
        reading.changed.connect(self._refresh_outline)
        draft.changed.connect(self._create_if_wanted)
        theme_manager.theme_changed.connect(self._on_appearance_changed)
        translator.language_changed.connect(self._on_appearance_changed)

    # ─── Ouverture ────────────────────────────────────────────────────────────

    def open(self, screen: QScreen | None = None, subject_id: int | None = None) -> None:
        """Ouvre la fenêtre sur le plan du cours, ou sur les fiches si Iris ne l'a pas lu.

        Args:
            screen: Écran où l'ouvrir, celui du dernier usage par défaut.
            subject_id: Matière à montrer, la dernière travaillée par défaut.
        """
        subjects = self._notebook.subjects()
        if subject_id is None and subjects:
            subject_id = subjects[0].id
        if subject_id is None:
            self.ask_for_course()
        elif not self._is_adding or self._draft.is_empty:
            # Sinon l'élève retrouve le cours qu'il préparait, là où il en était.
            self.choose_subject(subject_id)
        self.window.open_on(screen or self.window.screen() or QGuiApplication.primaryScreen())

    def open_with_page(self, title: str, text: str, address: str, screen: QScreen) -> None:
        """Ouvre la fenêtre sur les fiches d'une page web, préparées si elles ne le sont pas."""
        self._study(title, partial(course_from_web, title, text, address))
        self.window.open_on(screen)

    def open_with_pdf(self, path: Path, screen: QScreen) -> None:
        """Ouvre la fenêtre sur les fiches d'un PDF, préparées si elles ne le sont pas."""
        self.add_pdf(path)
        self.window.open_on(screen)

    def listen(self, title: str, screen: QScreen) -> None:
        """Écoute la vidéo que joue l'ordinateur, et laisse la place pour la regarder.

        Args:
            title: Titre de la vidéo, vide s'il n'est pas connu.
            screen: Écran où elle se trouve.
        """
        if not self._draft.has_ear:
            self._draft.video_title = title
            self.ask_for_course()
            self.window.open_on(screen)
            return
        self.window.close()
        self._draft.listen(title or tr("Vidéo, {day}").format(day=long_date(date.today())))
        self.listening.open(screen)

    def resume(self) -> None:
        """Reprend la demande arrêtée, une fois l'IA allumée dans les réglages."""
        ask = self._waiting_for_ai
        if ask is not None and self.window.isVisible():
            ask()

    def stop_asking(self) -> None:
        """L'IA vient d'être coupée : plus rien ne part, et la fenêtre n'attend plus sa réponse."""
        if self._is_adding:
            # Ses documents sont gardés : il les retrouve, et sait pourquoi rien n'avance.
            self.ask_for_course(AI_OFF_TEXTS[1])
            # L'accord redonné, cette phrase serait fausse : la page se remontre sans elle.
            self._waiting_for_ai = self.ask_for_course
        else:
            self.choose_mode(StudyMode.CARDS)

    def stop(self) -> None:
        """Le Tutor s'éteint : le podcast se tait, et plus rien n'est écouté ni lu."""
        if self._is_adding and self._desk.is_working:
            # Le cours ne se fera pas : l'élève retrouve ses documents, au lieu d'une attente.
            self.ask_for_course()
        self._draft.stop()
        if self._heard is not None and self._mode is StudyMode.PODCAST:
            # L'épisode affiché commanderait une écoute qui n'existe plus.
            self._choose_episode()
        self._stop_listening()

    # ─── Choix de l'élève ─────────────────────────────────────────────────────

    def choose_subject(self, subject_id: int) -> None:
        """Montre une matière : son plan, ou ses fiches si Iris n'a pas encore lu le cours."""
        if subject_id != self._subject_id:
            self._forget_session()
        self._subject_id, self._is_adding = subject_id, False
        if self._themes():
            self.choose_mode(StudyMode.PLAN)
        else:
            self._show_cards()

    def _on_subject_chosen(self, subject_id: int) -> None:
        mode = self._mode
        self.choose_subject(subject_id)
        # Passer d'une carte à l'autre ne doit pas repasser par le plan ni par les fiches.
        if mode in _OUTLINE_MODES:
            self.choose_mode(mode)

    def ask_for_course(self, warning: str = "") -> None:
        """Montre le cours en préparation, vide ou déjà commencé.

        Args:
            warning: Pourquoi le cours n'a pas pu être lu (texte source en français).
        """
        self._desk.forget()
        self._subject_id, self._is_adding = None, True
        self._mode = StudyMode.CARDS
        self._show(lambda: self._add_course_view(warning))
        # Des enregistrements attendaient peut-être depuis le dernier lancement.
        self._draft.resume()

    def add_pdf(self, path: Path) -> None:
        """Prépare les fiches d'un fichier PDF."""
        try:
            key = pdf_key(path)
        except OSError:
            self.ask_for_course(PDF_PROBLEM_MESSAGES[PdfProblem.UNREADABLE])
            return
        self._study(key, lambda cancelled: course_from_pdf(key, path, cancelled))

    def create_course(self) -> None:
        """Fait un cours de tout ce que l'élève a réuni, dès que tout est écrit."""
        self._draft.stop_listening()
        self._draft.is_wanted = True
        self._create_if_wanted()

    def _create_if_wanted(self) -> None:
        view = self._draft_view
        if not self._draft.is_wanted or view is None:
            # L'élève fait autre chose : le cours attend qu'il revienne ici.
            return
        if self._draft.is_writing:
            view.refresh()
            return
        self._draft.is_wanted = False
        if self._draft.is_too_short:
            self.ask_for_course(TOO_SHORT_TEXT)
            return
        documents = self._draft.course_documents()
        try:
            key = documents.key
        except OSError:
            self.ask_for_course(MISSING_FILE_TEXT)
            return
        self._study(key, partial(course_from_documents, documents), self._draft.clear)

    def _open_draft(self, near: QWidget) -> None:
        """Ouvre la fenêtre sur le cours en préparation, sur l'écran de `near`."""
        self.ask_for_course()
        self.window.open_on(near.screen())

    def choose_mode(self, mode: StudyMode) -> None:
        """Change de façon de travailler."""
        if self._subject_id is None:
            return
        if mode is StudyMode.CARDS:
            self._show_cards()
            return
        self._desk.forget()
        self._mode = mode
        if mode in _OUTLINE_MODES:
            self._show(self._outline)
            return
        if mode is StudyMode.EXPLAIN:
            self._with_ai(lambda: self._show(self._explain_view))
            return
        if mode is StudyMode.PODCAST:
            self._choose_episode()
            return
        if mode is StudyMode.PRACTICE:
            self._show(lambda: PracticeChoice(self.choose_mode))
            return
        if mode is StudyMode.QUIZ:
            if self._has_quiz_to_finish():
                self._show(self._quiz)
            else:
                self._start_quiz(None)
            return
        self._turns = []
        self._mistakes = mistakes_in(self._progress())[:_MAX_PRACTICE_QUESTIONS]
        self._ask_step()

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

    def _forget_session(self) -> None:
        """Un autre cours commence : ni quiz, ni explications, ni podcast de celui d'avant."""
        self._exchanges = []
        self._series = None
        self._stop_listening()

    # ─── Contenu du milieu ────────────────────────────────────────────────────

    def _show_cards(self, theme: Theme | None = None) -> None:
        """Montre les fiches du jour, ou celles d'un thème."""
        self._desk.forget()
        self._mode = StudyMode.CARDS
        self._show(lambda: self._revision(theme))

    def _add_course_view(self, warning: str = "") -> QWidget:
        actions = DraftActions(create=self.create_course, listen=self._listen_to_video)
        self._draft_view = AddCourseView(self._draft, actions, warning)
        return self._draft_view

    def _listen_to_video(self) -> None:
        self.listen(self._draft.video_title or "", self.window.screen())

    def _revision(self, theme: Theme | None = None) -> QWidget:
        if self._subject_id is None:
            return self._add_course_view()
        actions = RevisionActions(
            on_graded=self._on_graded,
            on_explain=self._explain_card,
            on_add_course=self.ask_for_course,
        )
        studied, themes = self._studied(), self._themes()
        cards = None
        if themes:
            label = tr("Voir la suite de mon plan")
            actions = replace(actions, continue_label=label, on_continue=self._show_plan)
            if studied is not None and theme is not None:
                cards = self._path.cards(studied, self._subject_id, theme)
        elif studied is not None:
            actions = self._with_next_pages(actions, studied)
        return RevisionView(self._notebook, self._subject_id, actions, theme_names(themes), cards)

    def _with_next_pages(self, actions: RevisionActions, studied: StudiedCourse) -> RevisionActions:
        """Après les fiches, propose de préparer celles de la partie suivante du cours."""
        current = part_from(studied.course, studied.first)
        following = None if current is None else part_from(studied.course, current.last + 1)
        if following is None:
            return actions
        part = following
        label = tr("Continuer le cours")
        if studied.course.is_numbered:
            label = tr("Continuer le cours : {pages}").format(pages=_pages_label(part))
        return replace(
            actions, continue_label=label, on_continue=lambda: self._continue(studied, part)
        )

    def _explain_view(self) -> QWidget:
        studied = self._studied()
        return ExplainView(
            self._exchanges,
            self._explain_question,
            () if studied is None else self._topics(studied),
            on_resume=(
                partial(self.choose_mode, StudyMode.QUIZ) if self._has_quiz_to_finish() else None
            ),
            is_numbered=studied is not None and studied.course.is_numbered,
        )

    def _topics(self, studied: StudiedCourse) -> Sequence[Topic]:
        """Thèmes du cours, ou les pages étudiées tant qu'Iris ne l'a pas lu."""
        themes = self._themes()
        if themes:
            return [Topic(theme.title, partial(self._teach, theme)) for theme in themes]
        part = part_from(studied.course, studied.first)
        if part is None:
            return ()
        label = tr("Explique-moi mon cours")
        if studied.course.is_numbered:
            asked = "Explique-moi la {pages}" if part.first == part.last else _EXPLAIN_MANY
            label = tr(asked).format(pages=_pages_label(part))
        title = studied.course.title
        return (Topic(label, lambda: self._explain(label, _EXPLAIN_PAGES, title, lambda: part)),)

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
        self._outline_view = self._draft_view = None
        center = self._make_center()
        # Ceux-là prennent toute la largeur, et défilent eux-mêmes.
        is_wide = isinstance(center, OutlineView | LessonView | EpisodeView | AddCourseView)
        if not is_wide:
            center.setContentsMargins(_SHADOW_ROOM_PX, 0, _SHADOW_ROOM_PX, _SHADOW_ROOM_PX)
            center.setFixedWidth(CARD_WIDTH_PX + 2 * _SHADOW_ROOM_PX)
        self.window.show_room(summary, center, self._mode, is_wide=is_wide)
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

    def _subject(self) -> Subject | None:
        subjects = self._notebook.subjects()
        return next((subject for subject in subjects if subject.id == self._subject_id), None)

    def _subject_name(self, subject_id: int) -> str:
        names = {subject.id: subject.name for subject in self._notebook.subjects()}
        return names.get(subject_id, "")

    def _themes(self) -> tuple[Theme, ...]:
        """Plan du cours étudié, vide si Iris ne l'a pas encore lu."""
        studied = self._studied()
        return () if studied is None else self._notebook.outline(studied.id).themes

    def _progress(self) -> tuple[ThemeProgress, ...]:
        """Où en est l'élève sur chaque thème du cours étudié."""
        if self._subject_id is None:
            return ()
        return self._path.progress(self._subject_id, self._themes())

    # ─── IA ───────────────────────────────────────────────────────────────────

    def _with_ai(self, ask: Callable[[], None]) -> None:
        """Lance `ask`, ou explique que l'IA est coupée."""
        if self._desk.is_allowed:
            ask()
            return
        self._show(lambda: AiOffView(*AI_OFF_TEXTS, self._on_open_settings))
        self._waiting_for_ai = ask

    def _ask(self, waiting: str, job: Callable[[Teacher], T], on_done: Callable[[T], None]) -> None:
        """Pose une question à l'IA. En cas de problème, l'élève peut la reposer.

        Args:
            waiting: Ce qui s'affiche en attendant (texte source en français).
            job: Question à poser. Exécutée hors du fil Qt.
            on_done: Reçoit la réponse.
        """

        def ask() -> None:
            self._show(lambda: WaitingView(waiting))
            self._desk.ask(job, on_done, lambda problem: self._on_problem(ask, problem))

        self._with_ai(ask)

    def _on_paused(self, pause_s: int) -> None:
        self._show(lambda: WaitingView(PAUSE_TEXT, pause_s))

    def _on_problem(self, retry: Callable[[], None], problem: AiProblem) -> None:
        self._show(lambda: ProblemView(problem, retry))

    # ─── Plan, carte mentale et guide ─────────────────────────────────────────

    def _outline(self) -> QWidget:
        """Plan, carte ou guide du cours étudié."""
        studied, subject_id = self._studied(), self._subject_id
        if studied is None or subject_id is None:
            return self._add_course_view(_NO_COURSE_TEXT)
        course = studied.course
        content: PlanView | MindMap | StudyGuide
        if self._mode is StudyMode.PLAN:
            content = PlanView(
                course.title,
                partial(self._path.progress, subject_id),
                len(self._notebook.due_cards(subject_id)),
                self._follow,
            )
        elif self._mode is StudyMode.MAP:
            choices = self._map_choices.setdefault(studied.id, MapChoices())
            content = MindMap(
                course.title, choices, self._explain_idea, is_numbered=course.is_numbered
            )
        else:
            content = StudyGuide(course.title, is_numbered=course.is_numbered)
        actions = OutlineActions(
            on_read=self._read_course,
            on_stop=self._reading.stop,
            on_choose_course=self._choose_course,
        )
        titles = self._notebook.course_titles(subject_id)
        self._outline_view = OutlineView(content, actions, titles, course.key)
        self._refresh_outline()
        return self._outline_view

    def _refresh_outline(self) -> None:
        view, studied = self._outline_view, self._studied()
        if view is not None and studied is not None:
            state = self._reading.state(studied.id, studied.course)
            view.refresh(self._notebook.outline(studied.id), state)

    def _read_course(self) -> None:
        studied = self._studied()
        if studied is None:
            return
        course_id = studied.id

        def read() -> None:
            self._reading.start(course_id)
            # L'IA était coupée : la carte n'est plus à l'écran.
            if self._outline_view is None:
                self._show(self._outline)

        self._with_ai(read)

    def _choose_course(self, key: str) -> None:
        self._notebook.choose_course(key)
        self._forget_session()
        self._show(self._outline)

    def _show_plan(self) -> None:
        self.choose_mode(StudyMode.PLAN)

    def _follow(self, step: Step) -> None:
        """Fait ce que l'élève a choisi dans son plan."""
        theme = None if step.theme is None else step.theme.theme
        if step.kind is StepKind.REVIEW:
            self._show_cards(theme)
        elif step.kind is StepKind.LESSON and theme is not None:
            self._teach(theme)
        elif step.kind is StepKind.PODCAST and theme is not None:
            self._tell(episodes_of([theme])[0])
        elif step.kind is StepKind.QUIZ:
            self._start_quiz(theme)
        else:
            self.choose_mode(StudyMode.ORAL)

    # ─── Fiches ───────────────────────────────────────────────────────────────

    def _study(
        self,
        key: str,
        load: Callable[[Event], Course],
        on_added: Callable[[], None] = lambda: None,
    ) -> None:
        """Montre les fiches d'un cours, préparées avec sa première partie s'il est nouveau.

        Args:
            key: Voir `Course.key`.
            load: Lit le cours. Exécuté hors du fil Qt. Reçoit l'`Event` levé quand plus aucune
                image ne doit partir.
            on_added: Appelé une fois le cours dans le carnet.
        """
        known = self._notebook.subject_with_course(key)
        if known is not None:
            on_added()
            self._notebook.choose_course(key)
            self.choose_subject(known)
            return
        self._desk.forget()
        self._subject_id, self._is_adding = None, True
        self._mode = StudyMode.CARDS
        self._forget_session()
        # L'IA peut demander d'attendre : le cours n'est lu qu'une fois.
        load = lru_cache(maxsize=1)(load)
        cancelled = self._desk.cancelled

        def make(
            teacher: Teacher, subjects: list[str], notions: tuple[str, ...]
        ) -> _Prepared | str:
            try:
                course = load(cancelled)
                # Lire un long cours prend du temps : l'accord a pu être retiré depuis.
                if self._desk.is_allowed:
                    # L'élève attend. Si l'IA ne peut pas regarder les schémas tout de suite, la
                    # lecture du cours entier s'en chargera.
                    course = with_figures(course, 1, patience_s=0, cancelled=cancelled)
            except PdfError as error:
                return PDF_PROBLEM_MESSAGES[error.problem]
            except DocumentError as error:
                return error.text
            except OSError:
                return MISSING_FILE_TEXT
            if cancelled.is_set():
                # Abandonné pendant la lecture : inutile de déranger l'IA.
                raise AiError(AiProblem.FAILED)
            part = part_from(course, 1)
            if part is None:
                raise AiError(AiProblem.FAILED)
            return course, teacher.make_cards(course.title, part, subjects, notions)

        def on_done(prepared: _Prepared | str) -> None:
            if isinstance(prepared, str):
                self.ask_for_course(prepared)
                return
            course, deck = prepared
            self._subject_id = self._notebook.add_course(deck.subject, course, deck.cards)
            self._is_adding = False
            on_added()
            self._show(self._revision)

        self._ask_for_cards("Iris lit ton cours et prépare tes fiches…", make, on_done)

    def _continue(self, studied: StudiedCourse, part: CoursePart) -> None:
        """Prépare les fiches de la partie suivante du cours."""
        cancelled = self._desk.cancelled

        def make(teacher: Teacher, subjects: list[str], notions: tuple[str, ...]) -> _Prepared:
            course = with_figures(studied.course, part.first, patience_s=0, cancelled=cancelled)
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
        subjects = [subject.name for subject in self._notebook.subjects()]
        notions = self._notebook.notion_names()
        self._ask(waiting, lambda teacher: make(teacher, subjects, notions), on_done)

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

    def _explain_idea(self, idea: Idea) -> None:
        request = _EXPLAIN_IDEA.format(title=idea.title, text=idea.text)
        self._explain_from_plan(idea.title, request, idea)

    def _explain_answer(self, question: QuizQuestion) -> None:
        """Explique une question du quiz, à partir de ce que l'élève a répondu."""
        chosen = None if self._series is None else self._series.chosen
        idea = question.idea
        request = _EXPLAIN_QUIZ.format(
            question=question.text,
            chosen="" if chosen is None else chosen.text,
            right=next(choice.text for choice in question.choices if choice.is_right),
            title=idea.title,
            text=idea.text,
        )
        self._explain_from_plan(question.text, request, idea)

    def _explain_from_plan(self, shown: str, request: str, idea: Idea) -> None:
        studied = self._studied()
        if studied is None:
            return
        course, first = studied.course, studied.first

        def find_pages() -> CoursePart | None:
            if idea.page:
                return pages_around(course, idea.page)
            return part_about(course, first, f"{idea.title} {idea.text}")

        self._mode = StudyMode.EXPLAIN
        self._explain(shown, request, course.title, find_pages)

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

        def on_done(explanation: Explanation) -> None:
            self._exchanges.append(Exchange(shown, explanation))
            self._show(self._explain_view)

        self._ask(
            "Iris cherche comment te l'expliquer…",
            lambda teacher: teacher.explain(request, title, find_pages(), exchanges),
            on_done,
        )

    def _teach(self, theme: Theme) -> None:
        """Explique un thème du début à la fin."""
        studied, subject_id = self._studied(), self._subject_id
        if studied is None or subject_id is None:
            return
        self._desk.forget()
        self._mode = StudyMode.EXPLAIN
        course, key = studied.course, (studied.id, theme)

        def show() -> None:
            self._show(
                lambda: LessonView(
                    theme,
                    self._lessons[key],
                    partial(self._start_quiz, theme),
                    partial(self.choose_mode, StudyMode.EXPLAIN),
                    is_numbered=course.is_numbered,
                )
            )

        def on_done(lesson: Lesson) -> None:
            self._lessons[key] = lesson
            show()

        if key in self._lessons:
            show()
            return
        mistakes = mistakes_in(self._path.progress(subject_id, [theme]))
        pages = [idea.page for idea in theme.ideas if idea.page]
        self._ask(
            "Iris prépare ta leçon…",
            lambda teacher: teacher.teach(theme, mistakes, pages_with(course, pages)),
            on_done,
        )

    # ─── Podcast ──────────────────────────────────────────────────────────────

    def _stop_listening(self) -> None:
        """Coupe le podcast et oublie son son. Le texte est gardé."""
        if self._heard is not None:
            _, listening = self._heard
            self._heard = None
            listening.stop()
            listening.deleteLater()

    def _choose_episode(self) -> None:
        episodes = episodes_of(self._themes())
        if not episodes:
            # Le podcast suit les thèmes du cours : il faut d'abord l'avoir lu.
            self._show_plan()
            return
        self._show(
            lambda: EpisodesView(
                [episode.title for episode in episodes],
                lambda rank: self._tell(episodes[rank]),
                can_speak=has_voices(translator.language),
            )
        )

    def _tell(self, part: Theme) -> None:
        """Fait écouter un épisode. L'IA ne l'écrit qu'une fois."""
        studied, subject_id = self._studied(), self._subject_id
        if studied is None or subject_id is None:
            return
        self._desk.forget()
        self._mode = StudyMode.PODCAST
        if not has_voices(translator.language):
            self._choose_episode()
            return
        course, key = studied.course, (studied.id, part)

        def on_done(episode: Episode) -> None:
            self._episodes[key] = episode
            self._show(lambda: self._episode(key))

        if key in self._episodes:
            on_done(self._episodes[key])
            return
        mistakes = mistakes_in(self._path.progress(subject_id, [part]))
        pages = [idea.page for idea in part.ideas if idea.page]
        self._ask(
            "Iris écrit ton épisode…",
            lambda teacher: teacher.podcast(part, mistakes, pages_with(course, pages)),
            on_done,
        )

    def _episode(self, key: _Part) -> QWidget:
        part = key[1]
        episodes = episodes_of(self._themes())
        rank = episodes.index(part) if part in episodes else len(episodes)
        following = episodes[rank + 1 : rank + 2]
        actions = EpisodeActions(
            on_back=partial(self.choose_mode, StudyMode.PODCAST),
            on_quiz=partial(self._start_quiz, part),
            on_next=partial(self._tell, following[0]) if following else None,
        )
        return EpisodeView(part.title, self._episodes[key], self._listening(key), actions)

    def _listening(self, key: _Part) -> Listening:
        """Écoute de cet épisode, reprise là où l'élève l'a laissée si c'était la dernière."""
        if self._heard is None or self._heard[0] != key:
            self._stop_listening()
            listening = listening_to(self._episodes[key])
            listening.setParent(self)
            # Le temps de lire le titre, les premières phrases sont prêtes.
            listening.prepare()
            self._heard = (key, listening)
        return self._heard[1]

    # ─── Quiz ─────────────────────────────────────────────────────────────────

    def _has_quiz_to_finish(self) -> bool:
        return self._series is not None and self._series.current is not None

    def _start_quiz(self, theme: Theme | None) -> None:
        """Interroge l'élève sur un thème, ou sur tout ce qu'il a commencé.

        Les idées sont choisies d'après ses réponses d'avant.
        """
        themes = self._themes() if theme is None else (theme,)
        if self._subject_id is None or not themes:
            # Rien à demander avant d'avoir lu le cours : le plan le propose.
            self._show_plan()
            return
        self._desk.forget()
        self._mode = StudyMode.QUIZ
        asked = ideas_to_ask(self._path.progress(self._subject_id, themes))

        def on_written(questions: tuple[QuizQuestion, ...]) -> None:
            self._ask(_QUIZ_WAITING, lambda teacher: teacher.check_quiz(questions), on_checked)

        def on_checked(questions: tuple[QuizQuestion, ...]) -> None:
            if not questions:
                self._on_problem(partial(self._start_quiz, theme), AiProblem.FAILED)
                return
            self._series, self._quiz_theme = QuizSeries(questions), theme
            self._show(self._quiz)

        self._ask(_QUIZ_WAITING, lambda teacher: teacher.write_quiz(asked), on_written)

    def _quiz(self) -> QWidget:
        series, theme = self._series, self._quiz_theme
        if series is None:
            return PracticeChoice(self.choose_mode)
        title = tr("Quiz sur tout le cours") if theme is None else theme.title
        actions = QuizActions(
            on_answer=self._on_quiz_answer,
            on_explain=self._explain_answer,
            on_end=lambda: self._show(self._quiz),
            on_again=partial(self._start_quiz, theme),
            on_plan=self._show_plan,
        )
        if series.current is None:
            return QuizReport(series, title, actions)
        return QuizView(series, title, actions)

    def _on_quiz_answer(self, question: QuizQuestion, choice: Choice) -> None:
        studied, subject = self._studied(), self._subject()
        if studied is not None and subject is not None:
            self._path.record(studied, subject, question, choice)
            self._on_graded()

    # ─── Questions ────────────────────────────────────────────────────────────

    def _ask_step(self) -> None:
        mode, subject_id = self._mode, self._subject_id
        if subject_id is None:
            return
        subject = self._subject_name(subject_id)
        notions = [notion.name for notion in self._notebook.notions(subject_id)]
        turns, mistakes, total = tuple(self._turns), self._mistakes, self._practice_total()
        part = self._practice_part()
        self._ask(
            "Iris prépare la question…",
            lambda teacher: teacher.practise(
                mode, subject, notions, turns, part, total=total, mistakes=mistakes
            ),
            lambda step: self._on_step(subject, step),
        )

    def _practice_total(self) -> int:
        """Plus l'élève a d'erreurs à corriger, plus l'entraînement est long."""
        return min(PRACTICE_QUESTIONS + len(self._mistakes), _MAX_PRACTICE_QUESTIONS)

    def _practice_part(self) -> CoursePart | None:
        """Pages du thème le plus raté, ou la partie du cours qu'il étudie."""
        studied = self._studied()
        if studied is None:
            return None
        weakest = weakest_theme(self._progress())
        if weakest is not None:
            pages = [idea.page for idea in weakest.theme.ideas if idea.page]
            part = pages_with(studied.course, pages)
            if part is not None:
                return part
        return part_from(studied.course, studied.first)

    def _on_step(self, subject: str, step: PracticeStep) -> None:
        if self._turns:
            self._notebook.record_answer(subject, self._asked_notion, is_right=step.is_right)
        self._asked_notion = step.notion
        number, total = len(self._turns) + 1, self._practice_total()

        def on_answer(answer: str) -> None:
            self._turns.append(Turn(step.question, answer))
            self._ask_step()

        def on_restart() -> None:
            self.choose_mode(self._mode)

        self._show(lambda: PracticeView(step, number, total, on_answer, on_restart))


def _pages_label(part: CoursePart) -> str:
    if part.first == part.last:
        return tr("page {page}").format(page=part.first)
    return tr("pages {first} à {last}").format(first=part.first, last=part.last)
