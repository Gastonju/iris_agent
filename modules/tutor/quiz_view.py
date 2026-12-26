"""Quiz à choix multiples : une question à la fois, expliquée tout de suite, puis un bilan."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QVBoxLayout, QWidget

from modules.tutor.flash_card import CARD_WIDTH_PX
from modules.tutor.outline import Idea
from modules.tutor.parts import (
    ProgressBar,
    reading_label,
    scroll_to,
    serif_label,
    tinted_card,
)
from modules.tutor.quiz import Choice, QuizQuestion, QuizSeries
from modules.tutor.wrapped_button import WrappedButton
from shared.i18n.translator import tr
from shared.side_panel.parts import link_button, outline_button, panel_button, text_label
from shared.ui_theme.theme import theme_manager

_RIGHT_MARK, _WRONG_MARK = "✓", "✗"


@dataclass(frozen=True)
class QuizActions:
    """Ce que le quiz demande à la fenêtre."""

    # Réponse à noter dans le carnet.
    on_answer: Callable[[QuizQuestion, Choice], None]
    on_explain: Callable[[QuizQuestion], None]
    # Toutes les questions sont passées.
    on_end: Callable[[], None]
    on_again: Callable[[], None]
    on_plan: Callable[[], None]


class QuizView(QWidget):
    """La question en cours. Un clic sur une réponse montre la bonne, et pourquoi."""

    def __init__(self, series: QuizSeries, title: str, actions: QuizActions) -> None:
        """Construit la vue où la série en est.

        Args:
            series: Série de questions, tenue à jour par la vue.
            title: Thème, ou cours entier.
            actions: Ce que les boutons demandent à la fenêtre.
        """
        super().__init__()
        self._series, self._title, self._actions = series, title, actions
        self._page: QWidget | None = None
        # Ce que l'élève doit voir : la question, puis le bouton sous la correction.
        self._target: QWidget = self
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._draw()

    def _draw(self) -> None:
        question = self._series.current
        if question is None:
            return
        if self._page is not None:
            self._column.removeWidget(self._page)
            # Pas tout de suite : la demande vient d'un de ses boutons.
            self._page.hide()
            self._page.deleteLater()
        self._page = self._asked(question)
        self._column.addWidget(self._page)
        self._page.show()
        # Une fois tout placé : une longue correction finit plus bas que la fenêtre.
        QTimer.singleShot(0, self, lambda: scroll_to(self._target))

    def _asked(self, question: QuizQuestion) -> QWidget:
        theme = theme_manager.current
        chosen = self._series.chosen
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        self._target = text_label(self._title, theme.teal, 12, bold=True)
        column.addWidget(self._target)
        column.addWidget(ProgressBar(self._series.progress))
        column.addSpacing(4)
        column.addWidget(reading_label(question.text))
        column.addSpacing(4)
        for choice in question.choices:
            column.addWidget(self._choice_button(choice, chosen))
        if chosen is not None:
            column.addWidget(_correction(question, chosen))
            following = panel_button(tr("Question suivante"), self._on_next, primary=True)
            column.addWidget(following)
            explain = link_button(
                tr("Je n'ai pas compris, explique-moi"),
                partial(self._actions.on_explain, question),
            )
            column.addWidget(explain, 0, Qt.AlignmentFlag.AlignHCenter)
            self._target = explain
        return page

    def _choice_button(self, choice: Choice, chosen: Choice | None) -> WrappedButton:
        theme = theme_manager.current
        background, border, color, mark = theme.bg_card, theme.slate_200, theme.slate_900, ""
        if chosen is not None and choice.is_right:
            background, border, mark = theme.teal_tint_active, theme.teal, _RIGHT_MARK
        elif chosen is choice:
            background, border, mark = theme.amber_surface, theme.amber, _WRONG_MARK
        elif chosen is not None:
            color = theme.slate_500
        button = WrappedButton(None, choice.text, CARD_WIDTH_PX, background, color, mark=mark)
        button.border = border
        button.setEnabled(chosen is None)
        button.clicked.connect(lambda: self._on_choice(choice))
        return button

    def _on_choice(self, choice: Choice) -> None:
        question = self._series.current
        if question is None:
            return
        if self._series.choose(choice):
            self._actions.on_answer(question, choice)
        self._draw()

    def _on_next(self) -> None:
        self._series.advance()
        if self._series.current is None:
            self._actions.on_end()
        else:
            self._draw()


class QuizReport(QWidget):
    """Bilan : ce qui est compris, et ce qu'il faut encore retenir."""

    def __init__(self, series: QuizSeries, title: str, actions: QuizActions) -> None:
        """Construit le bilan d'une série finie.

        Args:
            series: Série de questions.
            title: Thème, ou cours entier.
            actions: Ce que les boutons demandent à la fenêtre.
        """
        super().__init__()
        theme = theme_manager.current
        failed = [idea for idea in series.ideas if idea in series.failed]
        understood = len(series.ideas) - len(failed)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        column.addWidget(text_label(title, theme.teal, 12, bold=True))
        score = tr("Compris du premier coup : {count} sur {total}")
        text = score.format(count=understood, total=len(series.ideas))
        column.addWidget(serif_label(text if failed else tr("Tu as tout compris"), 20))
        note = (
            tr("Voici ce qu'il te reste à retenir. Iris te le redemandera.")
            if failed
            else tr("Tes fiches t'aideront à t'en souvenir dans quelques jours.")
        )
        column.addWidget(text_label(note, theme.slate_600, 13))
        for idea in failed:
            column.addWidget(_to_learn(idea))
        column.addSpacing(4)
        column.addWidget(
            panel_button(tr("Voir la suite de mon plan"), actions.on_plan, primary=True)
        )
        column.addWidget(outline_button(tr("Encore des questions"), actions.on_again))


def _correction(question: QuizQuestion, chosen: Choice) -> QWidget:
    """Pourquoi c'est juste, ou ce que l'élève a confondu."""
    theme = theme_manager.current
    card, inside = tinted_card(theme.teal_tint_active if chosen.is_right else theme.amber_surface)
    title, color = (
        (tr("Bravo, c'est juste"), theme.teal)
        if chosen.is_right
        else (tr("Pas tout à fait"), theme.amber_dark)
    )
    inside.addWidget(text_label(title, color, 13, bold=True))
    for text in filter(None, (chosen.confusion, question.reason)):
        inside.addWidget(text_label(text, theme.slate_900, 13))
    return card


def _to_learn(idea: Idea) -> QWidget:
    theme = theme_manager.current
    card, inside = tinted_card(theme.bg_card, theme.slate_200)
    inside.addWidget(text_label(idea.title, theme.slate_900, 14, bold=True))
    inside.addWidget(text_label(idea.text, theme.slate_700, 13))
    return card
