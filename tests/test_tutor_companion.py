"""Tests du suivi : quand Iris propose, se tait, ou relit une réponse."""

from __future__ import annotations

from dataclasses import replace

import pytest

from modules.tutor.companion import STUCK_AFTER_S, Companion, Showing, Sight
from modules.tutor.page import FIELD_MARK, AnswerField, Page, PageWindow
from tests._tutor_scene import AREA, TITLE, WINDOW, FakeReader, bond_page

_TICK_S = 0.5
_OTHER = PageWindow((1, "Actualités"), "Actualités", AREA)
_WIKIPEDIA = "https://fr.wikipedia.org/wiki/Obligation"
# Un seul indice : on lit une encyclopédie pour réviser, ou par curiosité.
_ENTRY = Page("Obligation — Wikipédia", "Une obligation est un titre.", address=_WIKIPEDIA)
_SEARCH = Page(
    "Recherche Google",
    "",
    address="https://www.google.com/search?q=obligation+exercice+corrig%C3%A9",
)
_NEWS = Page("Actualités", "Le cours de l'action a baissé au cours de la journée.")


class _Desk:
    """L'élève devant sa page, avec une horloge que le test avance."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.reader = FakeReader()
        self.companion = Companion(self.reader, lambda: self.now)
        self.attempts: list[str] = []

    def wait(self, seconds: float) -> Sight:
        sight = self._tick()
        for _ in range(round(seconds / _TICK_S)):
            self.now += _TICK_S
            sight = self._tick()
        return sight

    def _tick(self) -> Sight:
        sight = self.companion.tick()
        if sight.attempt is not None:
            self.attempts.append(sight.attempt)
        return sight

    def show(self, page: Page) -> None:
        self.reader.page = page

    def open(self, title: str, page: Page) -> None:
        self.reader.window = PageWindow((1, title), title, AREA)
        self.reader.page = page

    def ask_for_help(self) -> None:
        self.companion.accompany()
        sight = self.wait(1)
        assert sight.window is not None and sight.exercise is not None
        self.companion.help_with(sight.window, sight.exercise)


@pytest.fixture
def desk() -> _Desk:
    return _Desk()


def test_the_offer_waits_a_few_seconds_then_leaves(desk: _Desk) -> None:
    assert desk.wait(2).showing is Showing.ON_REQUEST
    offer = desk.wait(2)
    assert offer.showing is Showing.OFFER
    assert offer.window == WINDOW
    assert desk.wait(25).showing is Showing.ON_REQUEST


def test_an_ordinary_page_is_read_a_few_times_then_once_a_minute(desk: _Desk) -> None:
    desk.reader.window = _OTHER
    desk.show(_NEWS)
    assert desk.wait(60).showing is Showing.NOTHING
    assert desk.reader.reads == 6
    desk.wait(5 * 60)
    assert desk.reader.reads == 11
    # Rien de son contenu n'est gardé.
    assert desk.companion._pages[_OTHER.key].page is None


def test_a_page_that_finishes_loading_late_is_still_recognized(desk: _Desk) -> None:
    desk.show(_NEWS)
    desk.wait(4)
    desk.show(bond_page())
    assert desk.wait(4).showing is Showing.OFFER


def test_a_course_file_is_recognized_even_if_its_text_cannot_be_read(desk: _Desk) -> None:
    """Firefox ne donne pas le texte d'un PDF : son nom suffit."""
    title = "QE_Macro_Lecture_chapter4_2026.pdf — Mozilla Firefox"
    desk.reader.window = PageWindow((1, title), title, AREA)
    desk.reader.page = None
    assert desk.wait(4).showing is Showing.OFFER


def test_a_page_with_a_single_clue_waits_for_a_better_reason(desk: _Desk) -> None:
    desk.open("Obligation", _ENTRY)
    sight = desk.wait(10)
    # Rien de visible : seulement un lien, si la pastille est déjà là pour lire l'article.
    assert (sight.showing, sight.page) == (Showing.ON_REQUEST, _ENTRY)


def test_searching_for_a_lesson_makes_a_single_clue_enough(desk: _Desk) -> None:
    desk.open("Obligation", _ENTRY)
    desk.wait(10)
    desk.open("Recherche", _SEARCH)
    # La page de résultats n'est pas un cours.
    assert desk.wait(5).showing is Showing.NOTHING
    # La page déjà vue est relue tout de suite.
    desk.open("Obligation", _ENTRY)
    offer = desk.wait(4)
    assert (offer.showing, offer.page) == (Showing.OFFER, _ENTRY)
    desk.open("Autre article", _ENTRY)
    desk.reader.window = None
    desk.wait(10 * 60)
    desk.open("Autre article", _ENTRY)
    assert desk.wait(5).showing is Showing.ON_REQUEST


