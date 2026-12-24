"""Tests de l'exercice en cours et du nom de la page."""

from __future__ import annotations

import pytest

from modules.tutor.page import FIELD_MARK, AnswerField, Page
from modules.tutor.study_page import current_exercise, page_title
from tests._tutor_scene import bond_page


def _page(title: str, text: str, *values: str, visible: tuple[int, int] | None = None) -> Page:
    fields = tuple(AnswerField("", value) for value in values)
    return Page(title, text, fields, visible or (0, len(text)))


@pytest.mark.parametrize(
    "window_title",
    [
        "Évaluer une obligation - Google Chrome",
        "Évaluer une obligation - Personnel - Microsoft\u200b Edge",
        "Évaluer une obligation — Mozilla Firefox",
        "Évaluer une obligation.pdf - Adobe Acrobat Reader (64-bit)",
        "(3) Évaluer une obligation - Brave",
        "Évaluer une obligation.docx - Word",
        "Évaluer une obligation - YouTube - Google Chrome",
        "Évaluer une obligation - Google Docs - Mozilla Firefox",
        "Évaluer une obligation.pptx - PowerPoint",
        "Évaluer une obligation",
    ],
)
def test_the_page_title_loses_the_name_of_the_application(window_title: str) -> None:
    assert page_title(window_title) == "Évaluer une obligation"


def test_the_name_of_a_file_is_written_with_spaces() -> None:
    assert page_title("Macro_Lecture_4.pdf - Google Chrome") == "Macro Lecture 4"
    assert page_title("La fonction snake_case - Google Chrome") == "La fonction snake_case"


def test_the_exercise_keeps_the_answers_apart_from_the_statement() -> None:
    exercise = current_exercise(bond_page("110"))
    assert exercise.name == "Exercice 1"
    assert exercise.is_solvable
    assert "110" not in exercise.statement()
    assert "[110]" in exercise.with_answers()
    assert "chapitre 4" not in exercise.statement()


_TWO_EXERCISES = (
    f"Exercice 1\nPremier énoncé\n{FIELD_MARK}\nExercice 2\nSecond énoncé\n{FIELD_MARK}\n"
)


def test_the_field_being_filled_tells_the_exercise() -> None:
    fields = (AnswerField("", "12"), AnswerField("", "7", has_focus=True))
    exercise = current_exercise(Page("TD", _TWO_EXERCISES, fields, (0, 10)))
    assert exercise.name == "Exercice 2"
    assert [answer.value for answer in exercise.fields] == ["7"]


def test_otherwise_the_first_exercise_on_screen_is_chosen() -> None:
    second = _TWO_EXERCISES.index("Exercice 2")
    seen = (second - 5, len(_TWO_EXERCISES))
    assert current_exercise(_page("TD", _TWO_EXERCISES, "", "", visible=seen)).name == "Exercice 2"


def test_a_long_exercise_that_fills_the_screen_is_found() -> None:
    inside = _TWO_EXERCISES.index("Second")
    page = _page("TD", _TWO_EXERCISES, "", "", visible=(inside, inside + 6))
    assert current_exercise(page).name == "Exercice 2"


def test_a_lesson_without_exercise_has_nothing_to_solve() -> None:
    exercise = current_exercise(_page("Les obligations - Google Chrome", "Cours de finance"))
    assert exercise.name == "Les obligations"
    assert not exercise.is_solvable
