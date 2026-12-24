"""Contenus du panneau de droite : attente, piste, réussite, problème."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QVBoxLayout

from modules.tutor.lesson import Hint, NewCard
from modules.tutor.parts import choice_button, serif_label, tinted_card
from modules.tutor.study_page import Exercise
from modules.tutor.timeline import Timeline
from shared.ask_ai import PROBLEM_MESSAGES, AiProblem
from shared.i18n.translator import tr, translator
from shared.side_panel.parts import link_button, panel_button, text_label
from shared.side_panel.side_panel import CONTENT_WIDTH_PX
from shared.side_panel.themed_view import ThemedView
from shared.ui_theme.theme import theme_manager

_SKELETON_WIDTHS_PX = (320, 260, 300, 190)
_SKELETON_HEIGHT_PX = 10
_ANSWER_HEIGHT_PX = 38
_LINK_SPACING_PX = 18
_LINKS_PER_ROW = 2
_MAX_ANSWER_CHARS = 500
AI_OFF_TEXTS = (
    "L'IA est coupée pour le Tutor",
    "Les indices, les fiches et les explications viennent de l'IA. Rien n'est envoyé tant "
    "que tu ne l'as pas allumée dans les réglages du Tutor.",
)
PAUSE_TEXT = "L'IA est très demandée. Iris reprend toute seule dans {seconds} secondes…"


class WaitingView(ThemedView):
    """« Iris regarde l'exercice… » et des lignes grises."""

    def __init__(self, text: str, pause_s: int = 0) -> None:
        """Construit la vue.

        Args:
            text: Texte source en français.
            pause_s: Attente demandée par l'IA, qui remplace `{seconds}` dans le texte.
        """
        super().__init__()
        self._text, self._pause_s = text, pause_s
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """Texte d'attente et lignes grises."""
        theme = theme_manager.current
        text = tr(self._text).format(seconds=self._pause_s)
        column.addWidget(text_label(text, theme.slate_500, 13))
        for width in _SKELETON_WIDTHS_PX:
            line = QFrame()
            line.setFixedSize(width, _SKELETON_HEIGHT_PX)
            line.setStyleSheet(f"background: {theme.slate_100}; border-radius: 5px;")
            column.addWidget(line)


class ProblemView(ThemedView):
    """Explique pourquoi l'IA n'a pas répondu, et propose de réessayer."""

    def __init__(self, problem: AiProblem, on_retry: Callable[[], None]) -> None:
        """Construit la vue.

        Args:
            problem: Raison de l'échec.
            on_retry: Relance la même demande.
        """
        super().__init__()
        self._problem, self._on_retry = problem, on_retry
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """Message et bouton."""
        message = tr(PROBLEM_MESSAGES[self._problem])
        column.addWidget(text_label(message, theme_manager.current.slate_700, 13))
        column.addWidget(panel_button(tr("Réessayer"), self._on_retry, primary=False))


class RemovalView(ThemedView):
    """Demande confirmation avant d'effacer une matière : on ne peut pas revenir en arrière."""

    def __init__(
        self, name: str, on_remove: Callable[[], None], on_cancel: Callable[[], None]
    ) -> None:
        """Construit la vue.

        Args:
            name: Matière à effacer.
            on_remove: Appelé si l'élève confirme.
            on_cancel: Appelé s'il renonce.
        """
        super().__init__()
        self._name, self._on_remove, self._on_cancel = name, on_remove, on_cancel
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """Question, conséquence et deux boutons."""
        theme = theme_manager.current
        title = tr("Supprimer « {subject} » ?").format(subject=self._name)
        column.addWidget(serif_label(title, 20))
        text = tr(
            "Ses fiches, ses cours et ta progression seront effacés d'Iris. Tes fichiers PDF, eux, "
            "ne bougent pas."
        )
        column.addWidget(text_label(text, theme.slate_500, 13))
        column.addWidget(panel_button(tr("Garder"), self._on_cancel, primary=True))
        column.addWidget(panel_button(tr("Supprimer"), self._on_remove, primary=False))


class ExerciseListView(ThemedView):
    """« Sur quel exercice ? » : un bouton par exercice de la page."""

    def __init__(
        self, exercises: Sequence[Exercise], on_choose: Callable[[Exercise], None]
    ) -> None:
        """Construit la vue.

        Args:
            exercises: Exercices de la page, dans l'ordre.
            on_choose: Reçoit celui que l'élève choisit.
        """
        super().__init__()
        self._exercises, self._on_choose = exercises, on_choose
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """Question, puis le début de chaque énoncé."""
        theme = theme_manager.current
        question = tr("Sur quel exercice veux-tu un indice ?")
        column.addWidget(text_label(question, theme.slate_900, 14, bold=True))
        for exercise in self._exercises:
            column.addWidget(choice_button(exercise.heading, partial(self._on_choose, exercise)))


