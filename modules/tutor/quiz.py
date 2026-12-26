"""Quiz à choix multiples : quelles idées demander, et dans quel ordre selon les réponses."""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

from modules.tutor.outline import Idea
from modules.tutor.progress import IdeaProgress, IdeaState, ThemeProgress

# Deux questions par idée : une douzaine de questions, plus celles qui reviennent après une erreur.
IDEAS_PER_SERIES = 6
# Une question ratée revient un peu plus loin : tout de suite, l'élève répondrait de mémoire.
RETRY_AFTER = 3
MAX_TRIES = 3
_ASKED_FIRST = (IdeaState.WEAK, IdeaState.NEW, IdeaState.LEARNING, IdeaState.KNOWN)


@dataclass(frozen=True)
class Choice:
    """Une des réponses proposées."""

    text: str = field(repr=False)
    is_right: bool = False
    # Ce que confond l'élève qui la choisit, vide pour la bonne réponse.
    confusion: str = field(default="", repr=False)


@dataclass(frozen=True)
class QuizQuestion:
    """Une question et ses réponses, dans l'ordre où elles s'affichent."""

    idea: Idea
    text: str = field(repr=False)
    choices: tuple[Choice, ...]
    # Pourquoi la bonne réponse est juste.
    reason: str = field(default="", repr=False)
    # Demande de se servir de l'idée, pas seulement de l'avoir comprise.
    is_hard: bool = False


class QuizSeries:
    """Série de questions : une erreur revient, une bonne réponse fait avancer."""

    def __init__(
        self,
        questions: Sequence[QuizQuestion],
        shuffle: Callable[[list[Choice]], None] = random.shuffle,
    ) -> None:
        """Prépare la série.

        Args:
            questions: Questions, une ou deux par idée.
            shuffle: Change l'ordre des réponses.
        """
        self._shuffle = shuffle
        # Comprendre toutes les idées d'abord, puis s'en servir.
        self._queue = [self._shuffled(one) for one in sorted(questions, key=lambda q: q.is_hard)]
        self._tries: dict[str, int] = {}
        self._done = 0
        self.ideas = tuple(dict.fromkeys(question.idea for question in questions))
        # Idées où l'élève s'est trompé au moins une fois.
        self.failed: set[Idea] = set()
        # Sa réponse à la question en cours, `None` tant qu'il cherche.
        self.chosen: Choice | None = None

    @property
    def current(self) -> QuizQuestion | None:
        """Question à poser, `None` à la fin."""
        return self._queue[0] if self._queue else None

    @property
    def progress(self) -> float:
        """Part de la série déjà faite, de 0 à 1."""
        total = self._done + len(self._queue)
        return self._done / total if total else 1.0

    def choose(self, choice: Choice) -> bool:
        """Retient la réponse de l'élève.

        Returns:
            Vrai si elle dit ce qu'il sait. Faux si la question lui avait déjà été expliquée, ou
            s'il s'est déjà trompé sur cette idée : réussir juste après ne prouve rien.
        """
        question = self.current
        if question is None or self.chosen is not None:
            return False
        self.chosen = choice
        is_telling = question.idea not in self.failed
        self._tries[question.text] = self._tries.get(question.text, 0) + 1
        if not choice.is_right:
            self.failed.add(question.idea)
        return is_telling

    def advance(self) -> None:
        """Passe à la question suivante."""
        if self.current is None or self.chosen is None:
            return
        question, choice = self._queue.pop(0), self.chosen
        self.chosen = None
        if choice.is_right or self._tries[question.text] >= MAX_TRIES:
            self._done += 1
        else:
            self._queue.insert(RETRY_AFTER, self._shuffled(question))

    def _shuffled(self, question: QuizQuestion) -> QuizQuestion:
        choices = list(question.choices)
        self._shuffle(choices)
        return replace(question, choices=tuple(choices))


def ideas_to_ask(themes: Sequence[ThemeProgress]) -> tuple[IdeaProgress, ...]:
    """Idées de la prochaine série : les ratées, puis les nouvelles, puis celles à consolider.

    Args:
        themes: Un thème, ou tous. L'élève n'est alors pas interrogé sur ceux qu'il n'a pas
            commencés, sauf s'il n'en a commencé aucun.
    """
    started = [theme for theme in themes if not theme.is_new] or themes[:1]
    ideas = (one for theme in started for one in theme.ideas)
    return tuple(sorted(ideas, key=lambda one: _ASKED_FIRST.index(one.state)))[:IDEAS_PER_SERIES]
