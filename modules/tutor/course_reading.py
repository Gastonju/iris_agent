"""Lecture d'un cours entier par l'IA, partie après partie, pendant que l'élève travaille.

L'IA ne lit qu'environ une partie par minute. Chacune est gardée dès qu'elle est lue : fermer la
fenêtre, quitter Iris ou atteindre la limite du jour ne perd rien.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, QTimer, Signal

from modules.tutor.ai_desk import AiDesk
from modules.tutor.course import Course, CoursePart, part_from, with_figures
from modules.tutor.notebook import Notebook
from modules.tutor.outline import Theme
from modules.tutor.teacher import Teacher
from shared.ask_ai import AiError, AiProblem

logger = logging.getLogger(__name__)

# Le quota de l'IA est commun à tous ceux qui ont Iris : un livre de 300 pages le viderait. Au-delà,
# l'élève demande la suite.
PARTS_PER_READING = 8
# L'IA annonce souvent une attente trop courte. Personne ne patiente devant la lecture : elle
# insiste plus longtemps qu'une question de l'élève.
READING_PAUSES = 6
# L'élève passe d'abord : la lecture attend que sa question ait sa réponse.
_WAIT_FOR_STUDENT_MS = 1000

_Read = tuple[Course, CoursePart, tuple[Theme, ...]]


@dataclass(frozen=True)
class ReadingState:
    """Où en est la lecture d'un cours."""

    # De 0 à 1.
    progress: float
    # Avant la fin du cours, ou la prochaine pause. L'IA lit environ une partie par minute.
    minutes_left: int
    is_running: bool = False
    # Pourquoi la lecture s'est arrêtée, `None` si elle va bien.
    problem: AiProblem | None = None

    @property
    def is_complete(self) -> bool:
        """Tout le cours est lu."""
        return self.minutes_left == 0


class CourseReading(QObject):
    """Lit un cours à la fois. Rien ne part sans l'accord de l'élève (voir `AiDesk`)."""

    # Une partie de plus est lue, ou la lecture commence ou s'arrête.
    changed = Signal()

    def __init__(
        self,
        notebook: Notebook,
        desk: AiDesk,
        is_student_waiting: Callable[[], bool],
        parent: QObject | None = None,
    ) -> None:
        """Prépare la lecture, sans rien envoyer.

        Args:
            notebook: Carnet où garder ce qui est lu.
            desk: Accès à l'IA, réservé à la lecture.
            is_student_waiting: Vrai si l'élève attend lui-même une réponse de l'IA.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._notebook = notebook
        self._desk = desk
        self._is_student_waiting = is_student_waiting
        self._course_id: int | None = None
        self._is_running = False
        self._problem: AiProblem | None = None
        self._parts_left = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_WAIT_FOR_STUDENT_MS)
        self._timer.timeout.connect(self._read_next)

    def state(self, course_id: int, course: Course) -> ReadingState:
        """Où en est la lecture d'un cours."""
        is_current = course_id == self._course_id
        is_running = is_current and self._is_running
        read_until = self._notebook.outline(course_id).last_page
        unread = _parts_after(course, read_until)
        # La partie en cours de lecture n'est plus dans `_parts_left`.
        allowed = self._parts_left + 1 if is_running else PARTS_PER_READING
        return ReadingState(
            progress=read_until / unread[-1].last if unread else 1.0,
            minutes_left=min(len(unread), allowed),
            is_running=is_running,
            problem=self._problem if is_current else None,
        )

    def start(self, course_id: int) -> None:
        """Lit la suite d'un cours. Un autre cours en train d'être lu s'arrête où il en est."""
        self._desk.forget()
        self._course_id, self._is_running, self._problem = course_id, True, None
        self._parts_left = PARTS_PER_READING
        self._read_next()

    def stop(self) -> None:
        """Arrête la lecture. Ce qui est lu est gardé."""
        self._desk.forget()
        self._timer.stop()
        if self._is_running:
            self._end()

    def _read_next(self) -> None:
        if not self._is_running or self._course_id is None:
            return
        if self._is_student_waiting():
            self._timer.start()
            return
        course_id, studied = self._course_id, self._notebook.course(self._course_id)
        outline = self._notebook.outline(course_id)
        part = None if studied is None else part_from(studied.course, outline.last_page + 1)
        if studied is None or part is None or self._parts_left == 0:
            self._end()
            return
        self._parts_left -= 1
        course, first, cancelled = studied.course, part.first, self._desk.cancelled

        def read(teacher: Teacher) -> _Read:
            explained = with_figures(course, first, cancelled=cancelled)
            pages = part_from(explained, first)
            if pages is None:
                raise AiError(AiProblem.FAILED)
            return explained, pages, teacher.outline(course.title, pages, outline.themes)

        def on_read(answer: _Read) -> None:
            self._notebook.add_reading(course_id, *answer)
            self.changed.emit()
            self._read_next()

        if not self._desk.ask(read, on_read, self._end):
            self._end()
            return
        self.changed.emit()

    def _end(self, problem: AiProblem | None = None) -> None:
        self._is_running, self._problem = False, problem
        if problem is not None:
            logger.info("Lecture du cours arrêtée : %s.", problem)
        self.changed.emit()


def _parts_after(course: Course, page: int) -> list[CoursePart]:
    """Ce qui reste à lire après `page`. Une bibliographie finale n'en fait jamais partie."""
    parts: list[CoursePart] = []
    while (part := part_from(course, page + 1)) is not None:
        parts.append(part)
        page = part.last
    return parts
