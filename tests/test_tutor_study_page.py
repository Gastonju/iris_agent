"""Tests de l'exercice en cours et du nom de la page."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from modules.tutor import study_page
from modules.tutor.page import FIELD_MARK, AnswerField, Page
from modules.tutor.study_page import as_written_in_pdf, exercises_of, page_title
from shared.pdf_text.pdf_file import PdfError, PdfProblem
from tests._pdf_files import sentence, write_pdf
from tests._tutor_scene import bond_page, exercise_on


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
    exercise = exercise_on(bond_page("110"))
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
    exercise = exercise_on(Page("TD", _TWO_EXERCISES, fields, (0, 10)))
    assert exercise.name == "Exercice 2"
    assert [answer.value for answer in exercise.fields] == ["7"]


def test_otherwise_the_first_exercise_on_screen_is_chosen() -> None:
    second = _TWO_EXERCISES.index("Exercice 2")
    seen = (second - 5, len(_TWO_EXERCISES))
    assert exercise_on(_page("TD", _TWO_EXERCISES, "", "", visible=seen)).name == "Exercice 2"


def test_a_long_exercise_that_fills_the_screen_is_found() -> None:
    inside = _TWO_EXERCISES.index("Second")
    page = _page("TD", _TWO_EXERCISES, "", "", visible=(inside, inside + 6))
    assert exercise_on(page).name == "Exercice 2"


def test_a_lesson_without_exercise_has_nothing_to_solve() -> None:
    exercise = exercise_on(_page("Les obligations - Google Chrome", "Cours de finance"))
    assert exercise.name == "Les obligations"
    assert not exercise.is_solvable


def _names(text: str, title: str = "TD 1.pdf - Google Chrome") -> list[str]:
    return [exercise.name for exercise in exercises_of(_page(title, text)) if exercise.is_solvable]


def test_a_sheet_gives_all_its_exercises() -> None:
    text = "Set 1\nProblem 1. Ageing\na) Capital?\nProblem 2. Growth\nProblem 3 Two countries\n"
    exercises = exercises_of(_page("problemset1.pdf", text))
    assert [exercise.name for exercise in exercises] == ["Problem 1", "Problem 2", "Problem 3"]
    assert exercises[0].text == "Problem 1. Ageing\na) Capital?"


def test_a_sheet_that_only_writes_numbers_is_understood() -> None:
    """Les questions 1, 2 d'un exercice ne sont pas de nouveaux exercices."""
    text = "Lab 1\n1. A die?\n2. Bob:\n1. Wins?\n2. Loses?\n3. Two dice?\n10. Ten?\n4) Four?"
    assert _names(text, "Lab1_2019.pdf - Google Chrome") == [f"Question {n}" for n in (1, 2, 3, 4)]
    text = "Les stations\n(R1) Liste des hôtels.\n(R2) Liste des clients."
    assert _names(text, "3-TD-algebre.pdf - Google Chrome") == ["Question R1", "Question R2"]


def test_a_question_without_context_keeps_the_top_of_the_sheet() -> None:
    text = "HOTELS : numéro, nom\n(R1) Liste des hôtels.\n(R2) Liste des clients."
    second = exercises_of(_page("3-TD-algebre.pdf - Google Chrome", text))[1]
    assert second.with_answers() == "HOTELS : numéro, nom\n\n(R2) Liste des clients."
    assert second.heading == "(R2) Liste des clients."


@pytest.mark.parametrize(
    "text",
    [
        "Chapter 4\n4.1. Physical capital\n4.2. Growth accounting",
        "Plan\n1. Elements of the test\n2. Confidence intervals\n3. Normal population",
        "1) Growth over time\n2) Cross-country differences",
    ],
)
def test_the_plan_of_a_lesson_is_not_a_list_of_exercises(text: str) -> None:
    assert _names(text, "Macro_Lecture_chapter4_2026.pdf - Google Chrome") == []


def test_lines_glued_together_do_not_hide_an_exercise() -> None:
    """Edge ne rend pas les retours à la ligne d'un PDF en ligne."""
    text = "SOLOW MODELProblem 1. Ageing (see Problem 9) in Solow modelCo.Problem 2. Growth"
    assert _names(text) == ["Problem 1", "Problem 2"]


def test_the_exercises_of_a_pdf_are_read_in_its_file(tmp_path: Path) -> None:
    """À l'écran, Edge n'en montrait que le premier."""
    headings = ["Exercice 1 Prix d'une obligation", "Exercice 2 Taux de rendement"]
    file = write_pdf(tmp_path / "TD.pdf", *(sentence(heading) for heading in headings))
    page = replace(_page("TD.pdf", "Exercice 1 PrixTaux"), pdf=file)
    assert [exercise.heading for exercise in exercises_of(page)] == headings
    assert exercise_on(page).name == "Exercice 1"


def test_a_summary_and_a_repeated_title_are_not_exercises() -> None:
    text = "Exercice 1 ........ 2\nExercice 2 ........ 3\nExercice 1\nUn\nExercice 1\nPage 2"
    assert _names(text) == ["Exercice 1"]


def test_each_chapter_can_have_its_first_exercise() -> None:
    text = "Exercice 1\nUn\nExercice 2\nDeux\nExercice 1\nTrois"
    assert _names(text) == ["Exercice 1", "Exercice 2", "Exercice 1 (2)"]


def test_the_list_shows_the_start_of_each_statement() -> None:
    text = f"Exercice 1\nCoder la phrase\nsuivante\nExercice 2 : Collections\n{'mot ' * 60}"
    first, second = exercises_of(_page("TD 1.pdf", text))
    assert first.heading == "Exercice 1 Coder la phrase"
    assert second.heading == "Exercice 2 : Collections"


def test_several_questions_are_noticed() -> None:
    text = "Exercice 1\na) Un ?\nb) Deux ?\nExercice 2\nUne seule ?"
    first, second = exercises_of(_page("TD 1.pdf", text))
    assert first.has_several_questions
    assert not second.has_several_questions


def test_a_file_that_disappeared_leaves_the_statement_of_the_screen(tmp_path: Path) -> None:
    [exercise] = exercises_of(
        replace(_page("TD.pdf", "Exercice 1\nPrix ?"), pdf=tmp_path / "TD.pdf")
    )
    assert as_written_in_pdf(exercise) == exercise


def test_an_unreadable_scan_is_not_read_again_and_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    readings: list[Path] = []

    def read(path: Path, *, with_formulas: bool) -> tuple[str, ...]:
        readings.append(path)
        raise PdfError(PdfProblem.SCANNED)

    monkeypatch.setattr(study_page, "read_pdf_safely", read)
    page = replace(_page("TD.pdf", ""), pdf=write_pdf(tmp_path / "TD.pdf", ""))
    for _ in range(3):
        exercises_of(page)
    assert len(readings) == 1
