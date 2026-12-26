"""Où en est l'élève dans son cours : chaque idée, chaque thème, et ce qu'il gagne à faire ensuite.

Rien n'est demandé à l'IA : tout vient de ses réponses et de ses fiches.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum

from modules.tutor.notebook import FIRST_MASTERY, Card, Notion
from modules.tutor.outline import Idea, Theme, same_name

# Retrouvée de tête deux fois, à plusieurs jours d'écart (voir `Notebook.grade`).
_TIMES_TO_KNOW = 2


class IdeaState(StrEnum):
    """Ce que l'élève sait d'une idée."""

    NEW = "new"
    # Sa dernière réponse était fausse.
    WEAK = "weak"
    LEARNING = "learning"
    KNOWN = "known"


@dataclass(frozen=True)
class IdeaProgress:
    """Une idée du cours, et où en est l'élève."""

    idea: Idea
    state: IdeaState = IdeaState.NEW
    # De 0 (jamais vue) à 1.
    mastery: float = 0.0
    # Ce qu'il a confondu la dernière fois, vide s'il a bien répondu depuis.
    mistake: str = field(default="", repr=False)


@dataclass(frozen=True)
class ThemeProgress:
    """Un thème du cours, et où en est l'élève."""

    theme: Theme
    ideas: tuple[IdeaProgress, ...]

    @property
    def share(self) -> float:
        """Ce qui est appris, de 0 à 1."""
        learned = (1.0 if one.state is IdeaState.KNOWN else one.mastery for one in self.ideas)
        return sum(learned) / len(self.ideas) if self.ideas else 0.0

    def titles(self, state: IdeaState) -> tuple[str, ...]:
        """Noms des idées qui en sont là."""
        return tuple(one.idea.title for one in self.ideas if one.state is state)

    @property
    def is_new(self) -> bool:
        """L'élève n'a encore répondu à rien sur ce thème."""
        return len(self.titles(IdeaState.NEW)) == len(self.ideas)


class StepKind(StrEnum):
    """Ce que l'élève peut faire."""

    REVIEW = "review"
    LESSON = "lesson"
    PODCAST = "podcast"
    QUIZ = "quiz"
    ORAL = "oral"


@dataclass(frozen=True)
class Step:
    """Ce qu'il gagne à faire maintenant."""

    kind: StepKind
    # Thème à travailler, `None` si l'étape porte sur tout le cours.
    theme: ThemeProgress | None = None


def theme_progress(
    themes: Sequence[Theme],
    notions: Sequence[Notion],
    cards: Sequence[Card],
    mistakes: Mapping[str, str],
) -> tuple[ThemeProgress, ...]:
    """Où en est l'élève, thème par thème.

    Args:
        themes: Plan du cours.
        notions: Notions de la matière. Chaque idée travaillée en est une, du même nom.
        cards: Fiches de la matière.
        mistakes: Dernière erreur non corrigée, par nom de notion (voir `same_name`).
    """
    mastery = {same_name(notion.name): notion.mastery for notion in notions}
    times_known = {same_name(card.notion): card.times_known for card in cards}

    def progress(idea: Idea) -> IdeaProgress:
        name = same_name(idea.title)
        if name not in mastery:
            return IdeaProgress(idea)
        state = IdeaState.LEARNING
        if name in mistakes or mastery[name] < FIRST_MASTERY:
            state = IdeaState.WEAK
        elif times_known.get(name, 0) >= _TIMES_TO_KNOW:
            state = IdeaState.KNOWN
        return IdeaProgress(idea, state, mastery[name], mistakes.get(name, ""))

    return tuple(ThemeProgress(theme, tuple(map(progress, theme.ideas))) for theme in themes)


def weakest_theme(themes: Sequence[ThemeProgress]) -> ThemeProgress | None:
    """Thème où l'élève a le plus d'erreurs à corriger, `None` s'il n'en a pas."""
    failed = [theme for theme in themes if theme.titles(IdeaState.WEAK)]
    return max(failed, key=lambda one: len(one.titles(IdeaState.WEAK)), default=None)


def next_step(themes: Sequence[ThemeProgress], due_cards: int) -> Step:
    """Ce que l'élève gagne à faire maintenant.

    D'abord ne pas oublier (les fiches du jour), puis corriger ses erreurs, puis avancer dans le
    cours, un thème à la fois.

    Args:
        themes: Où il en est, dans l'ordre du cours.
        due_cards: Fiches à revoir aujourd'hui.
    """
    if due_cards:
        return Step(StepKind.REVIEW)
    weakest = weakest_theme(themes)
    if weakest is not None:
        return Step(StepKind.QUIZ, weakest)
    for theme in themes:
        if theme.titles(IdeaState.NEW):
            return Step(StepKind.LESSON if theme.is_new else StepKind.QUIZ, theme)
    learning = [theme for theme in themes if theme.titles(IdeaState.LEARNING)]
    if learning:
        return Step(StepKind.QUIZ, min(learning, key=lambda one: one.share))
    return Step(StepKind.ORAL)