class HintView(ThemedView):
    """Une piste numérotée et, si elle aide, sa ligne de points."""

    def __init__(
        self,
        number: int,
        hint: Hint,
        choices: Sequence[tuple[str, Callable[[], None]]],
    ) -> None:
        """Construit la vue.

        Args:
            number: Rang de la piste, à partir de 1.
            hint: La piste.
            choices: Liens vers la suite : texte source en français et action.
        """
        super().__init__()
        self._number, self._hint, self._choices = number, hint, choices
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """Carte de la piste, ligne de points et liens vers la suite."""
        theme = theme_manager.current
        card, inside = tinted_card(theme.slate_100)
        label = tr("Indice {number}").format(number=self._number)
        inside.addWidget(text_label(label, theme.teal, 12, bold=True))
        inside.addWidget(text_label(self._hint.text, theme.slate_900, 14))
        column.addWidget(card)
        _add_timeline(column, self._hint)
        for first in range(0, len(self._choices), _LINKS_PER_ROW):
            links = QHBoxLayout()
            links.setSpacing(_LINK_SPACING_PX)
            links.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            for label, on_click in self._choices[first : first + _LINKS_PER_ROW]:
                links.addWidget(link_button(tr(label), on_click))
            column.addLayout(links)


class SuccessView(ThemedView):
    """« Tu y es » : l'explication, le calcul, et la fiche ajoutée aux révisions."""

    def __init__(
        self,
        answer: str,
        hint: Hint,
        card: NewCard | None,
        on_open: Callable[[], None],
        go_on: tuple[str, Callable[[], None]] | None = None,
    ) -> None:
        """Construit la vue.

        Args:
            answer: Réponse à rappeler dans le titre, vide si elle est trop longue.
            hint: Explication et ligne de points terminée.
            card: Fiche ajoutée, le cas échéant.
            on_open: Ouvre la fenêtre du Tutor.
            go_on: Ce qui reste à faire sur la page : texte source en français et action.
        """
        super().__init__()
        self._answer, self._hint, self._card = answer, hint, card
        self._on_open, self._go_on = on_open, go_on
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """Carte verte, ligne de points, fiche et bouton."""
        theme = theme_manager.current
        done, inside = tinted_card(theme.teal_tint_active)
        title = tr("Tu y es : {answer}").format(answer=self._answer)
        title = title if self._answer else tr("Tu y es !")
        inside.addWidget(text_label(title, theme.teal, 15, bold=True))
        inside.addWidget(text_label(self._hint.text, theme.slate_900, 13))
        column.addWidget(done)
        _add_timeline(column, self._hint)
        if self._card is not None:
            added, inside = tinted_card(theme.bg_card, theme.slate_200)
            label = tr("Ajouté à tes révisions")
            inside.addWidget(text_label(label, theme.slate_900, 13, bold=True))
            inside.addWidget(text_label(self._card.question, theme.slate_500, 12))
            column.addWidget(added)
        if self._go_on is not None:
            label, go_on = self._go_on
            column.addWidget(panel_button(tr(label), go_on, primary=True))
        open_room = tr("Ouvrir la fenêtre Tutor")
        column.addWidget(panel_button(open_room, self._on_open, primary=self._go_on is None))


class AnswerBox(QLineEdit):
    """Champ « Ta réponse », pour une page qui n'en a pas (PDF, livre)."""

    def __init__(self, on_answer: Callable[[str], None]) -> None:
        """Construit le champ.

        Args:
            on_answer: Reçoit la réponse quand l'élève appuie sur Entrée.
        """
        super().__init__()
        self._on_answer = on_answer
        self.setMaxLength(_MAX_ANSWER_CHARS)
        self.setFixedHeight(_ANSWER_HEIGHT_PX)
        self._on_appearance_changed(None)
        theme_manager.theme_changed.connect(self._on_appearance_changed)
        translator.language_changed.connect(self._on_appearance_changed)

    def _on_appearance_changed(self, choice: object) -> None:
        del choice
        theme = theme_manager.current
        self.setPlaceholderText(tr("Ta réponse, puis Entrée"))
        self.setStyleSheet(
            f"color: {theme.slate_900}; background: {theme.bg_card};"
            f" border: 1px solid {theme.slate_200}; border-radius: 10px; padding: 0 12px;"
            f" font-size: 13px; font-family: {theme.font_family};"
        )

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Entrée envoie la réponse, qui reste affichée pour être corrigée."""
        is_enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if is_enter and self.text().strip():
            self._on_answer(self.text().strip())
        elif not is_enter:
            super().keyPressEvent(event)


def _add_timeline(column: QVBoxLayout, hint: Hint) -> None:
    if hint.points:
        column.addWidget(Timeline(hint.points, CONTENT_WIDTH_PX))
