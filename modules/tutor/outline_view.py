"""Ce qui vient de la lecture du cours (plan, carte, guide), et où en est cette lecture."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QMenu, QPushButton, QVBoxLayout, QWidget

from modules.tutor.course_reading import ReadingState
from modules.tutor.mind_map import MindMap
from modules.tutor.outline import Outline
from modules.tutor.parts import ProgressBar, in_the_middle, serif_label
from modules.tutor.plan_view import PlanView
from modules.tutor.study_guide import StudyGuide
from shared.ask_ai import PROBLEM_MESSAGES
from shared.i18n.translator import tr
from shared.side_panel.parts import link_button, panel_button, text_label
from shared.ui_theme.theme import theme_manager

_INVITATION_WIDTH_PX = 440
_BUTTON_WIDTH_PX, _SMALL_BUTTON_WIDTH_PX = 280, 130
_BANNER_BAR_WIDTH_PX = 120
_MARGIN_X_PX = 24

# Textes sources en français, à traduire avec `tr()`.
_INVITATION = (
    "Iris en tire ton plan de révision, une carte mentale, un guide d'étude, des quiz et des "
    "fiches : seulement ce qu'il faut savoir, thème par thème. Le texte est envoyé à l'IA, partie "
    "après partie : compte environ {minutes} min. Tu peux réviser pendant ce temps, ou fermer "
    "cette fenêtre."
)
_READING = (
    "Les premières idées arrivent dans un instant. Encore {minutes} min environ. Tu peux réviser "
    "pendant ce temps, ou fermer cette fenêtre."
)
_NOTHING_FOUND = (
    "Iris a lu ton cours sans y trouver d'idée à apprendre. Essaie avec un cours plus complet."
)


@dataclass(frozen=True)
class OutlineActions:
    """Ce que ces vues demandent à la fenêtre."""

    on_read: Callable[[], None]
    on_stop: Callable[[], None]
    # Reçoit la clé du cours (voir `Course.key`).
    on_choose_course: Callable[[str], None]


class OutlineView(QWidget):
    """Invite à lire le cours, puis se remplit au fil de la lecture."""

    def __init__(
        self,
        content: PlanView | MindMap | StudyGuide,
        actions: OutlineActions,
        titles: Mapping[str, str],
        key: str,
    ) -> None:
        """Construit la vue, vide jusqu'à `refresh`.

        Args:
            content: Plan, carte ou guide à remplir.
            actions: Ce que les boutons demandent à la fenêtre.
            titles: Clé et titre de chaque cours de la matière.
            key: Clé du cours montré.
        """
        super().__init__()
        self._content, self._actions = content, actions
        self._shown: Outline | None = None
        self._status: QWidget | None = None
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(14)
        if len(titles) > 1:
            row = QHBoxLayout()
            row.setContentsMargins(_MARGIN_X_PX, 0, _MARGIN_X_PX, 0)
            row.addWidget(_course_button(titles, key, actions.on_choose_course))
            row.addStretch(1)
            self._column.addLayout(row)
        self._status_row = QVBoxLayout()
        self._status_row.setContentsMargins(_MARGIN_X_PX, 0, _MARGIN_X_PX, 0)
        self._column.addLayout(self._status_row)
        self._column.addWidget(content, 1)

    def refresh(self, outline: Outline, state: ReadingState) -> None:
        """Montre ce qui est lu, sans perdre ce que l'élève a ouvert.

        Args:
            outline: Thèmes et idées trouvés jusqu'ici.
            state: Où en est la lecture.
        """
        if self._status is not None:
            self._status_row.removeWidget(self._status)
            self._status.hide()
            self._status.deleteLater()
            self._status = None
        has_themes = bool(outline.themes)
        if not has_themes:
            self._status = self._invitation(state)
        elif state.is_running or not state.is_complete:
            self._status = self._banner(state)
        if self._status is not None:
            self._status_row.addWidget(self._status)
            self._status.show()
        self._content.setVisible(has_themes)
        if has_themes and outline != self._shown:
            self._shown = outline
            self._content.show_themes(outline.themes)

    def _invitation(self, state: ReadingState) -> QWidget:
        """Avant la première idée : ce que la lecture va donner, et combien de temps elle prend."""
        theme = theme_manager.current
        title, text = "Laisse Iris lire tout ton cours", _INVITATION
        if state.is_running:
            title, text = "Iris lit ton cours…", _READING
        elif state.is_complete:
            title, text = "Rien à retenir dans ce cours", _NOTHING_FOUND
        inside = QWidget()
        inside.setFixedWidth(_INVITATION_WIDTH_PX)
        column = QVBoxLayout(inside)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(14)
        column.addWidget(serif_label(tr(title), 22))
        text = tr(text).format(minutes=state.minutes_left)
        column.addWidget(text_label(text, theme.slate_600, 14))
        if state.is_running:
            column.addWidget(ProgressBar(state.progress))
            stop = link_button(tr("Arrêter"), self._actions.on_stop)
            column.addWidget(stop, 0, Qt.AlignmentFlag.AlignLeft)
        elif not state.is_complete:
            if state.problem is not None:
                message = tr(PROBLEM_MESSAGES[state.problem])
                column.addWidget(text_label(message, theme.amber_dark, 13, bold=True))
            label = tr("Lire mon cours") if state.problem is None else tr("Réessayer")
            button = panel_button(label, self._actions.on_read, primary=True)
            button.setFixedWidth(_BUTTON_WIDTH_PX)
            column.addWidget(button)
        block = QWidget()
        outer = QVBoxLayout(block)
        outer.addStretch(1)
        outer.addLayout(in_the_middle(inside))
        # Un peu au-dessus du milieu.
        outer.addStretch(2)
        return block

    def _banner(self, state: ReadingState) -> QWidget:
        """Au-dessus du contenu, tant que le cours n'est pas lu en entier."""
        theme = theme_manager.current
        text = (
            tr("Iris lit la suite de ton cours : {percent} %")
            if state.is_running
            else tr("Iris a lu {percent} % de ton cours.")
        ).format(percent=round(100 * state.progress))
        color = theme.slate_600
        if state.problem is not None:
            text, color = f"{text} {tr(PROBLEM_MESSAGES[state.problem])}", theme.amber_dark
        banner = QWidget()
        row = QHBoxLayout(banner)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        row.addWidget(text_label(text, color, 13), 1)
        bar = ProgressBar(state.progress)
        bar.setFixedWidth(_BANNER_BAR_WIDTH_PX)
        row.addWidget(bar)
        if state.is_running:
            row.addWidget(link_button(tr("Arrêter"), self._actions.on_stop))
        else:
            onward = panel_button(tr("Lire la suite"), self._actions.on_read, primary=True)
            onward.setFixedWidth(_SMALL_BUTTON_WIDTH_PX)
            row.addWidget(onward)
        return banner


def _course_button(
    titles: Mapping[str, str], shown: str, on_choose: Callable[[str], None]
) -> QPushButton:
    """Titre du cours montré. Un clic donne les autres cours de la matière."""
    theme = theme_manager.current

    def on_click() -> None:
        menu = QMenu(button)
        menu.setStyleSheet(
            f"QMenu {{ background: {theme.bg_card}; color: {theme.slate_900};"
            f" border: 1px solid {theme.slate_200}; padding: 6px; font-size: 13px; }}"
            "QMenu::item { padding: 8px 14px; border-radius: 8px; }"
            f"QMenu::item:selected {{ background: {theme.slate_100}; }}"
        )
        for key, title in titles.items():
            # Pour Qt, « & » souligne la lettre qui suit.
            action = menu.addAction(title.replace("&", "&&"))
            action.triggered.connect(lambda _checked=False, key=key: on_choose(key))
        menu.popup(button.mapToGlobal(button.rect().bottomLeft()))

    title = titles[shown].replace("&", "&&")
    button = link_button(tr("Cours : {title}").format(title=title) + "  ▾", on_click)
    return button
