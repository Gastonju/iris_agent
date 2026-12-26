"""Guide d'étude d'un cours : ce qu'il faut savoir faire, ce qu'il faut retenir, puis se tester."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QWidget

from modules.tutor.idea_view import add_idea
from modules.tutor.outline import Idea, Theme
from modules.tutor.parts import reading_page, serif_label, tinted_card
from shared.i18n.translator import tr
from shared.side_panel.parts import link_button, text_label
from shared.ui_theme.theme import theme_manager

_SECTION_GAP_PX = 22


class StudyGuide(QWidget):
    """Le cours à lire d'un trait, puis ses questions, dont la réponse est cachée."""

    def __init__(self, title: str, *, is_numbered: bool) -> None:
        """Construit un guide vide.

        Args:
            title: Titre du cours.
            is_numbered: Les pages du cours ont un vrai numéro.
        """
        super().__init__()
        self._title, self._is_numbered = title, is_numbered
        # Questions dont l'élève a ouvert la réponse : une partie de plus ne les referme pas.
        self._revealed: set[str] = set()
        self._page: QWidget | None = None
        page = QWidget()
        self._holder = QVBoxLayout(page)
        self._holder.setContentsMargins(0, 0, 0, 0)
        self._area = reading_page(page)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.addWidget(self._area)

    def show_themes(self, themes: Sequence[Theme]) -> None:
        """Écrit le guide, sans faire bouger ce que l'élève est en train de lire."""
        position = self._area.verticalScrollBar().value()
        old, self._page = self._page, self._written(themes)
        if old is not None:
            self._holder.removeWidget(old)
            old.hide()
            old.deleteLater()
        self._holder.addWidget(self._page)
        self._page.show()
        self._holder.activate()
        self._area.verticalScrollBar().setValue(position)

    def _written(self, themes: Sequence[Theme]) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        column.addWidget(serif_label(self._title, 24))
        self._add_goals(column, [theme.goal for theme in themes if theme.goal])
        colors = theme_manager.current
        for number, theme in enumerate(themes, start=1):
            column.addSpacing(_SECTION_GAP_PX)
            column.addWidget(serif_label(f"{number}. {theme.title}", 20, bold=True))
            for idea in theme.ideas:
                card, inside = tinted_card(colors.bg_card, colors.slate_200)
                add_idea(inside, idea, title_px=16, is_numbered=self._is_numbered)
                column.addWidget(card)
        self._add_questions(column, themes)
        return page

    def _add_goals(self, column: QVBoxLayout, goals: Sequence[str]) -> None:
        if not goals:
            return
        colors = theme_manager.current
        card, inside = tinted_card(colors.teal_tint_active)
        title = tr("Ce que tu dois savoir faire")
        inside.addWidget(text_label(title, colors.teal, 13, bold=True))
        for goal in goals:
            inside.addWidget(text_label(f"•  {goal}", colors.slate_900, 13))
        column.addWidget(card)

    def _add_questions(self, column: QVBoxLayout, themes: Sequence[Theme]) -> None:
        asked = [
            (theme.title, ideas)
            for theme in themes
            if (ideas := [idea for idea in theme.ideas if idea.question])
        ]
        if not asked:
            return
        colors = theme_manager.current
        column.addSpacing(_SECTION_GAP_PX)
        column.addWidget(serif_label(tr("Teste-toi"), 20, bold=True))
        text = tr("Réponds de tête, puis vérifie.")
        column.addWidget(text_label(text, colors.slate_500, 13))
        for title, ideas in asked:
            column.addSpacing(6)
            column.addWidget(text_label(title, colors.teal, 13, bold=True))
            for idea in ideas:
                column.addWidget(self._question(idea))

    def _question(self, idea: Idea) -> QWidget:
        colors = theme_manager.current
        card, inside = tinted_card(colors.slate_100)
        inside.addWidget(text_label(idea.question, colors.slate_900, 14, bold=True))
        answer = text_label(idea.text, colors.slate_700, 13)
        is_revealed = idea.question in self._revealed

        def on_reveal() -> None:
            self._revealed.add(idea.question)
            answer.show()
            reveal.hide()

        reveal = link_button(tr("Voir la réponse"), on_reveal)
        inside.addWidget(answer)
        inside.addWidget(reveal, 0, Qt.AlignmentFlag.AlignLeft)
        answer.setVisible(is_revealed)
        reveal.setVisible(not is_revealed)
        return card