def test_a_single_clue_is_enough_for_someone_already_studying(desk: _Desk) -> None:
    desk.companion.accompany()
    desk.open("Obligation", _ENTRY)
    assert desk.wait(5).showing is Showing.PILL


def test_a_document_that_is_not_a_lesson_can_still_be_studied(desk: _Desk) -> None:
    contract = Page("contrat.pdf", "Contrat de location", address="https://example.org/contrat.pdf")
    desk.open("contrat.pdf", contract)
    sight = desk.wait(30)
    assert (sight.showing, sight.page) == (Showing.ON_REQUEST, contract)


def test_iris_stays_silent_during_a_timed_test(desk: _Desk) -> None:
    desk.companion.accompany()
    page = bond_page("110")
    desk.show(replace(page, text=f"{page.text}\nTemps restant 0:42:10"))
    assert desk.wait(STUCK_AFTER_S + 5).showing is Showing.NOTHING


def test_a_video_has_no_exercise(desk: _Desk) -> None:
    """Le texte de la page est celui des commentaires."""
    desk.companion.accompany()
    title = "Obligations : cours complet - YouTube"
    video = Page(title, bond_page().text, address="https://www.youtube.com/watch?v=x")
    desk.open(title, video)
    sight = desk.wait(STUCK_AFTER_S + 5)
    assert (sight.showing, sight.exercise) == (Showing.PILL, None)


def test_a_site_that_opens_a_lesson_without_changing_its_title_is_noticed(desk: _Desk) -> None:
    desk.open("Khan Academy", Page("Khan Academy", "", address="https://fr.khanacademy.org/"))
    assert desk.wait(30).showing is Showing.NOTHING
    lesson = "https://fr.khanacademy.org/math/derivees"
    desk.show(Page("Khan Academy", "", address=lesson))
    assert any(desk.wait(5).showing is Showing.OFFER for _ in range(13))


def test_a_document_slow_to_read_is_read_less_often(desk: _Desk) -> None:
    desk.companion.accompany()
    desk.wait(5)
    before, slow_read = desk.reader.reads, desk.reader.read

    def read(window: PageWindow) -> Page | None:
        desk.now += 1
        return slow_read(window)

    desk.reader.read = read  # type: ignore[method-assign]
    sight = desk.wait(20)
    # Entre deux lectures, la page déjà lue reste affichée.
    assert sight.page is not None
    assert desk.reader.reads - before <= 7


def test_no_other_application_is_ever_read(desk: _Desk) -> None:
    desk.reader.window = None
    assert desk.wait(30).showing is Showing.NOTHING
    assert desk.reader.reads == 0


def test_after_a_refusal_iris_stays_quiet_on_the_next_page_too(desk: _Desk) -> None:
    desk.wait(4)
    desk.companion.decline(WINDOW)
    assert desk.wait(10).showing is Showing.ON_REQUEST
    desk.reader.window = PageWindow((1, "Exercice 2"), "Exercice 2", AREA)
    assert desk.wait(60).showing is Showing.ON_REQUEST
    # Dix minutes plus tard, sur une autre page, la question peut revenir.
    desk.reader.window = None
    desk.wait(10 * 60)
    desk.reader.window = PageWindow((1, "Exercice 3"), "Exercice 3", AREA)
    assert desk.wait(5).showing is Showing.OFFER


def test_an_offer_left_unanswered_is_forgotten_sooner(desk: _Desk) -> None:
    desk.wait(30)
    desk.reader.window = PageWindow((1, "Exercice 2"), "Exercice 2", AREA)
    assert desk.wait(60).showing is Showing.ON_REQUEST
    desk.reader.window = PageWindow((1, "Exercice 3"), "Exercice 3", AREA)
    assert desk.wait(65).showing is Showing.OFFER


def test_after_opening_the_tutor_the_next_lesson_still_gets_its_offer(desk: _Desk) -> None:
    desk.wait(4)
    desk.companion.close_offer(WINDOW)
    assert desk.wait(5).showing is Showing.ON_REQUEST
    desk.reader.window = PageWindow((1, "Exercice 2"), "Exercice 2", AREA)
    assert desk.wait(5).showing is Showing.OFFER


def test_an_accepted_offer_becomes_the_pill_everywhere(desk: _Desk) -> None:
    desk.companion.accompany()
    assert desk.wait(5).showing is Showing.PILL
    desk.reader.window = PageWindow((1, "Exercice 2"), "Exercice 2", AREA)
    assert desk.wait(5).showing is Showing.PILL
    desk.reader.window = _OTHER
    desk.show(_NEWS)
    assert desk.wait(5).showing is Showing.NOTHING


def test_iris_offers_a_hint_when_nothing_moves(desk: _Desk) -> None:
    desk.companion.accompany()
    assert desk.wait(STUCK_AFTER_S - 2).showing is Showing.PILL
    stuck = desk.wait(4)
    assert stuck.showing is Showing.STUCK
    assert stuck.exercise is not None and stuck.exercise.name == "Exercice 1"


