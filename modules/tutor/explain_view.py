"""Explications d'Iris : sur les pages étudiées, sur une fiche, ou sur une question de l'élève."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtWidgets import QVBoxLayout, QWidget

from modules.tutor.lesson import Exchange, ExplanationStep
from modules.tutor.parts import WritingBox, outline_button, serif_label, text_label, tinted_card
from shared.i18n.translator import tr
from shared.side_panel.parts import panel_button
from shared.ui_theme.theme import theme_manager

_QUESTION_HEIGHT_PX = 58
_MAX_QUESTION_CHARS = 500


class ExplainView(QWidget):
    """Un champ pour demander, et les explications reçues, la dernière d'abord."""

    def __init__(
        self,
        exchanges: Sequence[Exchange],
        on_ask: Callable[[str], None],
        pages_label: str = "",
        on_pages: Callable[[], None] | None = None,
        *,
        is_numbered: bool = False,
    ) -> None:
        """Construit la vue.

        Args:
            exchanges: Demandes et explications, la plus ancienne d'abord.
            on_ask: Reçoit la question de l'élève.
            pages_label: Bouton qui fait expliquer les pages étudiées, déjà traduit.
            on_pages: Appelé par ce bouton, `None` sans cours.
            is_numbered: Les pages du cours ont un vrai numéro.
        """
        super().__init__()
        self._on_ask = on_ask
        self._is_numbered = is_numbered
        theme = theme_manager.current
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        if not exchanges:
            column.addWidget(serif_label(tr("Qu'est-ce que je t'explique ?"), 20))
        self._question = WritingBox(
            tr("Ce que tu n'as pas compris, puis Entrée"), _QUESTION_HEIGHT_PX, self._send
        )
        column.addWidget(self._question)
        column.addWidget(panel_button(tr("Explique-moi"), self._send, primary=True))
        if on_pages is not None and not exchanges:
            column.addWidget(outline_button(pages_label, on_pages))
        for exchange in reversed(exchanges):
            column.addSpacing(6)
            column.addWidget(text_label(exchange.question, theme.teal, 13, bold=True))
            self._add_explanation(column, exchange)
        self.setFocusProxy(self._question)

    def _add_explanation(self, column: QVBoxLayout, exchange: Exchange) -> None:
        theme = theme_manager.current
        explanation = exchange.explanation
        column.addWidget(serif_label(explanation.summary, 17))
        if not explanation.is_in_course:
            note, inside = tinted_card(theme.amber_surface)
            text = tr(
                "Ton cours n'en parle pas dans les pages que j'ai lues : cette réponse vient de "
                "l'IA, vérifie-la."
            )
            inside.addWidget(text_label(text, theme.slate_900, 12))
            column.addWidget(note)
        for number, step in enumerate(explanation.steps, start=1):
            card, inside = tinted_card(theme.bg_card, theme.slate_200)
            title = f"{number}. {step.title}"
            inside.addWidget(text_label(title, theme.slate_900, 14, bold=True))
            inside.addWidget(text_label(step.text, theme.slate_700, 13))
            in_course = self._in_course(step)
            if in_course:
                inside.addWidget(text_label(in_course, theme.teal, 12))
            column.addWidget(card)
        if explanation.example:
            card, inside = tinted_card(theme.slate_100)
            inside.addWidget(text_label(tr("Par exemple"), theme.teal, 12, bold=True))
            inside.addWidget(text_label(explanation.example, theme.slate_900, 13))
            column.addWidget(card)

    def _in_course(self, step: ExplanationStep) -> str:
        """Comment le cours dit la même chose, et où."""
        if not step.page or not self._is_numbered:
            return step.in_course
        page = tr("page {page}").format(page=step.page)
        if not step.in_course:
            return tr("Dans ton cours, {page}").format(page=page)
        return tr("Dans ton cours, {page} : {text}").format(page=page, text=step.in_course)

    def _send(self) -> None:
        question = self._question.toPlainText().strip()[:_MAX_QUESTION_CHARS]
        if question:
            self._on_ask(question)
