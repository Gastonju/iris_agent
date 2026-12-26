"""Relie le plan d'un cours au carnet de l'élève : ses progrès, ses fiches et ses erreurs."""

from __future__ import annotations

from collections.abc import Sequence

from modules.tutor.lesson import NewCard
from modules.tutor.notebook import Card, Notebook, StudiedCourse, Subject
from modules.tutor.outline import Idea, Theme, same_name
from modules.tutor.progress import IdeaState, ThemeProgress, theme_progress
from modules.tutor.quiz import Choice, QuizQuestion
from shared.i18n.translator import tr

# L'IA écrit la formule, puis le sens de chaque lettre : la fiche ne garde que la formule.
_AFTER_FORMULA = " ; "


class LearningPath:
    """Parcours de l'élève dans ses cours. Aucune demande à l'IA."""

    def __init__(self, notebook: Notebook) -> None:
        """Prépare le parcours.

        Args:
            notebook: Carnet de l'élève.
        """
        self._notebook = notebook

    def progress(self, subject_id: int, themes: Sequence[Theme]) -> tuple[ThemeProgress, ...]:
        """Où en est l'élève sur ces thèmes d'un cours de la matière."""
        return theme_progress(
            themes,
            self._notebook.notions(subject_id),
            self._notebook.all_cards(subject_id),
            self._notebook.mistakes(subject_id),
        )

    def cards(self, studied: StudiedCourse, subject_id: int, theme: Theme) -> tuple[Card, ...]:
        """Fiches d'un thème, une par idée, créées si besoin.

        Celles du jour seulement ; toutes si aucune n'est à revoir.
        """
        self._add_missing_cards(studied, subject_id, theme.ideas)
        names = {same_name(idea.title) for idea in theme.ideas}
        every = [self._notebook.due_cards(subject_id), self._notebook.all_cards(subject_id)]
        of_theme = [[card for card in cards if same_name(card.notion) in names] for cards in every]
        return tuple(of_theme[0] or of_theme[1])

    def record(
        self, studied: StudiedCourse, subject: Subject, question: QuizQuestion, choice: Choice
    ) -> None:
        """Note une réponse du quiz. L'idée a désormais sa fiche : la reconnaître ne suffit pas."""
        self._add_missing_cards(studied, subject.id, [question.idea])
        self._notebook.record_answer(
            subject.name,
            question.idea.title,
            is_right=choice.is_right,
            weak_point=choice.confusion,
        )

    def _add_missing_cards(
        self, studied: StudiedCourse, subject_id: int, ideas: Sequence[Idea]
    ) -> None:
        known = {same_name(card.notion) for card in self._notebook.all_cards(subject_id)}
        missing = [_card(idea) for idea in ideas if same_name(idea.title) not in known]
        self._notebook.add_course_cards(studied.id, missing)


def theme_names(themes: Sequence[Theme]) -> dict[str, str]:
    """Thème d'où vient chaque idée, par nom d'idée (voir `same_name`), dans l'ordre du cours."""
    return {same_name(idea.title): theme.title for theme in themes for idea in theme.ideas}


def mistakes_in(themes: Sequence[ThemeProgress]) -> tuple[str, ...]:
    """Erreurs non corrigées de ces thèmes, chacune avec le nom de son idée."""
    return tuple(
        f"{one.idea.title} : {one.mistake}" if one.mistake else one.idea.title
        for theme in themes
        for one in theme.ideas
        if one.state is IdeaState.WEAK
    )


def _card(idea: Idea) -> NewCard:
    question = idea.question or tr("Explique avec tes mots : {title}").format(title=idea.title)
    formula = idea.formula.partition(_AFTER_FORMULA)[0]
    answer = f"{idea.text}\n{formula}" if formula else idea.text
    return NewCard(question, answer, idea.title, idea.page)
