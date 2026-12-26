"""Plan de révision : où en est l'élève, thème par thème, et ce qu'il gagne à faire maintenant."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from modules.tutor.outline import Theme
from modules.tutor.parts import ProgressBar, reading_page, serif_label, tinted_card
from modules.tutor.progress import IdeaState, Step, StepKind, ThemeProgress, next_step
from shared.i18n.translator import tr
from shared.side_panel.parts import outline_button, panel_button, text_label
from shared.ui_theme.theme import theme_manager

_SECTION_GAP_PX = 14
_START_WIDTH_PX = 220
_CHOICE_WIDTH_PX = 112
# Au-delà, la liste des erreurs cache ce qu'il y a à faire.
_MAX_MISTAKES = 3

# Textes sources en français, à traduire avec `tr()` : un seul, puis plusieurs.
_COUNTS = {
    IdeaState.WEAK: ("1 à revoir", "{count} à revoir"),
    IdeaState.NEW: ("1 à découvrir", "{count} à découvrir"),
    IdeaState.LEARNING: ("1 à consolider", "{count} à consolider"),
    IdeaState.KNOWN: ("1 sue par cœur", "{count} sues par cœur"),
}
_CHOICES = (
    (StepKind.LESSON, "Comprendre"),
    (StepKind.PODCAST, "Podcast"),
    (StepKind.QUIZ, "Quiz"),
    (StepKind.REVIEW, "Fiches"),
)


class PlanView(QWidget):
    """La prochaine étape, choisie d'après ses réponses, puis tous les thèmes du cours."""

    def __init__(
        self,
        title: str,
        progress_on: Callable[[Sequence[Theme]], Sequence[ThemeProgress]],
        due_cards: int,
        on_step: Callable[[Step], None],
    ) -> None:
        """Construit un plan vide.

        Args:
            title: Titre du cours.
            progress_on: Donne où en est l'élève sur des thèmes.
            due_cards: Fiches à revoir aujourd'hui.
            on_step: Reçoit ce que l'élève choisit de faire.
        """
        super().__init__()
        self._title, self._progress_on = title, progress_on
        self._due_cards, self._on_step = due_cards, on_step
        self._written: QWidget | None = None
        page = QWidget()
        self._holder = QVBoxLayout(page)
        self._holder.setContentsMargins(0, 0, 0, 0)
        self._area = reading_page(page)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.addWidget(self._area)

    def show_themes(self, themes: Sequence[Theme]) -> None:
        """Écrit le plan, sans faire bouger ce que l'élève est en train de lire."""
        position = self._area.verticalScrollBar().value()
        old, self._written = self._written, self._plan(self._progress_on(themes))
        if old is not None:
            self._holder.removeWidget(old)
            old.hide()
            old.deleteLater()
        self._holder.addWidget(self._written)
        self._written.show()
        self._holder.activate()
        self._area.verticalScrollBar().setValue(position)

    def _plan(self, themes: Sequence[ThemeProgress]) -> QWidget:
        colors = theme_manager.current
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        column.addWidget(serif_label(self._title, 24))
        count = sum(len(theme.ideas) for theme in themes)
        text = tr("{count} idées à savoir").format(count=count) if count > 1 else ""
        column.addWidget(
            text_label("  ·  ".join(filter(None, (text, _counts(themes)))), colors.slate_600, 13)
        )
        column.addSpacing(4)
        column.addWidget(self._next(next_step(themes, self._due_cards)))
        column.addSpacing(_SECTION_GAP_PX)
        column.addWidget(serif_label(tr("Les thèmes de ton cours"), 18, bold=True))
        for number, theme in enumerate(themes, start=1):
            column.addWidget(self._theme(number, theme))
        return page

    def _next(self, step: Step) -> QWidget:
        """Ce qu'il gagne à faire maintenant, et pourquoi."""
        colors = theme_manager.current
        title, reasons = _advice(step, self._due_cards)
        card, inside = tinted_card(colors.teal_surface, colors.teal_surface_border)
        inside.addWidget(text_label(tr("À faire maintenant"), colors.teal, 12, bold=True))
        inside.addWidget(serif_label(title, 18))
        for reason in reasons:
            inside.addWidget(text_label(reason, colors.slate_700, 13))
        inside.addSpacing(6)
        start = panel_button(tr("Commencer"), partial(self._on_step, step), primary=True)
        start.setAccessibleName(title)
        start.setFixedWidth(_START_WIDTH_PX)
        inside.addWidget(start)
        return card

    def _theme(self, number: int, progress: ThemeProgress) -> QWidget:
        colors = theme_manager.current
        title = progress.theme.title
        card, inside = tinted_card(colors.bg_card, colors.slate_200)
        inside.addWidget(serif_label(f"{number}. {title}", 16))
        inside.addWidget(text_label(_counts([progress]), colors.slate_600, 12))
        inside.addWidget(ProgressBar(progress.share))
        weak = progress.titles(IdeaState.WEAK)
        if weak:
            text = tr("À revoir : {ideas}").format(ideas=", ".join(weak))
            inside.addWidget(text_label(text, colors.amber_dark, 12, bold=True))
        inside.addSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(8)
        for kind, label in _CHOICES:
            row.addWidget(self._choice(tr(label), title, Step(kind, progress)))
        row.addStretch(1)
        inside.addLayout(row)
        return card

    def _choice(self, label: str, title: str, step: Step) -> QPushButton:
        button = outline_button(label, partial(self._on_step, step))
        button.setFixedWidth(_CHOICE_WIDTH_PX)
        # Lu à voix haute, « Quiz » ne dirait pas sur quoi.
        button.setAccessibleName(f"{label} : {title}")
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        return button


def _counts(themes: Sequence[ThemeProgress]) -> str:
    """Combien d'idées sont ratées, nouvelles, en cours ou sues. Rien pour celles à zéro."""
    shown = []
    for state, (one, many) in _COUNTS.items():
        count = sum(len(theme.titles(state)) for theme in themes)
        if count:
            shown.append(tr(one) if count == 1 else tr(many).format(count=count))
    return "  ·  ".join(shown)


def _advice(step: Step, due_cards: int) -> tuple[str, Sequence[str]]:
    """Titre de l'étape, et pourquoi elle vient maintenant."""
    if step.kind is StepKind.REVIEW:
        title = tr("Revois tes {count} fiches du jour").format(count=due_cards)
        return (
            title if due_cards > 1 else tr("Revois ta fiche du jour"),
            [tr("Les revoir juste avant de les oublier les fixe pour longtemps.")],
        )
    if step.theme is None:
        text = tr("Tu sais tout ce cours. Explique-le avec tes mots, comme le jour de l'examen.")
        return tr("Passe un oral blanc"), [text]
    theme = step.theme
    if step.kind is StepKind.LESSON:
        title, reasons = tr("Apprends un nouveau thème : {theme}"), [theme.theme.goal]
    elif weak := [one for one in theme.ideas if one.state is IdeaState.WEAK]:
        title = tr("Corrige tes erreurs : {theme}")
        reasons = [
            f"•  {one.idea.title} : {one.mistake}" if one.mistake else f"•  {one.idea.title}"
            for one in weak[:_MAX_MISTAKES]
        ]
    elif theme.titles(IdeaState.NEW):
        title = tr("Continue ce thème : {theme}")
        reasons = [tr("Il te reste des idées à découvrir.")]
    else:
        title = tr("Consolide ce thème : {theme}")
        reasons = [tr("Encore quelques questions, et tu le sauras par cœur.")]
    return title.format(theme=theme.theme.title), [reason for reason in reasons if reason]