def test_a_student_who_writes_is_not_stuck(desk: _Desk) -> None:
    desk.companion.accompany()
    for answer in ("1", "11", "110"):
        desk.wait(STUCK_AFTER_S - 10)
        desk.show(bond_page(answer, has_focus=True))
    assert desk.wait(5).showing is Showing.PILL


def test_a_refused_hint_is_not_offered_again(desk: _Desk) -> None:
    desk.companion.accompany()
    stuck = desk.wait(STUCK_AFTER_S + 2)
    assert stuck.window is not None and stuck.exercise is not None
    desk.companion.leave_alone(stuck.window, stuck.exercises)
    assert desk.wait(STUCK_AFTER_S * 2).showing is Showing.PILL


def test_a_lesson_is_never_hard(desk: _Desk) -> None:
    """Un cours n'a rien à résoudre : aucun indice, même après dix minutes de lecture."""
    title = "QE_Macro_Lecture_chapter4_2026.pdf - Google Chrome"
    lesson = Page(title, "4.1. Physical capital\n4.2. Growth accounting", visible=(0, 40))
    desk.companion.accompany()
    desk.open(title, lesson)
    sight = desk.wait(STUCK_AFTER_S * 5)
    assert sight.showing is Showing.PILL
    assert sight.exercise is not None and not sight.exercise.is_solvable


def test_the_answer_of_the_second_exercise_is_read_from_the_top_of_the_page(desk: _Desk) -> None:
    """L'élève demande de l'aide sur le deuxième, et quitte le champ : la page montre le premier."""

    def page(answer: str) -> Page:
        text = f"Exercice 1\nPrix ?\n{FIELD_MARK}\nExercice 2\nTaux ?\n{FIELD_MARK}"
        fields = (AnswerField("", ""), AnswerField("", answer))
        return Page(TITLE, text, fields, (0, len(text)))

    desk.show(page(""))
    desk.companion.accompany()
    desk.companion.help_with(WINDOW, desk.wait(2).exercises[1])
    desk.show(page("4 %"))
    desk.wait(3)
    assert desk.attempts == ["4 %"]


def test_the_time_spent_asleep_does_not_count(desk: _Desk) -> None:
    desk.companion.accompany()
    desk.wait(5)
    desk.now += STUCK_AFTER_S * 2
    assert desk.companion.tick().showing is Showing.PILL


def test_answers_are_never_sent_before_help_is_asked(desk: _Desk) -> None:
    desk.companion.accompany()
    desk.wait(2)
    desk.show(bond_page("110", verdict="Pas tout à fait"))
    desk.wait(10)
    assert desk.attempts == []


def test_an_answer_counts_once_when_the_field_is_left(desk: _Desk) -> None:
    desk.ask_for_help()
    desk.show(bond_page("110", has_focus=True))
    desk.wait(10)
    assert desk.attempts == []
    desk.show(bond_page("110"))
    desk.wait(10)
    assert desk.attempts == ["110"]


def test_an_answer_counts_when_the_page_reacts(desk: _Desk) -> None:
    desk.ask_for_help()
    desk.show(bond_page("110", has_focus=True))
    desk.wait(2)
    desk.show(bond_page("110", has_focus=True, verdict="Pas tout à fait"))
    desk.wait(2)
    assert desk.attempts == ["110"]


def test_a_page_that_changes_at_each_key_waits_for_a_pause(desk: _Desk) -> None:
    desk.ask_for_help()
    for answer in ("1", "10", "101,89"):
        desk.show(bond_page(answer, has_focus=True, verdict=f"{len(answer)} caractères"))
        desk.wait(1)
    assert desk.attempts == []
    desk.wait(3)
    assert desk.attempts == ["101,89"]


def test_a_solved_exercise_is_no_longer_read(desk: _Desk) -> None:
    desk.ask_for_help()
    desk.show(bond_page("101,89"))
    sight = desk.wait(2)
    assert desk.attempts == ["101,89"]
    assert sight.window is not None and sight.exercise is not None
    desk.companion.finish(sight.window, sight.exercise)
    desk.show(bond_page("102"))
    desk.wait(5)
    assert desk.attempts == ["101,89"]


def test_an_answer_written_before_the_help_is_not_judged(desk: _Desk) -> None:
    desk.show(bond_page("110"))
    desk.ask_for_help()
    desk.wait(5)
    assert desk.attempts == []


def test_a_new_study_session_starts_with_the_question(desk: _Desk) -> None:
    desk.companion.accompany()
    desk.wait(5)
    desk.reader.window = None
    desk.wait(31 * 60)
    desk.reader.window = PageWindow((1, "Exercice 9"), "Exercice 9", AREA)
    assert desk.wait(5).showing is Showing.OFFER
