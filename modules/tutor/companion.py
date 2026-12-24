"""Suit l'élève sur sa page de cours et dit quoi montrer : rien, une offre, la pastille…

Ne sait rien de Windows, de Qt ni de l'IA : la page et l'horloge lui sont fournies.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum

from modules.tutor.page import AnswerField, Page, PageReader, PageWindow
from modules.tutor.study_page import Exercise, current_exercise, is_course_file, is_study_page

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
# Une page charge parfois longtemps, mais une page vide ne se relit pas sans fin.
_READ_INTERVAL_S = 1.5
_MAX_READS = 6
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
    OFFER = "offer"
    PILL = "pill"
    STUCK = "stuck"


@dataclass(frozen=True)
class Sight:
    """Ce qu'il faut montrer en ce moment, et ce que l'élève vient de répondre."""

    showing: Showing
    window: PageWindow | None = None
    page: Page | None = None
    exercise: Exercise | None = None
    # Réponse terminée, à relire. Seulement si l'élève a demandé de l'aide sur l'exercice.
    attempt: str | None = None


NOTHING = Sight(Showing.NOTHING)


@dataclass
class _KnownPage:
    is_study: bool | None = None
    reads: int = 0
    next_read_at: float = 0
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

    def __init__(self, reader: PageReader, clock: Callable[[], float] = time.monotonic) -> None:
        """Prépare le suivi.

        Args:
            reader: Donne la page affichée.
            clock: Horloge, en secondes.
        """
        self._reader = reader
        self._clock = clock
        self._pages: dict[tuple[int, str], _KnownPage] = {}
        self._works: dict[tuple[tuple[int, str], str], _Work] = {}
        self._last_tick = clock()
        self._last_study = clock()
        self._no_offer_before = clock()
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
            return NOTHING
        page = self._read(window, known, now)
        if not known.is_study:
            return NOTHING
        if now - self._last_study > _SESSION_GAP_S:
            self._is_accompanying = False
        self._last_study = now
        known.seen_s += elapsed
        if self._is_accompanying:
            return self._follow(window, page, elapsed)
        return self._offer(window, page, known, elapsed)

    # ─── Choix de l'élève ─────────────────────────────────────────────────────

    def accompany(self) -> None:
        """« Ici, sur la page » : Iris reste sur cette page et sur les suivantes du cours."""
        self._is_accompanying = True

    def decline(self, window: PageWindow) -> None:
        """« Pas maintenant » : plus d'offre ici, ni ailleurs pendant un moment."""
        self.close_offer(window, pause_s=_REFUSED_PAUSE_S)

    def close_offer(self, window: PageWindow, *, pause_s: float = 0) -> None:
        """Plus d'offre sur cette page, ni ailleurs pendant `pause_s`."""
        self._is_accompanying = False
        self._known(window).declined = True
        self._no_offer_before = self._clock() + pause_s

    def leave_alone(self, window: PageWindow, exercise: Exercise) -> None:
        """L'élève veut chercher seul : cet exercice ne sera plus proposé."""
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
        return self._pages.setdefault(window.key, _KnownPage())

    def _read(self, window: PageWindow, known: _KnownPage, now: float) -> Page | None:
        """Lit la page tant qu'on ne sait pas ce que c'est, puis seulement si on y travaille."""
        if known.is_study is None and is_course_file(window.title):
            known.is_study = True
        if known.is_study is False or now < known.next_read_at:
            return known.page
        page = known.page = self._reader.read(window)
        known.next_read_at = now + (self._clock() - now) * _REST_PER_READING_S
        if known.is_study is None:
            known.reads += 1
            known.next_read_at = max(known.next_read_at, now + _READ_INTERVAL_S)
            # Un cours peut finir de charger après son titre : on ne conclut « non » qu'à la fin.
            if page is not None and is_study_page(page):
                known.is_study = True
            elif known.reads >= _MAX_READS:
                known.is_study, known.page = False, None
        return page

    def _offer(
        self, window: PageWindow, page: Page | None, known: _KnownPage, elapsed: float
    ) -> Sight:
        if known.declined or known.seen_s < _OFFER_DELAY_S:
            return NOTHING
        if known.offered_s == 0 and self._clock() < self._no_offer_before:
            return NOTHING
        known.offered_s += elapsed
        if known.offered_s > _OFFER_DURATION_S:
            self.close_offer(window, pause_s=_IGNORED_PAUSE_S)
            return NOTHING
        return Sight(Showing.OFFER, window, page)

    # ─── Exercice ─────────────────────────────────────────────────────────────

    def _work(self, window: PageWindow, exercise: Exercise) -> _Work:
        return self._works.setdefault((window.key, exercise.name), _Work(exercise.fields))

    def _follow(self, window: PageWindow, page: Page | None, elapsed: float) -> Sight:
        if page is None:
            return Sight(Showing.PILL, window)
        exercise = current_exercise(page)
        work = self._work(window, exercise)
        self._watch_typing(work, exercise, elapsed)
        attempt = _finished_answer(work, exercise) if work.helped else None
        if attempt is not None:
            work.judged = _values(exercise.fields)
        is_stuck = work.stuck_s >= STUCK_AFTER_S and not work.asked
        showing = Showing.STUCK if is_stuck else Showing.PILL
        return Sight(showing, window, page, exercise, attempt)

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
            work.stuck_s += elapsed if exercise.is_solvable else 0
            work.page_reacted = work.page_reacted or page_changed
        work.fields, work.statement = exercise.fields, statement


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
