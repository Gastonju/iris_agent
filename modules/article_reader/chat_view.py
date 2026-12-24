"""Partie « discussion » du panneau : champ de question, questions et réponses."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from modules.article_reader.formula_text import text_with_formulas
from modules.article_reader.reading import Answer, Problem
from modules.article_reader.reading_view import MessageView, ReadingView, origin_view
from shared.i18n.translator import tr, translator
from shared.side_panel.parts import panel_label
from shared.side_panel.side_panel import CONTENT_WIDTH_PX
from shared.side_panel.themed_view import ThemedView
from shared.ui_theme.theme import theme_manager

_SPACING_PX = 10
_ANSWER_SPACING_PX = 6
_BAR_HEIGHT_PX = 40
_SEND_SIZE_PX = 28
_BUBBLE_INDENT_PX = 40
_MAX_QUESTION_CHARS = 500


class QuestionBar(QFrame):
    """Champ « Pose une question » et son bouton d'envoi. Entrée envoie aussi."""

    submitted = Signal(str)

    def __init__(self) -> None:
        """Construit la barre, vide."""
        super().__init__()
        self.setFixedHeight(_BAR_HEIGHT_PX)
        self.field = QLineEdit()
        self.field.setMaxLength(_MAX_QUESTION_CHARS)
        self.field.returnPressed.connect(self._submit)
        self.send_button = QPushButton("↑")
        self.send_button.setFixedSize(_SEND_SIZE_PX, _SEND_SIZE_PX)
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.send_button.clicked.connect(self._submit)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 6, 0)
        layout.addWidget(self.field, 1)
        layout.addWidget(self.send_button)
        self._apply_appearance()
        # La question en cours d'écriture reste là.
        theme_manager.theme_changed.connect(self._apply_appearance)
        translator.language_changed.connect(self._apply_appearance)

    def set_busy(self, busy: bool) -> None:
        """Bloque l'envoi pendant une réponse. On peut déjà écrire la question suivante."""
        self.send_button.setEnabled(not busy)

    def _submit(self) -> None:
        question = " ".join(self.field.text().split())
        if question and self.send_button.isEnabled():
            self.field.clear()
            self.submitted.emit(question)

    def _apply_appearance(self, _choice: object = None) -> None:
        theme = theme_manager.current
        self.field.setPlaceholderText(tr("Pose une question sur ce texte…"))
        self.send_button.setToolTip(tr("Envoyer"))
        self.setStyleSheet(f"QuestionBar {{ background: {theme.slate_100}; border-radius: 20px; }}")
        self.field.setStyleSheet(
            f"color: {theme.slate_900}; background: transparent; border: none;"
            f" font-family: {theme.font_family}; font-size: 13px;"
        )
        self.send_button.setStyleSheet(
            f"QPushButton {{ color: {theme.bg_card}; background: {theme.teal}; border: none;"
            f" border-radius: {_SEND_SIZE_PX // 2}px; font-size: 15px; font-weight: 700; }}"
            f"QPushButton:disabled {{ background: {theme.slate_300}; }}"
        )


class ExchangeView(ThemedView):
    """Une question et, dessous, l'attente puis la réponse."""

    def __init__(self, question: str) -> None:
        """Construit la vue, en attente de la réponse."""
        super().__init__()
        self._question = question
        self._build_result: Callable[[], QWidget] = _waiting_label
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """La question dans une bulle, à droite, puis ce qu'Iris en dit."""
        theme = theme_manager.current
        bubble = panel_label(self._question, theme.slate_900, 13)
        bubble.setStyleSheet(
            f"{bubble.styleSheet()} background: {theme.teal_tint_active};"
            " border-radius: 12px; padding: 8px 12px;"
        )
        row = QHBoxLayout()
        row.setContentsMargins(_BUBBLE_INDENT_PX, 0, 0, 0)
        row.addWidget(bubble)
        column.addLayout(row)
        column.addWidget(self._build_result())

    def show_waiting(self, pause_s: int = 0) -> None:
        """Montre qu'Iris cherche, ou la pause demandée par l'IA."""
        self._show(partial(_waiting_label, pause_s))

    def show_answer(self, answer: Answer) -> None:
        """Affiche la réponse et d'où elle vient."""
        self._show(partial(_answer_view, answer))

    def show_problem(self, problem: Problem, on_retry: Callable[[], None]) -> None:
        """Explique l'échec et propose de reposer la même question."""
        self._show(partial(MessageView, problem, on_retry))

    def _show(self, build_result: Callable[[], QWidget]) -> None:
        self._build_result = build_result
        self.rebuild()


class ConversationView(QWidget):
    """Le résumé ou l'explication, puis les questions posées dessus."""

    def __init__(self, reading_view: ReadingView) -> None:
        """Construit la vue, sans question.

        Args:
            reading_view: Résultat déjà affiché en premier.
        """
        super().__init__()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(2 * _SPACING_PX)
        self._layout.addWidget(reading_view)

    def add_question(self, question: str) -> ExchangeView:
        """Ajoute une question à la suite et rend sa vue."""
        exchange = ExchangeView(question)
        self._layout.addWidget(exchange)
        exchange.show()
        return exchange


def _waiting_label(pause_s: int = 0) -> QWidget:
    text = tr("Iris réfléchit…")
    if pause_s:
        text = tr("L'IA demande une pause de {seconds} s…").format(seconds=pause_s)
    return panel_label(text, theme_manager.current.slate_500, 13)


def _answer_view(answer: Answer) -> QWidget:
    theme = theme_manager.current
    view = QWidget()
    column = QVBoxLayout(view)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(_ANSWER_SPACING_PX)
    text = text_with_formulas(answer.text, theme.slate_700, 13, CONTENT_WIDTH_PX)
    if isinstance(text, QLabel):
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    column.addWidget(text)
    if answer.quote:
        column.addWidget(origin_view(answer.quote, answer.page, CONTENT_WIDTH_PX))
    elif not answer.in_text:
        notice = tr("Pas trouvé dans le texte : Iris répond avec ses connaissances.")
        column.addWidget(panel_label(notice, theme.amber_dark, 11))
    return view
