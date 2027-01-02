"""Contenus du panneau « Aide à la lecture » : attente, message, résultat."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QEnterEvent, QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from modules.article_reader.formula_text import text_with_formulas
from modules.article_reader.groq_reader import Progress
from modules.article_reader.reading import Answer, PointKind, Problem, Reading, ReadingPoint
from shared.i18n.translator import tr
from shared.side_panel.parts import panel_button, panel_label
from shared.side_panel.side_panel import CONTENT_WIDTH_PX
from shared.side_panel.themed_view import ThemedView
from shared.ui_theme.theme import Theme, theme_manager

_SPACING_PX = 10
_POINT_SPACING_PX = 2
_BADGE_WIDTH_PX = 44
_POINT_PADDING_PX = 6
_POINT_WIDTH_PX = CONTENT_WIDTH_PX - 2 * _POINT_PADDING_PX - _BADGE_WIDTH_PX - _SPACING_PX
_SKELETON_WIDTHS_PX = (320, 260, 300, 190)
_SKELETON_HEIGHT_PX = 10
# Un guillemet ne passe jamais seul à la ligne.
_NBSP = "\u00a0"

_KIND_LABELS = {
    PointKind.FACT: "Fait",
    PointKind.OPINION: "Avis",
    PointKind.IDEA: "Idée",
    PointKind.WORD: "Mot",
}
_PROBLEM_MESSAGES = {
    Problem.NO_KEY: "Iris n'a pas accès à l'IA : la clé Groq manque ou n'est plus valable.",
    Problem.OFFLINE: "Iris n'arrive pas à joindre l'IA. Vérifie ta connexion.",
    Problem.LIMIT_REACHED: "La limite d'utilisation de l'IA est atteinte. Réessaie plus tard.",
    Problem.FAILED: "L'IA n'a pas donné de réponse utilisable. Réessaie.",
    Problem.UNREADABLE: "Iris n'arrive pas à lire ce document.",
    Problem.PAGE_LEFT: "L'article n'est plus affiché. Reviens sur sa page, puis réessaie.",
    Problem.PROTECTED: "Ce PDF est protégé par un mot de passe. Iris ne peut pas le lire.",
    Problem.NOT_ALLOWED: "Tu as retiré ton accord : Iris n'envoie plus rien à l'IA.",
    Problem.SCANNED: "Ce PDF est fait d'images, et Iris n'arrive pas à y lire de texte.",
    Problem.TOO_LONG: "Ce PDF est trop long à lire. Sélectionne plutôt le passage qui t'intéresse.",
    Problem.NO_READER: "Il manque à Iris la pièce qui lit les PDF. Réinstalle Iris, ou sélectionne "
    "un passage.",
}
_FROM_PAGE_FIGURE = (
    "D'après un schéma de la page {page}. Vérifie-le : Iris peut mal lire un dessin."
)
_FROM_FIGURE = "D'après une image. Vérifie-la : Iris peut mal lire un dessin."
_FIGURES_UNSEEN = "Iris n'a pas pu regarder les schémas : seul le texte est pris en compte."
_SOME_FIGURES_SEEN = (
    "Iris a regardé {seen} des {count} schémas, les plus utiles d'abord. Pour un autre, pose une "
    "question dessus, avec le numéro de sa page dans un PDF."
)
_FIGURES_MISSING = (
    "Ce site ne donne pas ses images à Iris : seul le texte est pris en compte. Pour un schéma, "
    "clique sur la fleur, puis « Expliquer une image »."
)
_UNSORTED = (
    "L'IA n'a plus de demandes pour aujourd'hui : le résultat est donc moins trié. Voici quelques "
    "points pris au fil du texte, et le titre ne parle que du début."
)
_EXCERPT = "Le site ne montre que le début de cet article : la suite n'est pas prise en compte."
# Réessayer donnerait le même résultat.
_FINAL_PROBLEMS = frozenset({Problem.PROTECTED, Problem.SCANNED, Problem.NO_READER})


class WaitingView(ThemedView):
    """« Iris lit… », avec l'avancement pour un long document."""

    def __init__(self) -> None:
        """Construit la vue."""
        super().__init__()
        self._text = tr("Iris lit le passage…")
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """Texte d'attente et lignes grises."""
        theme = theme_manager.current
        self._label = panel_label(self._text, theme.slate_500, 13)
        column.addWidget(self._label)
        for width in _SKELETON_WIDTHS_PX:
            line = QFrame()
            line.setFixedSize(width, _SKELETON_HEIGHT_PX)
            line.setStyleSheet(f"background: {theme.slate_100}; border-radius: 5px;")
            column.addWidget(line)

    def show_text(self, text: str) -> None:
        """Remplace le texte d'attente (texte source en français)."""
        self._set_text(tr(text))

    def show_progress(self, progress: Progress) -> None:
        """Affiche l'étape en cours, ou la pause demandée par l'IA."""
        if progress.wait_s:
            text = tr("L'IA demande une pause de {seconds} s…").format(seconds=progress.wait_s)
        elif progress.steps == 1:
            text = tr("Iris lit le passage…")
        elif progress.step == progress.steps:
            text = tr("Iris choisit l'essentiel…")
        else:
            text = tr("Iris lit la partie {step} sur {steps}…").format(
                step=progress.step, steps=progress.steps - 1
            )
        self._set_text(text)

    def _set_text(self, text: str) -> None:
        self._text = text
        self._label.setText(text)


