"""Tests du parcours de l'élève : ses progrès, la prochaine étape, l'ordre des questions."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from modules.tutor.abbreviations import abbreviations
from modules.tutor.course import Course, CoursePart, pages_with
from modules.tutor.learning_path import LearningPath, mistakes_in, theme_names
from modules.tutor.lesson import NewCard
from modules.tutor.notebook import Notebook, StudiedCourse, Subject
from modules.tutor.outline import Idea, Theme
from modules.tutor.progress import (
    IdeaProgress,
    IdeaState,
    Step,
    StepKind,
    ThemeProgress,
    next_step,
    weakest_theme,
)
from modules.tutor.quiz import (
    IDEAS_PER_SERIES,
    MAX_TRIES,
    RETRY_AFTER,
    Choice,
    QuizQuestion,
    QuizSeries,
    ideas_to_ask,
)

_COUPON = Idea("Coupon", "Les intérêts.", question="Que verse un coupon ?", page=1)
_NOMINAL = Idea("Nominal", "La somme prêtée.", page=2)
_PRICE = Idea("Prix", "Il baisse.", formula="P = C/r ; C : coupon", question="Si r monte ?", page=3)
_BASES, _RATES = Theme("Bases", "", (_COUPON, _NOMINAL)), Theme("Taux", "", (_PRICE,))
_COURSE = Course("bonds.pdf|1", "Les obligations", ("Un.", "Deux.", "Trois."), is_numbered=True)
_SUBJECT = "Obligations"
_RIGHT, _WRONG = Choice("Oui", is_right=True), Choice("Non", confusion="Tu confonds.")


def _theme(states: Mapping[str, IdeaState], title: str = "Bases") -> ThemeProgress:
    ideas = tuple(IdeaProgress(Idea(name, ""), state) for name, state in states.items())
    return ThemeProgress(Theme(title, "", tuple(one.idea for one in ideas)), ideas)


def _question(idea: Idea, *, is_hard: bool = False) -> QuizQuestion:
    text = f"{idea.title} {'dans un cas' if is_hard else 'en général'} ?"
    return QuizQuestion(idea, text, (_RIGHT, _WRONG), is_hard=is_hard)


# ─── Progrès ──────────────────────────────────────────────────────────────────


class _Student:
    """Un élève qui répond, et le temps qui passe."""

    def __init__(self, folder: Path) -> None:
        self.now = datetime(2026, 12, 21, 10, 0)
        self.notebook = Notebook(folder / "tutor.db", lambda: self.now)
        self.path = LearningPath(self.notebook)
        subject_id = self.notebook.add_course(_SUBJECT, _COURSE, [])
        self.subject = Subject(subject_id, _SUBJECT)
        studied = self.notebook.last_course(subject_id)
        assert studied is not None
        self.studied: StudiedCourse = studied

    def answers(self, idea: Idea, choice: Choice) -> None:
        self.path.record(self.studied, self.subject, _question(idea), choice)

    def knows_the_card(self, idea: Idea) -> None:
        """Retrouve la fiche de tête, le jour où elle revient."""
        cards = self.notebook.all_cards(self.subject.id)
        card = next(card for card in cards if card.notion == idea.title)
        self.now += timedelta(days=self.notebook.grade(card, is_known=True))

    def states(self) -> dict[str, IdeaState]:
        themes = self.path.progress(self.subject.id, (_BASES, _RATES))
        return {one.idea.title: one.state for theme in themes for one in theme.ideas}


@pytest.fixture
def student(tmp_path: Path) -> _Student:
    return _Student(tmp_path)


def test_an_idea_goes_from_new_to_known(student: _Student) -> None:
    assert set(student.states().values()) == {IdeaState.NEW}
    student.answers(_COUPON, _WRONG)
    assert student.states()["Coupon"] is IdeaState.WEAK
    student.answers(_COUPON, _RIGHT)
    assert student.states()["Coupon"] is IdeaState.LEARNING
    # Reconnaître la bonne réponse ne suffit pas : il faut la retrouver, à deux dates.
    student.knows_the_card(_COUPON)
    assert student.states()["Coupon"] is IdeaState.LEARNING
    student.knows_the_card(_COUPON)
    assert student.states()["Coupon"] is IdeaState.KNOWN
    assert student.states()["Nominal"] is IdeaState.NEW


def test_a_mistake_is_kept_until_it_is_corrected(student: _Student) -> None:
    student.answers(_COUPON, _WRONG)
    student.answers(_PRICE, _WRONG)
    themes = student.path.progress(student.subject.id, (_BASES, _RATES))
    assert mistakes_in(themes) == ("Coupon : Tu confonds.", "Prix : Tu confonds.")
    student.answers(_COUPON, _RIGHT)
    themes = student.path.progress(student.subject.id, (_BASES, _RATES))
    assert mistakes_in(themes) == ("Prix : Tu confonds.",)


def test_every_idea_gets_one_card(student: _Student) -> None:
    # Une fiche d'une idée du même nom existe déjà : pas de doublon.
    student.notebook.add_cards(_SUBJECT, [NewCard("Et le nominal ?", "Rendu.", "NOMINAL")])
    cards = student.path.cards(student.studied, student.subject.id, _BASES)
    assert {card.question for card in cards} == {"Que verse un coupon ?", "Et le nominal ?"}
    assert student.path.cards(student.studied, student.subject.id, _BASES) == cards
    [price] = student.path.cards(student.studied, student.subject.id, _RATES)
    # La formule, sans la légende de chaque lettre.
    assert (price.answer, price.page) == ("Il baisse.\nP = C/r", 3)


def test_an_idea_without_question_still_has_a_card(student: _Student) -> None:
    cards = student.path.cards(student.studied, student.subject.id, _BASES)
    assert "Explique avec tes mots : Nominal" in {card.question for card in cards}


def test_the_cards_of_a_theme_are_those_of_the_day_first(student: _Student) -> None:
    student.path.cards(student.studied, student.subject.id, _BASES)
    [coupon] = [c for c in student.notebook.all_cards(student.subject.id) if c.notion == "Coupon"]
    student.notebook.grade(coupon, is_known=True)
    [due] = student.path.cards(student.studied, student.subject.id, _BASES)
    assert due.notion == "Nominal"
    student.notebook.grade(due, is_known=True)
    assert len(student.path.cards(student.studied, student.subject.id, _BASES)) == 2


def test_a_theme_name_is_found_from_a_card() -> None:
    assert theme_names((_BASES, _RATES)) == {"coupon": "Bases", "nominal": "Bases", "prix": "Taux"}


# ─── Prochaine étape ──────────────────────────────────────────────────────────

_NEW = _theme({"a": IdeaState.NEW, "b": IdeaState.NEW}, "Nouveau")
_STARTED = _theme({"c": IdeaState.LEARNING, "d": IdeaState.NEW}, "Entamé")
_FAILED = _theme({"e": IdeaState.WEAK, "f": IdeaState.LEARNING}, "Raté")
_WORST = _theme({"g": IdeaState.WEAK, "h": IdeaState.WEAK}, "Très raté")
_LEARNED = _theme({"i": IdeaState.LEARNING, "j": IdeaState.KNOWN}, "Compris")
_KNOWN = _theme({"k": IdeaState.KNOWN}, "Su")


@pytest.mark.parametrize(
    ("themes", "due_cards", "expected"),
    [
        # D'abord ne pas oublier, puis corriger, puis avancer.
        ((_NEW, _FAILED), 3, Step(StepKind.REVIEW)),
        ((_NEW, _FAILED, _WORST), 0, Step(StepKind.QUIZ, _WORST)),
        ((_KNOWN, _NEW, _STARTED), 0, Step(StepKind.LESSON, _NEW)),
        ((_LEARNED, _STARTED, _NEW), 0, Step(StepKind.QUIZ, _STARTED)),
        ((_KNOWN, _LEARNED), 0, Step(StepKind.QUIZ, _LEARNED)),
        ((_KNOWN,), 0, Step(StepKind.ORAL)),
    ],
)
def test_the_next_step_follows_the_student(
    themes: tuple[ThemeProgress, ...], due_cards: int, expected: Step
) -> None:
    assert next_step(themes, due_cards) == expected


def test_no_theme_is_weak_without_a_mistake() -> None:
    assert weakest_theme((_NEW, _LEARNED)) is None


# ─── Questions du quiz ────────────────────────────────────────────────────────


def test_a_series_starts_with_the_mistakes() -> None:
    states = {
        "sue": IdeaState.KNOWN,
        "en cours": IdeaState.LEARNING,
        "nouvelle": IdeaState.NEW,
        "ratée": IdeaState.WEAK,
    }
    asked = [one.idea.title for one in ideas_to_ask((_theme(states),))]
    assert asked == ["ratée", "nouvelle", "en cours", "sue"]


def test_a_big_theme_takes_several_series() -> None:
    many = {f"Idée {number}": IdeaState.NEW for number in range(IDEAS_PER_SERIES + 3)}
    assert len(ideas_to_ask((_theme(many),))) == IDEAS_PER_SERIES


def test_the_whole_course_only_asks_what_was_started() -> None:
    assert {one.idea.title for one in ideas_to_ask((_NEW, _STARTED))} == {"c", "d"}
    # Rien de commencé : le premier thème.
    assert {one.idea.title for one in ideas_to_ask((_NEW, _NEW))} == {"a", "b"}
    assert ideas_to_ask(()) == ()


def _series(*questions: QuizQuestion) -> QuizSeries:
    return QuizSeries(questions, shuffle=lambda _choices: None)


def _asked(series: QuizSeries) -> str:
    assert series.current is not None
    return series.current.text


def test_understanding_comes_before_using() -> None:
    hard, easy = _question(_COUPON, is_hard=True), _question(_NOMINAL)
    series = _series(hard, easy)
    assert _asked(series) == easy.text


def test_a_missed_question_comes_back_later() -> None:
    ideas = [Idea(f"Idée {number}", "") for number in range(5)]
    series = _series(*map(_question, ideas))
    missed = _asked(series)
    assert series.choose(_WRONG)
    series.advance()
    seen = []
    while series.current is not None:
        seen.append(_asked(series))
        # Il vient de lire la réponse : la retrouver maintenant n'est pas noté.
        assert series.choose(_RIGHT) is (seen[-1] != missed)
        series.advance()
    assert seen.index(missed) == RETRY_AFTER
    assert len(seen) == len(ideas)
    assert series.failed == {ideas[0]}
    assert series.progress == 1


def test_a_question_does_not_come_back_forever() -> None:
    series = _series(_question(_COUPON))
    for _ in range(MAX_TRIES):
        series.choose(_WRONG)
        series.advance()
    assert series.current is None


def test_a_question_is_answered_once() -> None:
    series = _series(_question(_COUPON))
    assert series.choose(_WRONG)
    assert not series.choose(_RIGHT)
    assert series.chosen is _WRONG


def test_nothing_moves_before_an_answer() -> None:
    series = _series(_question(_COUPON))
    series.advance()
    assert (series.current is not None, series.progress) == (True, 0)


# ─── Pages et sigles ──────────────────────────────────────────────────────────


def test_only_the_pages_of_the_theme_are_read() -> None:
    part = pages_with(_COURSE, (3, 1, 3, 9, 0))
    assert part == CoursePart(1, 3, "[Page 1]\nUn.\n\n[Page 3]\nTrois.")
    assert pages_with(_COURSE, ()) is None


def test_an_abbreviation_is_explained_with_the_words_of_the_course() -> None:
    early = "Le produit intérieur brut (PIB) monte. Le produit intérieur brut par tête aussi."
    late = "Le PIB baisse. NB : à revoir."
    assert abbreviations(late, (early, late)) == {"PIB": "produit intérieur brut"}


def test_two_words_in_a_row_are_not_an_abbreviation() -> None:
    page = "AG compte deux fois : AG. Il y a grande chance."
    assert abbreviations(page, (page,)) == {}
