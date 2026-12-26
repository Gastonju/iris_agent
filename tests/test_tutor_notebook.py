"""Tests du carnet de l'élève : fiches, notions, erreurs et séances."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from modules.tutor.course import Course
from modules.tutor.lesson import NewCard
from modules.tutor.notebook import Notebook

_CARD = NewCard("Que verse un coupon ?", "Des intérêts.", "Coupons")
_OTHER = NewCard("Qu'est-ce que le nominal ?", "La somme remboursée.", "Nominal", page=3)
_COURSE = Course("bonds.pdf|1200", "bonds", ("Coupons", "", "Nominal"), is_numbered=True)


class _Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 21, 10, 0)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> _Clock:
    return _Clock()


@pytest.fixture
def notebook(tmp_path: Path, clock: _Clock) -> Notebook:
    return Notebook(tmp_path / "tutor.db", clock)


def test_a_new_card_is_due_today(notebook: Notebook) -> None:
    subject = notebook.add_cards("Obligations", [_CARD])
    assert [card.question for card in notebook.due_cards(subject)] == [_CARD.question]
    assert notebook.due_cards() == notebook.due_cards(subject)


def test_the_same_card_is_kept_once(notebook: Notebook) -> None:
    subject = notebook.add_cards("Obligations", [_CARD])
    assert notebook.add_cards(" obligations ", [_CARD]) == subject
    assert len(notebook.all_cards(subject)) == 1
    assert len(notebook.subjects()) == 1


def test_a_name_without_its_accents_is_the_same_subject(notebook: Notebook) -> None:
    assert notebook.add_cards("Probabilités", [_CARD]) == notebook.add_cards("PROBABILITES", [])


def test_a_known_card_comes_back_later_and_later(notebook: Notebook, clock: _Clock) -> None:
    subject = notebook.add_cards("Obligations", [_CARD])
    waits = []
    for _ in range(6):
        [card] = notebook.due_cards(subject)
        days = notebook.grade(card, is_known=True)
        assert notebook.due_cards(subject) == ()
        waits.append(days)
        clock.now += timedelta(days=days)
    assert waits == [3, 7, 15, 30, 60, 60]


def test_a_forgotten_card_comes_back_tomorrow_and_starts_over(
    notebook: Notebook, clock: _Clock
) -> None:
    subject = notebook.add_cards("Obligations", [_CARD])
    clock.now += timedelta(days=notebook.grade(notebook.due_cards(subject)[0], is_known=True))
    assert notebook.grade(notebook.due_cards(subject)[0], is_known=False) == 1
    clock.now += timedelta(days=1)
    assert notebook.grade(notebook.due_cards(subject)[0], is_known=True) == 3


def test_a_card_read_again_the_same_day_keeps_its_date(notebook: Notebook) -> None:
    subject = notebook.add_cards("Obligations", [_CARD])
    notebook.grade(notebook.due_cards(subject)[0], is_known=True)
    mastery = notebook.notions(subject)
    for _ in range(3):
        assert notebook.grade(notebook.all_cards(subject)[0], is_known=True) == 3
    assert notebook.notions(subject) == mastery


def test_the_weakest_notion_comes_first(notebook: Notebook) -> None:
    subject = notebook.add_cards("Obligations", [_CARD, _OTHER])
    notebook.record_answer("Obligations", "Coupons", is_right=True)
    notebook.record_answer("Obligations", "Nominal", is_right=False)
    notions = notebook.notions(subject)
    assert [notion.name for notion in notions] == ["Nominal", "Coupons"]
    assert 0 < notions[0].mastery < 0.35 < notions[1].mastery < 1


def test_a_success_with_hints_counts_less(notebook: Notebook) -> None:
    alone = notebook.record_answer("Seul", "Notion", is_right=True)
    helped = notebook.record_answer("Aidé", "Notion", is_right=True, with_help=True)
    assert notebook.notions(helped)[0].mastery < notebook.notions(alone)[0].mastery


def test_the_exercise_of_the_video_leaves_the_notion_to_strengthen(notebook: Notebook) -> None:
    """Une erreur puis une réussite avec des pistes : la barre reste sous la moitié."""
    notebook.record_answer("Obligations", "Flux", is_right=False, with_help=True)
    subject = notebook.record_answer("Obligations", "Flux", is_right=True, with_help=True)
    assert notebook.notions(subject)[0].mastery < 0.5


def test_the_weak_point_is_the_one_of_the_day(notebook: Notebook, clock: _Clock) -> None:
    subject = notebook.record_answer("Obligations", "Flux", is_right=False, weak_point="Premier.")
    notebook.record_answer("Obligations", "Flux", is_right=False, weak_point="Second.")
    assert notebook.weak_point(subject) == "Second."
    clock.now += timedelta(days=1)
    assert notebook.weak_point(subject) == ""


def test_a_mistake_stays_on_its_notion_until_a_right_answer(notebook: Notebook) -> None:
    subject = notebook.add_cards("Obligations", [_CARD, _OTHER])
    for notion in ("Coupons", "Nominal"):
        notebook.record_answer("Obligations", notion, is_right=False, weak_point=f"Non : {notion}")
    assert notebook.mistakes(subject) == {"coupons": "Non : Coupons", "nominal": "Non : Nominal"}
    notebook.record_answer("Obligations", "COUPONS", is_right=True)
    assert notebook.mistakes(subject) == {"nominal": "Non : Nominal"}
    # Retrouver la fiche corrige aussi l'erreur.
    [card] = [card for card in notebook.all_cards(subject) if card.notion == "Nominal"]
    notebook.grade(card, is_known=True)
    assert notebook.mistakes(subject) == {}


def test_a_card_of_a_course_keeps_its_page(notebook: Notebook) -> None:
    subject = notebook.add_course("Obligations", _COURSE, [])
    studied = notebook.last_course(subject)
    assert studied is not None
    notebook.add_course_cards(studied.id, [_OTHER])
    [card] = notebook.due_cards(subject)
    assert (card.course_id, card.page) == (studied.id, 3)
    # Le cours vient d'être supprimé : rien ne revient.
    notebook.forget_subject(subject)
    notebook.add_course_cards(studied.id, [_CARD])
    assert notebook.due_cards() == ()


def test_sessions_are_counted_by_week(notebook: Notebook, clock: _Clock) -> None:
    notebook.add_cards("Obligations", [_CARD])
    clock.now += timedelta(minutes=20)
    notebook.add_cards("Obligations", [_OTHER])
    assert notebook.sessions_this_week() == 1
    clock.now += timedelta(hours=2)
    notebook.record_answer("Obligations", "Coupons", is_right=True)
    assert notebook.sessions_this_week() == 2
    clock.now += timedelta(days=7)
    assert notebook.sessions_this_week() == 0


def test_the_last_subject_used_comes_first(notebook: Notebook, clock: _Clock) -> None:
    notebook.add_cards("Obligations", [_CARD])
    clock.now += timedelta(minutes=1)
    notebook.add_cards("Options", [_OTHER])
    assert [subject.name for subject in notebook.subjects()] == ["Options", "Obligations"]


def test_everything_is_still_there_after_a_restart(notebook: Notebook, tmp_path: Path) -> None:
    notebook.add_cards("Obligations", [_CARD])
    assert len(Notebook(tmp_path / "tutor.db").subjects()) == 1


def test_a_course_is_kept_with_its_pages_and_the_origin_of_its_cards(notebook: Notebook) -> None:
    subject = notebook.add_course("Obligations", _COURSE, [_OTHER])
    assert notebook.subject_with_course(_COURSE.key) == subject
    assert notebook.subject_with_course("autre.pdf|1") is None
    studied = notebook.last_course(subject)
    assert studied is not None
    assert (studied.course, studied.first) == (_COURSE, 1)
    [card] = notebook.due_cards(subject)
    assert (card.course_id, card.page) == (studied.id, 3)


def test_the_next_part_adds_its_cards_and_is_remembered(notebook: Notebook) -> None:
    subject = notebook.add_course("Obligations", _COURSE, [_CARD])
    studied = notebook.last_course(subject)
    assert studied is not None
    notebook.continue_course(studied.id, _COURSE, 3, [_OTHER])
    continued = notebook.last_course(subject)
    assert continued is not None and continued.first == 3
    assert [card.question for card in notebook.due_cards(subject)] == [
        _CARD.question,
        _OTHER.question,
    ]


def test_the_file_of_a_course_and_its_explained_figures_are_kept(notebook: Notebook) -> None:
    course = replace(_COURSE, pdf="https://cours.test/bonds.pdf")
    subject = notebook.add_course("Obligations", course, [_CARD])
    studied = notebook.last_course(subject)
    assert studied is not None and studied.course == course
    explained = replace(course, pages=("Coupons", "", "Nominal\n⟦Schéma : Une courbe.⟧"))
    notebook.continue_course(studied.id, explained, 3, [_OTHER])
    continued = notebook.last_course(subject)
    assert continued is not None and continued.course == explained


def test_a_course_from_before_the_figures_has_no_file(
    notebook: Notebook, clock: _Clock, tmp_path: Path
) -> None:
    subject = notebook.add_course("Obligations", _COURSE, [_CARD])
    with closing(sqlite3.connect(tmp_path / "tutor.db")) as connection, connection:
        connection.execute("DROP TABLE course_files")
    studied = Notebook(tmp_path / "tutor.db", clock).last_course(subject)
    assert studied is not None and studied.course == _COURSE


def test_the_cards_of_the_last_course_come_first(notebook: Notebook) -> None:
    notebook.add_cards("Obligations", [_CARD])
    subject = notebook.add_course("Obligations", _COURSE, [_OTHER])
    assert notebook.due_cards(subject)[0].question == _OTHER.question


def test_a_forgotten_subject_leaves_nothing_behind(notebook: Notebook, tmp_path: Path) -> None:
    kept = notebook.add_cards("Options", [_CARD])
    course = replace(_COURSE, pdf="https://cours.test/bonds.pdf")
    subject = notebook.add_course("Obligations", course, [_CARD, _OTHER])
    notebook.record_answer("Obligations", "Coupons", is_right=False, weak_point="Une erreur.")
    notebook.forget_subject(subject)
    assert [found.id for found in notebook.subjects()] == [kept]
    assert len(notebook.all_cards(kept)) == 1
    assert notebook.subject_with_course(_COURSE.key) is None
    with closing(sqlite3.connect(tmp_path / "tutor.db")) as connection:
        for count in (
            "SELECT COUNT(*) FROM courses",
            "SELECT COUNT(*) FROM course_pages",
            "SELECT COUNT(*) FROM course_files",
            "SELECT COUNT(*) FROM card_sources",
            "SELECT COUNT(*) FROM mistakes",
            "SELECT COUNT(*) FROM notion_mistakes",
        ):
            assert connection.execute(count).fetchone() == (0,)


def test_a_notebook_from_before_the_courses_still_opens(clock: _Clock, tmp_path: Path) -> None:
    path = tmp_path / "ancien.db"
    subject = Notebook(path, clock).add_cards("Macroéconomie", [_CARD])
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("DROP TABLE courses")
        connection.execute("DROP TABLE course_pages")
        connection.execute("DROP TABLE course_files")
        connection.execute("DROP TABLE card_sources")
    notebook = Notebook(path, clock)
    [card] = notebook.due_cards(subject)
    assert (card.question, card.course_id, card.page) == (_CARD.question, None, 0)
    notebook.add_course("Macroéconomie", _COURSE, [_OTHER])
    assert len(notebook.all_cards(subject)) == 2


def test_a_name_with_quotes_is_only_a_name(notebook: Notebook) -> None:
    name = "'); DROP TABLE cards; --"
    subject = notebook.add_cards(name, [_CARD])
    assert notebook.subjects()[0].name == name
    assert len(notebook.all_cards(subject)) == 1
