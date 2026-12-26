"""Un thème expliqué du début à la fin : chaque idée, pourquoi elle est vraie, puis l'apprendre."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from modules.tutor.idea_view import add_idea
from modules.tutor.lesson import Lesson
from modules.tutor.outline import Theme
from modules.tutor.parts import reading_page, serif_label, tinted_card
from shared.i18n.translator import tr
from shared.side_panel.parts import link_button, panel_button, text_label
from shared.ui_theme.theme import theme_manager

_START_WIDTH_PX = 280


class LessonView(QWidget):
    """Se lit de haut en bas, et finit par un quiz."""

    def __init__(
        self,
        theme: Theme,
        lesson: Lesson,
        on_quiz: Callable[[], None],
        on_back: Callable[[], None],
        *,
        is_numbered: bool,
    ) -> None:
        """Construit la leçon.

        Args:
            theme: Thème du plan du cours.
            lesson: Ce que l'IA en explique.
            on_quiz: Interroge l'élève sur ce thème.
            on_back: Revient aux autres thèmes.
            is_numbered: Les pages du cours ont un vrai numéro.
        """
        super().__init__()
        colors = theme_manager.current
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        back = link_button(f"‹  {tr('Tous les thèmes')}", on_back)
        column.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
        column.addWidget(serif_label(theme.title, 24))
        column.addWidget(text_label(lesson.summary, colors.slate_700, 14))
        for idea in theme.ideas:
            card, inside = tinted_card(colors.bg_card, colors.slate_200)
            told = lesson.ideas.get(idea.title)
            add_idea(inside, idea, title_px=17, is_numbered=is_numbered, lesson=told)
            column.addWidget(card)
        if lesson.example:
            card, inside = tinted_card(colors.slate_100)
            inside.addWidget(text_label(tr("Par exemple"), colors.teal, 12, bold=True))
            inside.addWidget(text_label(lesson.example, colors.slate_900, 13))
            column.addWidget(card)
        column.addSpacing(4)
        quiz = panel_button(tr("Teste-moi sur ce thème"), on_quiz, primary=True)
        quiz.setFixedWidth(_START_WIDTH_PX)
        column.addWidget(quiz, 0, Qt.AlignmentFlag.AlignHCenter)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.addWidget(reading_page(page))