class MessageView(ThemedView):
    """Explique pourquoi Iris n'a pas pu lire, et propose de réessayer si c'est utile."""

    def __init__(self, problem: Problem, on_retry: Callable[[], None]) -> None:
        """Construit la vue.

        Args:
            problem: Raison de l'échec.
            on_retry: Relance la même demande.
        """
        super().__init__()
        self._problem = problem
        self._on_retry = on_retry
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """Message et, si c'est utile, bouton pour réessayer."""
        message = _PROBLEM_MESSAGES.get(self._problem, _PROBLEM_MESSAGES[Problem.FAILED])
        column.addWidget(panel_label(tr(message), theme_manager.current.slate_700, 13))
        if self._problem not in _FINAL_PROBLEMS:
            column.addWidget(panel_button(tr("Réessayer"), self._on_retry, primary=False))


class ReadingView(ThemedView):
    """Idée principale, puis un point par ligne. Un clic montre la phrase d'origine."""

    resized = Signal()

    def __init__(self, reading: Reading) -> None:
        """Construit la vue à partir d'une lecture terminée.

        Args:
            reading: Ce qu'Iris a retenu.
        """
        super().__init__()
        self._reading = reading
        self._opened: int | None = None
        self.rows: list[_PointRow] = []
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """Résultat complet, avec la phrase d'origine déjà ouverte le cas échéant."""
        theme = theme_manager.current
        reading = self._reading
        if not reading.complete:
            column.addWidget(_notice(_stopped_text(reading.last_page), theme))
        elif reading.is_excerpt:
            column.addWidget(_notice(tr(_EXCERPT), theme))
        if not reading.is_sorted:
            column.addWidget(_notice(tr(_UNSORTED), theme))
        if reading.headline:
            column.addWidget(
                text_with_formulas(
                    reading.headline, theme.slate_900, 15, CONTENT_WIDTH_PX, bold=True
                )
            )
        self.rows = [_PointRow(point) for point in reading.points]
        points = QVBoxLayout()
        points.setSpacing(_POINT_SPACING_PX)
        for index, row in enumerate(self.rows):
            if index == self._opened:
                row.toggle()
            row.toggled.connect(partial(self._on_toggled, index))
            points.addWidget(row)
        column.addLayout(points)
        if reading.points:
            hint = tr("Clique sur un point pour voir la phrase d'origine.")
            column.addWidget(panel_label(hint, theme.slate_500, 11))
        if reading.figures_missing:
            column.addWidget(panel_label(tr(_FIGURES_MISSING), theme.slate_500, 11))
        elif reading.figures_seen < reading.figures:
            text = tr(_SOME_FIGURES_SEEN if reading.figures_seen else _FIGURES_UNSEEN)
            text = text.format(seen=reading.figures_seen, count=reading.figures)
            column.addWidget(panel_label(text, theme.slate_500, 11))

    def _on_toggled(self, index: int) -> None:
        self._opened = None if self.rows[index].quote.isHidden() else index
        for other, row in enumerate(self.rows):
            if other != index:
                row.collapse()
        self.resized.emit()


