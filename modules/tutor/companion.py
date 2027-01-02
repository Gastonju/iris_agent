"""Suit l'élève sur sa page de cours et dit quoi montrer : rien, une offre, la pastille…

Ne sait rien de Windows, de Qt ni de l'IA : la page et l'horloge lui sont fournies.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from threading import Event

from modules.tutor.page import AnswerField, Page, PageReader, PageWindow, shows_pdf
from modules.tutor.study_page import Exercise, current_exercise, exercises_of
from modules.tutor.study_signs import (
    Evidence,
    evidence_in,
    is_course_file,
    is_exam,
    is_study_search,
)
from shared.web_address import is_video

# Le temps de voir qu'on s'installe sur la page, sans interrompre qui ne fait que passer.
_OFFER_DELAY_S = 3
_OFFER_DURATION_S = 20
# Une offre refusée ne revient pas sur la page suivante. Ignorée, elle se fait oublier moins
# longtemps : l'élève ne l'a peut-être pas vue.
_REFUSED_PAUSE_S = 10 * 60
_IGNORED_PAUSE_S = 2 * 60
STUCK_AFTER_S = 2 * 60
# Sans page de cours pendant ce temps, la séance est finie : Iris redemandera.
_SESSION_GAP_S = 30 * 60
# « exercices corrigés intégrales » : les pages ouvertes ensuite servent sans doute à étudier.
_SEARCH_LASTS_S = 10 * 60
# Une page charge parfois longtemps. Ensuite, un coup d'œil de temps en temps : certains sites
# passent de l'accueil à une leçon sans changer de titre.
_READ_INTERVAL_S = 1.5
_FIRST_READS = 6
_RECHECK_S = 60
# Lire un long PDF prend une seconde : l'ordinateur ne doit y passer qu'une part de son temps.
_REST_PER_READING_S = 4
# Au-delà, l'ordinateur était en veille : ce temps ne compte pas.
_MAX_TICK_S = 5
_MAX_REMEMBERED_PAGES = 200
# La page a réagi pendant la frappe : c'est peut-être Entrée, ou un compteur de caractères.
_ANSWER_PAUSE_S = 2.5


class Showing(StrEnum):
    """Ce qu'Iris affiche dans le coin de la page."""

    NOTHING = "nothing"
    # Rien de visible, mais l'aide existe si la pastille est déjà là pour un autre module.
    ON_REQUEST = "on_request"
    OFFER = "offer"
    PILL = "pill"
    STUCK = "stuck"


@dataclass(frozen=True)
class Sight:
    """Ce qu'il faut montrer en ce moment, et ce que l'élève vient de répondre."""

    showing: Showing
    window: PageWindow | None = None
    page: Page | None = None
    # Exercices de la page, ou la page entière s'il n'y en a pas de numéroté.
    exercises: tuple[Exercise, ...] = ()
    # Celui où se trouve l'élève, ou celui de sa réponse.
    exercise: Exercise | None = None
    # Réponse terminée, à relire. Seulement si l'élève a demandé de l'aide sur l'exercice.
    attempt: str | None = None


NOTHING = Sight(Showing.NOTHING)


@dataclass
class _KnownPage:
    evidence: Evidence = Evidence.NONE
    reads: int = 0
    next_read_at: float = 0
    # Coup d'œil suivant, tant que la page ne sert pas à étudier.
    recheck_at: float = 0
    seen_s: float = 0
    offered_s: float = 0
    declined: bool = False
    # Dernière lecture, valable jusqu'à la suivante.
    page: Page | None = None


@dataclass
class _Work:
    """Ce qu'on sait du travail de l'élève sur un exercice."""

    fields: tuple[AnswerField, ...]
    stuck_s: float = 0
    asked: bool = False
    helped: bool = False
    # Dernières réponses relues, une par champ.
    judged: tuple[str, ...] = ()
    statement: str = field(default="", repr=False)
    # Temps depuis la dernière touche, et réaction de la page (« Exact », « Pas tout à fait »).
    idle_s: float = 0
    page_reacted: bool = False
    page_reacted_while_typing: bool = False


