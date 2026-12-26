"""Ce qui s'échange pendant une séance : pistes, relectures, fiches et questions."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum


class StudyMode(StrEnum):
    """Façon de travailler, au choix dans la fenêtre."""

    PLAN = "plan"
    MAP = "map"
    GUIDE = "guide"
    EXPLAIN = "explain"
    PODCAST = "podcast"
    CARDS = "cards"
    # L'élève n'a pas encore choisi entre les entraînements qui suivent.
    PRACTICE = "practice"
    QUIZ = "quiz"
    PROGRESSIVE = "progressive"
    ORAL = "oral"


@dataclass(frozen=True)
class TimelinePoint:
    """Un point de la ligne dessinée sous une piste."""

    value: str
    label: str
    note: str = ""
    is_sought: bool = False


@dataclass(frozen=True)
class Hint:
    """Une piste."""

    text: str = field(repr=False)
    points: tuple[TimelinePoint, ...] = ()


@dataclass(frozen=True)
class FirstHint:
    """Première piste, et ce que l'IA a compris de l'exercice."""

    hint: Hint
    subject: str
    notion: str
    # Résultat attendu, calculé sur l'ordinateur. `None` si ce n'est pas un nombre.
    expected: float | None = field(default=None, repr=False)


@dataclass(frozen=True)
class NewCard:
    """Fiche de révision."""

    question: str
    answer: str
    notion: str
    # Page du cours d'où elle vient, 0 si elle ne vient pas d'un cours.
    page: int = 0


@dataclass(frozen=True)
class Review:
    """Relecture d'une réponse de l'élève."""

    is_right: bool
    hint: Hint
    weak_point: str = ""
    card: NewCard | None = None


@dataclass(frozen=True)
class Deck:
    """Fiches préparées à partir d'un cours."""

    subject: str
    cards: tuple[NewCard, ...]


@dataclass(frozen=True)
class Turn:
    """Une question de l'entraînement et la réponse de l'élève."""

    question: str = field(repr=False)
    answer: str = field(repr=False)


@dataclass(frozen=True)
class PracticeStep:
    """Avis sur la dernière réponse, et question suivante (vide à la fin)."""

    is_right: bool
    feedback: str = field(repr=False)
    question: str = field(repr=False)
    notion: str


@dataclass(frozen=True)
class ExplanationStep:
    """Une idée : avec des mots de tous les jours, puis comme le cours la dit."""

    title: str = field(repr=False)
    text: str = field(repr=False)
    in_course: str = field(default="", repr=False)
    # Page du cours où elle se trouve, 0 si aucune.
    page: int = 0


@dataclass(frozen=True)
class Explanation:
    """Explication d'un cours, d'une fiche ou d'une question de l'élève."""

    summary: str = field(repr=False)
    steps: tuple[ExplanationStep, ...] = ()
    example: str = field(default="", repr=False)
    # Faux si le cours n'en parle pas : l'élève doit le savoir.
    is_in_course: bool = True


@dataclass(frozen=True)
class IdeaLesson:
    """Pourquoi une idée est vraie, et de quoi la retenir."""

    text: str = field(repr=False)
    # Astuce de mémoire, vide si aucune ne vaut la peine.
    memory: str = field(default="", repr=False)


@dataclass(frozen=True)
class Lesson:
    """Un thème expliqué du début à la fin."""

    summary: str = field(repr=False)
    # Par nom d'idée. Ce qu'il faut savoir par cœur vient du plan du cours, jamais d'ici.
    ideas: Mapping[str, IdeaLesson] = field(repr=False)
    example: str = field(default="", repr=False)


@dataclass(frozen=True)
class Exchange:
    """Ce que l'élève a demandé, et l'explication d'Iris."""

    question: str = field(repr=False)
    explanation: Explanation
