"""Entraînement par questions : questions progressives ou oral blanc, par écrit."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from modules.tutor.lesson import PracticeStep
from modules.tutor.parts import WritingBox, reading_label, text_label, tinted_card
from modules.tutor.teacher import PRACTICE_QUESTIONS
from shared.i18n.translator import tr
from shared.side_panel.parts import panel_button
from shared.ui_theme.theme import theme_manager

_ANSWER_HEIGHT_PX = 92
_MAX_ANSWER_CHARS = 2000


class PracticeView(QWidget):
    """L'avis sur la dernière réponse, la question suivante et un champ pour répondre."""

    def __init__(
        self,
        step: PracticeStep,
        number: int,
        on_answer: Callable[[str], None],
        on_restart: Callable[[], None],
    ) -> None:
        """Construit la vue.

        Args:
            step: Avis et question suivante, vide quand l'entraînement est fini.
            number: Rang de la question, à partir de 1.
            on_answer: Reçoit la réponse de l'élève.
            on_restart: Recommence une série de questions.
        """
        super().__init__()
        self._on_answer = on_answer
        theme = theme_manager.current
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(14)
        column.setAlignment(Qt.AlignmentFlag.AlignTop)
        if step.feedback:
            tint = theme.teal_tint_active if step.is_right else theme.amber_surface
            feedback, inside = tinted_card(tint)
            inside.addWidget(text_label(step.feedback, theme.slate_900, 13))
            column.addWidget(feedback)
        if not step.question:
            column.addWidget(panel_button(tr("Recommencer"), on_restart, primary=True))
            return
        label = tr("Question {number} sur {total}").format(number=number, total=PRACTICE_QUESTIONS)
        column.addWidget(text_label(label, theme.teal, 12, bold=True))
        column.addWidget(reading_label(step.question))
        self._answer = WritingBox(
            tr("Écris ta réponse, puis Entrée"), _ANSWER_HEIGHT_PX, self._send
        )
        column.addWidget(self._answer)
        column.addWidget(panel_button(tr("Répondre"), self._send, primary=True))
        self.setFocusProxy(self._answer)

    def _send(self) -> None:
        text = self._answer.toPlainText().strip()[:_MAX_ANSWER_CHARS]
        if text:
            self._on_answer(text)