class _PointRow(QFrame):
    """Un point : étiquette, texte et, une fois cliqué, la phrase d'origine."""

    toggled = Signal()

    def __init__(self, point: ReadingPoint) -> None:
        super().__init__()
        theme = theme_manager.current
        self._background = (
            theme.amber_surface if point.kind is PointKind.OPINION else theme.teal_surface
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*[_POINT_PADDING_PX] * 4)
        layout.setSpacing(_SPACING_PX)
        layout.addWidget(_badge(point.kind, theme), 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(5)
        texts.addWidget(text_with_formulas(point.text, theme.slate_700, 13, _POINT_WIDTH_PX))
        self.quote = (
            origin_view(point, _POINT_WIDTH_PX)
            if point.quote or point.from_figure
            else _missing_label()
        )
        self.quote.setVisible(False)
        texts.addWidget(self.quote)
        layout.addLayout(texts, 1)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._paint(highlighted=False)

    def toggle(self) -> None:
        """Montre ou cache la phrase d'origine, ou dit qu'elle n'a pas été retrouvée."""
        self.quote.setVisible(self.quote.isHidden())
        self._paint(highlighted=not self.quote.isHidden())
        self.toggled.emit()

    def collapse(self) -> None:
        """Cache la phrase d'origine."""
        self.quote.setVisible(False)
        self._paint(highlighted=False)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Un clic gauche n'importe où sur la ligne bascule la phrase d'origine."""
        if event.button() is Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.toggle()

    def enterEvent(self, event: QEnterEvent) -> None:
        """Surligne la ligne au survol : elle est cliquable."""
        del event
        self._paint(highlighted=True)

    def leaveEvent(self, event: QEvent) -> None:
        """Rétablit le fond, sauf si la phrase d'origine est affichée."""
        del event
        self._paint(highlighted=not self.quote.isHidden())

    def _paint(self, *, highlighted: bool) -> None:
        color = self._background if highlighted else "transparent"
        self.setStyleSheet(f"_PointRow {{ background: {color}; border-radius: 8px; }}")


def _stopped_text(last_page: int) -> str:
    if not last_page:
        return tr("Lecture arrêtée avant la fin : la suite n'est pas prise en compte.")
    text = tr("Lecture arrêtée à la page {page} : la suite n'est pas prise en compte.")
    return text.format(page=last_page)


def _notice(text: str, theme: Theme) -> QLabel:
    notice = panel_label(text, theme.amber_dark, 12)
    notice.setStyleSheet(
        f"{notice.styleSheet()} background: {theme.amber_surface};"
        " border-radius: 8px; padding: 8px;"
    )
    return notice


def _badge(kind: PointKind, theme: Theme) -> QLabel:
    color, background = {
        PointKind.OPINION: (theme.amber_dark, theme.amber_badge_bg),
        PointKind.WORD: (theme.slate_600, theme.slate_100),
    }.get(kind, (theme.teal, theme.teal_tint_active))
    badge = QLabel(tr(_KIND_LABELS[kind]))
    badge.setFixedWidth(_BADGE_WIDTH_PX)
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    badge.setStyleSheet(
        f"color: {color}; background: {background}; font-family: {theme.font_family};"
        " font-size: 11px; font-weight: 700; border-radius: 9px; padding: 2px 0;"
    )
    return badge


def _missing_label() -> QLabel:
    text = tr("Iris n'a pas retrouvé la phrase exacte. Vérifie ce point dans le document.")
    return panel_label(text, theme_manager.current.amber_dark, 12)


def origin_view(found: ReadingPoint | Answer, width_px: int) -> QWidget:
    """Phrase d'origine en italique, ou le schéma d'où vient un point, avec sa page connue."""
    page = found.page
    if found.from_figure:
        text = tr(_FROM_PAGE_FIGURE if page else _FROM_FIGURE).format(page=page)
        return panel_label(text, theme_manager.current.slate_500, 12)
    where = tr(" (page {page})").format(page=page) if page else ""
    text = f"«{_NBSP}{found.quote}{_NBSP}»{where}"
    return text_with_formulas(text, theme_manager.current.slate_500, 12, width_px, italic=True)