class Companion:
    """Appelé plusieurs fois par seconde, dit à chaque fois ce qu'il faut afficher."""

    def __init__(
        self,
        reader: PageReader,
        clock: Callable[[], float] = time.monotonic,
        *,
        stopping: Event | None = None,
    ) -> None:
        """Prépare le suivi.

        Args:
            reader: Donne la page affichée.
            clock: Horloge, en secondes.
            stopping: Levé quand le Tutor s'éteint : la lecture d'un PDF s'arrête aussitôt.
        """
        self._reader = reader
        self._clock = clock
        self._stopping = stopping
        self._pages: dict[tuple[int, str], _KnownPage] = {}
        self._works: dict[tuple[tuple[int, str], str], _Work] = {}
        self._last_tick = clock()
        self._last_study = clock()
        self._no_offer_before = clock()
        self._searched_until = clock()
        self._is_accompanying = False

    def tick(self) -> Sight:
        """Regarde la page active, une fois."""
        now = self._clock()
        elapsed = min(now - self._last_tick, _MAX_TICK_S)
        self._last_tick = now
        window = self._reader.active()
        if window is None:
            return NOTHING
        known = self._known(window)
        if known.declined and not self._is_accompanying:
            return Sight(Showing.ON_REQUEST, window, known.page)
        if now - self._last_study > _SESSION_GAP_S:
            self._is_accompanying = False
        page = self._read(window, known, now)
        if page is not None and is_exam(page):
            return NOTHING
        if not self._is_study(known):
            may_study = _is_document(page) or known.evidence is not Evidence.NONE
            return Sight(Showing.ON_REQUEST, window, page) if may_study else NOTHING
        if known.evidence is Evidence.CLEAR:
            self._last_study = now
        known.seen_s += elapsed
        if self._is_accompanying:
            return self._follow(window, page, elapsed)
        return self._offer(window, page, known, elapsed)

    # ─── Choix de l'élève ─────────────────────────────────────────────────────

    def accompany(self) -> None:
        """« Ici, sur la page » : Iris reste sur cette page et sur les suivantes du cours."""
        self._is_accompanying = True
        self._last_study = self._clock()

    def decline(self, window: PageWindow) -> None:
        """« Pas maintenant » : plus d'offre ici, ni ailleurs pendant un moment."""
        self.close_offer(window, pause_s=_REFUSED_PAUSE_S)

    def close_offer(self, window: PageWindow, *, pause_s: float = 0) -> None:
        """Plus d'offre sur cette page, ni ailleurs pendant `pause_s`."""
        self._is_accompanying = False
        self._known(window).declined = True
        self._no_offer_before = self._clock() + pause_s

    def leave_alone(self, window: PageWindow, exercises: Iterable[Exercise]) -> None:
        """L'élève veut chercher seul : plus de question sur ces exercices."""
        for exercise in exercises:
            self._work(window, exercise).asked = True

    def help_with(self, window: PageWindow, exercise: Exercise) -> None:
        """L'élève a demandé de l'aide : ses prochaines réponses seront relues."""
        work = self._work(window, exercise)
        work.asked = work.helped = True
        work.judged = tuple(answer.value for answer in exercise.fields)

    def finish(self, window: PageWindow, exercise: Exercise) -> None:
        """L'exercice est réussi : ses réponses ne sont plus relues."""
        self._work(window, exercise).helped = False

    # ─── Page ─────────────────────────────────────────────────────────────────

    def _known(self, window: PageWindow) -> _KnownPage:
        if window.key not in self._pages and len(self._pages) >= _MAX_REMEMBERED_PAGES:
            self._pages.pop(next(iter(self._pages)))
        named = Evidence.CLEAR if is_course_file(window.title) else Evidence.NONE
        return self._pages.setdefault(window.key, _KnownPage(named))

    def _is_study(self, known: _KnownPage) -> bool:
        """Un seul indice suffit si l'élève étudie déjà, ou vient de chercher un cours."""
        if known.evidence is not Evidence.SOME:
            return known.evidence is Evidence.CLEAR
        return self._is_accompanying or self._clock() < self._searched_until

    def _read(self, window: PageWindow, known: _KnownPage, now: float) -> Page | None:
        """Lit la page tant qu'on y travaille, et de moins en moins si ce n'est pas un cours."""
        is_resting = now < known.recheck_at and not self._is_study(known)
        if now < known.next_read_at or is_resting:
            return known.page
        page = known.page = self._reader.read(window)
        known.next_read_at = now + (self._clock() - now) * _REST_PER_READING_S
        if page is not None and known.evidence is not Evidence.CLEAR:
            known.evidence = max(known.evidence, evidence_in(page))
            if is_study_search(page):
                self._searched_until = now + _SEARCH_LASTS_S
        if not self._is_study(known):
            known.reads += 1
            pause = _READ_INTERVAL_S if known.reads < _FIRST_READS else _RECHECK_S
            known.recheck_at = now + pause
            if not _is_document(page) and known.evidence is Evidence.NONE:
                # Une page ordinaire n'est pas gardée en mémoire.
                known.page = None
        return page

    def _offer(
        self, window: PageWindow, page: Page | None, known: _KnownPage, elapsed: float
    ) -> Sight:
        is_paused = known.offered_s == 0 and self._clock() < self._no_offer_before
        if is_paused or known.seen_s < _OFFER_DELAY_S:
            return Sight(Showing.ON_REQUEST, window, page)
        known.offered_s += elapsed
        if known.offered_s > _OFFER_DURATION_S:
            self.close_offer(window, pause_s=_IGNORED_PAUSE_S)
            return Sight(Showing.ON_REQUEST, window, page)
        return Sight(Showing.OFFER, window, page)

    # ─── Exercice ─────────────────────────────────────────────────────────────

    def _work(self, window: PageWindow, exercise: Exercise) -> _Work:
        return self._works.setdefault((window.key, exercise.name), _Work(exercise.fields))

    def _follow(self, window: PageWindow, page: Page | None, elapsed: float) -> Sight:
        if page is None or is_video(page.address):
            # Le texte d'une page de vidéos est celui des commentaires et des autres vidéos.
            return Sight(Showing.PILL, window, page)
        exercises = exercises_of(page, self._stopping)
        current = current_exercise(page, exercises)
        for exercise in exercises:
            work = self._work(window, exercise)
            self._watch_typing(work, exercise, elapsed)
            attempt = _finished_answer(work, exercise) if work.helped else None
            if attempt is not None:
                work.judged = _values(exercise.fields)
                return Sight(Showing.PILL, window, page, exercises, exercise, attempt)
        work = self._work(window, current)
        work.stuck_s += elapsed if current.is_solvable else 0
        is_stuck = work.stuck_s >= STUCK_AFTER_S and not work.asked
        showing = Showing.STUCK if is_stuck else Showing.PILL
        return Sight(showing, window, page, exercises, current)

    @staticmethod
    def _watch_typing(work: _Work, exercise: Exercise, elapsed: float) -> None:
        statement = exercise.statement()
        page_changed = bool(work.statement) and work.statement != statement
        if _values(work.fields) != _values(exercise.fields):
            # Il écrit : il n'est pas bloqué.
            work.stuck_s = work.idle_s = 0
            work.page_reacted, work.page_reacted_while_typing = False, page_changed
        else:
            work.idle_s += elapsed
            work.page_reacted = work.page_reacted or page_changed
        work.fields, work.statement = exercise.fields, statement


def _is_document(page: Page | None) -> bool:
    """Un PDF, même sans rapport avec un cours : on peut toujours vouloir l'apprendre."""
    if page is None:
        return False
    return page.pdf is not None or shows_pdf(page.title, page.address)


def _finished_answer(work: _Work, exercise: Exercise) -> str | None:
    """Réponse que l'élève vient de finir : il a quitté le champ, ou la page a réagi."""
    if work.idle_s == 0:
        return None
    is_sent = work.page_reacted or (
        work.page_reacted_while_typing and work.idle_s >= _ANSWER_PAUSE_S
    )
    judged = dict(enumerate(work.judged))
    for index, answer in enumerate(exercise.fields):
        is_new = answer.value and answer.value != judged.get(index, "")
        if is_new and (is_sent or not answer.has_focus):
            return answer.value
    return None


def _values(fields: tuple[AnswerField, ...]) -> tuple[str, ...]:
    return tuple(answer.value for answer in fields)
