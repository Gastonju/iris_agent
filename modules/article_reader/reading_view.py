"""Contenus du panneau « Aide à la lecture » : attente, accord, message, résultat."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QEnterEvent, QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from modules.article_reader.formula_text import text_with_formulas
from modules.article_reader.groq_reader import Progress
from modules.article_reader.reading import PointKind, Problem, Reading, ReadingPoint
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
    Problem.SCANNED: "Ce PDF contient des images, pas du texte. Iris ne sait pas encore le lire.",
}
_EXCERPT = "Le site ne montre que le début de cet article : la suite n'est pas prise en compte."
# Réessayer donnerait le même résultat.
_FINAL_PROBLEMS = frozenset({Problem.PROTECTED, Problem.SCANNED})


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


class ConsentView(ThemedView):
    """Demande l'accord avant le tout premier envoi à l'IA."""

    def __init__(self, on_accept: Callable[[], None], on_refuse: Callable[[], None]) -> None:
        """Construit la vue.

        Args:
            on_accept: Appelé si l'utilisateur accepte l'envoi.
            on_refuse: Appelé s'il préfère ne pas envoyer.
        """
        super().__init__()
        self._on_accept = on_accept
        self._on_refuse = on_refuse
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """Explication et deux boutons."""
        theme = theme_manager.current
        title = tr("Envoyer ce texte à l'IA ?")
        column.addWidget(panel_label(title, theme.slate_900, 15, bold=True))
        explanation = tr(
            "Pour t'aider à lire, Iris envoie le texte choisi à Groq, un service d'IA sur "
            "Internet. Rien ne part sans un geste de ta part. Évite les documents "
            "confidentiels."
        )
        column.addWidget(panel_label(explanation, theme.slate_700, 13))
        column.addWidget(panel_button(tr("Oui, envoyer"), self._on_accept, primary=True))
        column.addWidget(panel_button(tr("Non merci"), self._on_refuse, primary=False))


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

    def __init__(self, reading: Reading, *, is_excerpt: bool = False) -> None:
        """Construit la vue à partir d'une lecture terminée.

        Args:
            reading: Ce qu'Iris a retenu.
            is_excerpt: Le site ne montrait que le début de l'article.
        """
        super().__init__()
        self._reading, self._is_excerpt = reading, is_excerpt
        self._opened: int | None = None
        self.rows: list[_PointRow] = []
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """Résultat complet, avec la phrase d'origine déjà ouverte le cas échéant."""
        theme = theme_manager.current
        reading = self._reading
        if not reading.complete:
            column.addWidget(_notice(_stopped_text(reading.last_page), theme))
        elif self._is_excerpt:
            column.addWidget(_notice(tr(_EXCERPT), theme))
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
            origin_view(point.quote, point.page, _POINT_WIDTH_PX)
            if point.quote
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


def origin_view(quote: str, page: int, width_px: int) -> QWidget:
    """Phrase d'origine en italique, avec sa page si elle est connue."""
    where = tr(" (page {page})").format(page=page) if page else ""
    text = f"«{_NBSP}{quote}{_NBSP}»{where}"
    return text_with_formulas(text, theme_manager.current.slate_500, 12, width_px, italic=True)
