"""Tests des quiz et des leçons que l'IA écrit : ce qu'elle reçoit, et ce qu'Iris refuse."""

from __future__ import annotations

from typing import Any

import pytest

from modules.tutor.course import CoursePart
from modules.tutor.lesson import StudyMode
from modules.tutor.outline import Idea, Theme
from modules.tutor.progress import IdeaProgress, IdeaState
from modules.tutor.quiz import QuizQuestion
from modules.tutor.teacher import Teacher
from scripts.dev_tutor import demo_ask
from shared.ask_ai import AiError
from tests._tutor_scene import FakeAi, lesson, quiz, quiz_check, quiz_question

_COUPON = Idea("Coupon", "Les intérêts versés chaque année.")
_NOMINAL = Idea("Nominal", "La somme rendue à la fin.")
_ASKED = (
    IdeaProgress(_COUPON, IdeaState.WEAK, 0.2, "Tu confonds coupon et nominal."),
    IdeaProgress(_NOMINAL),
)


def _written(*questions: dict[str, Any]) -> tuple[QuizQuestion, ...]:
    """Questions que l'IA écrit, une fois les mauvaises écartées."""
    return Teacher("fr", FakeAi(quiz(*questions))).write_quiz(_ASKED)


def test_a_quiz_knows_the_mistakes_of_the_student() -> None:
    ai = FakeAi(quiz(quiz_question(1), quiz_question(2, is_hard=True)))
    first, second = Teacher("fr", ai).write_quiz(_ASKED)
    assert (first.idea, second.idea) == (_COUPON, _NOMINAL)
    assert (first.is_hard, second.is_hard) == (False, True)
    assert "L'élève s'est trompé : Tu confonds coupon et nominal." in ai.texts[0]
    assert [choice.text for choice in first.choices if choice.is_right] == ["À celui qui prête 1"]
    assert all(choice.confusion for choice in first.choices if not choice.is_right)


@pytest.mark.parametrize(
    ("language", "start"), [("fr", "« Tu confonds »"), ("en", "« You are mixing up »")]
)
def test_a_mistake_is_explained_in_the_language_of_iris(language: str, start: str) -> None:
    ai = FakeAi(quiz(quiz_question(1)))
    Teacher(language, ai).write_quiz(_ASKED)
    assert start in ai.rules[0]


def test_the_check_never_says_which_answer_is_the_right_one() -> None:
    ai = FakeAi(quiz_check("A"))
    Teacher("fr", ai).check_quiz(_written(quiz_question(1)))
    # Par ordre alphabétique, sans rien qui signale la bonne réponse.
    assert (
        "A) À celui qui prête 1\nB) À un assureur 1\nC) Au vendeur 1\nD) Aux impôts 1"
        in (ai.texts[0])
    )
    assert "C'est lui qui avance l'argent." not in ai.texts[0]


@pytest.mark.parametrize("accepted", ["B", "AB", ""])
def test_a_question_that_can_be_argued_is_refused(accepted: str) -> None:
    questions = _written(quiz_question(1), quiz_question(2))
    [only] = Teacher("fr", FakeAi(quiz_check(accepted, "A"))).check_quiz(questions)
    assert only.idea == _NOMINAL


@pytest.mark.parametrize(
    "changes",
    [
        # Sur le document, pas sur la matière.
        {"question": "Qui est l'auteur de ce cours ?"},
        {"question": "Quel est l'exemple de la page 4 ?"},
        # Une idée qui n'existe pas.
        {"idea": 9},
        # Deux réponses identiques, ou une de trop peu.
        {"wrong": [{"text": "À celui qui prête 1", "confusion": ""}] * 3},
        {"wrong": [{"text": "Au vendeur", "confusion": ""}]},
        # Une réponse qui se devine.
        {"answer": "Au prêteur, chaque année, tant que l'obligation n'est pas arrivée à la fin"},
        {
            "wrong": [
                {"text": "Au vendeur", "confusion": ""},
                {"text": "À la banque", "confusion": ""},
                {"text": "Toutes les réponses", "confusion": ""},
            ]
        },
    ],
)
def test_a_poor_question_is_refused(changes: dict[str, Any]) -> None:
    [only] = _written(quiz_question(1) | changes, quiz_question(2))
    assert only.idea == _NOMINAL


def test_a_quiz_without_a_good_question_is_a_failure() -> None:
    with pytest.raises(AiError):
        _written(quiz_question(9))


# ─── Leçons ───────────────────────────────────────────────────────────────────

_THEME = Theme("Bases", "Expliquer un coupon.", (_COUPON, _NOMINAL))
_PART = CoursePart(1, 1, "[Page 1]\nLe TIR monte.", {"TIR": "taux interne rendement"})


def test_a_lesson_starts_from_the_mistakes_and_the_pages() -> None:
    ai = FakeAi(lesson(1, 2))
    made = Teacher("fr", ai).teach(_THEME, ["Coupon : Tu confonds."], _PART)
    assert set(made.ideas) == {"Coupon", "Nominal"}
    assert made.ideas["Coupon"].memory == "Un loyer."
    for sent in ("Coupon : Tu confonds.", "[Page 1]", "taux interne rendement", "Expliquer un"):
        assert sent in ai.texts[0]


def test_a_lesson_keeps_the_ideas_that_are_explained() -> None:
    made = Teacher("fr", FakeAi(lesson(2, 7))).teach(_THEME, [], None)
    assert set(made.ideas) == {"Nominal"}


def test_a_lesson_that_explains_nothing_is_a_failure() -> None:
    with pytest.raises(AiError):
        Teacher("fr", FakeAi(lesson(8))).teach(_THEME, [], None)


def test_a_longer_practice_corrects_old_mistakes() -> None:
    step = {"is_right": True, "feedback": "", "questions": ["Et le prix ?"], "notion": "Prix"}
    ai = FakeAi(step)
    Teacher("fr", ai).practise(
        StudyMode.ORAL, "Finance", [], [], total=8, mistakes=["Coupon : Tu confonds."]
    )
    assert "Pose la question 1 sur 8." in ai.texts[0]
    assert "Coupon : Tu confonds." in ai.texts[0]


def test_the_demo_teaches_and_asks() -> None:
    teacher = Teacher("fr", demo_ask)
    part = CoursePart(1, 1, "[Page 1]\nUne obligation verse un coupon chaque année.")
    themes = teacher.outline("Obligations", part, ())
    ideas = [idea for theme in themes for idea in theme.ideas]
    questions = teacher.write_quiz([IdeaProgress(idea) for idea in ideas])
    assert teacher.check_quiz(questions) == questions
    assert len(questions) == len(ideas)
    assert len(teacher.teach(themes[1], [], part).ideas) == len(themes[1].ideas)
