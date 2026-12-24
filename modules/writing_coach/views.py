"""Contenus du panneau « Writing Coach » : fautes, versions, pièce jointe, accord pour l'IA."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from modules.writing_coach.ai_review import AiState, AiStatus
from modules.writing_coach.faults import Fault
from modules.writing_coach.severity_look import SEVERITY_NAMES, severity_color
from modules.writing_coach.watcher import ATTACHMENT_KEY, Review
from shared.ask_ai import PROBLEM_MESSAGES
from shared.i18n.translator import tr
from shared.side_panel.parts import panel_button, panel_label
from shared.ui_theme.theme import theme_manager

_SPACING_PX = 10
_CARD_PADDING_PX = 12
_CARD_RADIUS_PX = 10
_FAULT_SPACING_PX = 8
_TAB_HEIGHT_PX = 26
_SURFACE_ALPHA = 0.08
_BORDER_ALPHA = 0.22

_AI_PROGRESS = {
    AiStatus.WAITING: "L'IA cherche d'autres fautes…",
    AiStatus.READY: "Relu aussi par l'IA.",
    AiStatus.FAILED: "L'IA n'a pas pu relire ton texte.",
}


@dataclass(frozen=True)
class ReviewActions:
    """Ce que les boutons du panneau déclenchent."""

    # Remplace ces morceaux dans l'application.
    apply: Callable[[Sequence[Fault]], None]
    copy: Callable[[str], None]
    # Ne signale plus la faute dont la clé est donnée.
    ignore: Callable[[str], None]
    ask_ai: Callable[[], None]
    # Accord (ou refus) pour l'IA.
    allow_ai: Callable[[bool], None]
    # Montre la version reformulée (`True`) ou corrigée.
    show_rewrite: Callable[[bool], None]


class ReviewView(QWidget):
    """Fautes, puis version à appliquer, puis, une seule fois, la question sur l'IA."""

    def __init__(
        self,
        review: Review,
        ai: AiState,
        actions: ReviewActions,
        *,
        shows_rewrite: bool = False,
        apply_failed: bool = False,
    ) -> None:
        """Construit la vue.

        Args:
            review: Relecture à montrer.
            ai: Ce que l'IA a répondu, si elle a été consultée.
            actions: Effet de chaque bouton.
            shows_rewrite: Montre la version reformulée au lieu de la corrigée.
            apply_failed: Le dernier remplacement n'a pas pu aller au bout.
        """
        super().__init__()
        self._review, self._ai, self._actions = review, ai, actions
        layout = _column(self)
        if apply_failed:
            layout.addWidget(_failure_card())
        if review.lacks_attachment:
            layout.addWidget(_attachment_card(actions.ignore))
        layout.addWidget(self._faults_card() if review.faults else self._no_fault_card())
        if review.faults or ai.is_allowed:
            self._add_version(layout, shows_rewrite=ai.is_allowed and shows_rewrite)
        if ai.status is AiStatus.TO_ALLOW:
            layout.addWidget(self._question_card())

    def _faults_card(self) -> QFrame:
        worst = max(fault.severity for fault in self._review.faults)
        color = severity_color(worst, theme_manager.current)
        card, column = _card(color)
        count = len(self._review.faults)
        title = tr("1 faute") if count == 1 else tr("{count} fautes").format(count=count)
        column.addWidget(panel_label(title, color, 13, bold=True))
        for fault in self._review.faults:
            column.addWidget(_FaultRow(fault, self._actions.ignore))
        self._add_ai_progress(column)
        return card

    def _no_fault_card(self) -> QFrame:
        theme = theme_manager.current
        card, column = _card(theme.green)
        text = tr("Aucune faute dans ton texte.")
        column.addWidget(panel_label(text, theme.green_dark, 13, bold=True))
        self._add_ai_progress(column)
        return card

    def _add_ai_progress(self, column: QVBoxLayout) -> None:
        text = _AI_PROGRESS.get(self._ai.status)
        if text is not None:
            column.addWidget(panel_label(tr(text), theme_manager.current.slate_500, 11))

    def _add_version(self, layout: QVBoxLayout, *, shows_rewrite: bool) -> None:
        theme = theme_manager.current
        card, column = _card(None)
        layout.addWidget(card)
        if not self._review.faults:
            shows_rewrite = True
        if self._review.faults and self._ai.is_allowed:
            column.addWidget(_tabs(shows_rewrite, self._actions.show_rewrite))
        else:
            title = tr("Version reformulée") if shows_rewrite else tr("Version proposée")
            column.addWidget(panel_label(title, theme.slate_500, 11, bold=True))
        changes = self._ai.rewrites if shows_rewrite else self._review.faults
        if changes:
            text = self._review.passage_with(changes)
            column.addWidget(panel_label(text, theme.slate_700, 13))
            self._add_apply_and_copy(layout, changes, text)
            return
        status = self._ai.status
        if status is AiStatus.IDLE:
            ask = panel_button(tr("Reformuler avec l'IA"), self._actions.ask_ai, primary=False)
            column.addWidget(ask)
            return
        message = {
            AiStatus.WAITING: "L'IA reformule ton texte…",
            AiStatus.FAILED: PROBLEM_MESSAGES[self._ai.problem],
        }.get(status, "L'IA ne changerait rien à ton texte.")
        column.addWidget(panel_label(tr(message), theme.slate_500, 13))
        if status is AiStatus.FAILED:
            layout.addWidget(panel_button(tr("Réessayer"), self._actions.ask_ai, primary=False))

    def _add_apply_and_copy(self, layout: QVBoxLayout, changes: Sequence[Fault], text: str) -> None:
        def apply() -> None:
            # Un double clic ne doit pas lancer deux remplacements.
            apply_button.setEnabled(False)
            apply_button.setText(tr("Correction en cours…"))
            self._actions.apply(changes)

        def copy() -> None:
            self._actions.copy(text)
            copy_button.setText(tr("Copié"))

        apply_button = panel_button(tr("Appliquer"), apply, primary=True)
        copy_button = panel_button(tr("Copier"), copy, primary=False)
        layout.addWidget(apply_button)
        layout.addWidget(copy_button)

    def _question_card(self) -> QFrame:
        theme = theme_manager.current
        card, column = _card(None)
        title = tr("Aller plus loin avec l'IA ?")
        column.addWidget(panel_label(title, theme.slate_900, 13, bold=True))
        explanation = tr(
            "Iris peut chercher les fautes plus difficiles et reformuler ton texte. Pour ça, "
            "chaque fois que tu cliques sur la pastille, le texte que tu écris est envoyé à Groq, "
            "un service d'IA sur Internet. Évite les textes confidentiels. Tu peux changer d'avis "
            "dans les réglages de Writing Coach."
        )
        column.addWidget(panel_label(explanation, theme.slate_600, 12))
        for text, allowed in (("Oui, utiliser l'IA", True), ("Non merci", False)):
            answer = partial(self._actions.allow_ai, allowed)
            column.addWidget(panel_button(tr(text), answer, primary=False))
        return card


class AppliedView(QWidget):
    """Texte remplacé : la bonne nouvelle, et la pièce jointe s'il en manque une."""

    def __init__(self, ignore: Callable[[str], None], *, lacks_attachment: bool) -> None:
        """Construit la vue.

        Args:
            ignore: Ne signale plus la faute dont la clé est donnée.
            lacks_attachment: Une pièce jointe annoncée est toujours absente.
        """
        super().__init__()
        layout = _column(self)
        theme = theme_manager.current
        card, column = _card(theme.green)
        text = tr("Texte remplacé dans ton brouillon.")
        column.addWidget(panel_label(text, theme.green_dark, 13, bold=True))
        layout.addWidget(card)
        if lacks_attachment:
            layout.addWidget(_attachment_card(ignore))


class _FaultRow(QWidget):
    """La gravité, « envoi → envoie », la règle, et de quoi ne plus voir cette faute."""

    def __init__(self, fault: Fault, on_ignore: Callable[[str], None]) -> None:
        super().__init__()
        theme = theme_manager.current
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_FAULT_SPACING_PX)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        name = tr(SEVERITY_NAMES[fault.severity])
        color = severity_color(fault.severity, theme)
        texts.addWidget(panel_label(name, color, 11, bold=True))
        texts.addWidget(panel_label(f"{fault.wrong} → {fault.fix}", theme.slate_900, 13, bold=True))
        if fault.rule:
            texts.addWidget(panel_label(fault.rule, theme.slate_600, 12))
        layout.addLayout(texts, 1)
        ignore = _ignore_button(partial(on_ignore, fault.key))
        layout.addWidget(ignore, 0, Qt.AlignmentFlag.AlignTop)


def _ignore_button(on_click: Callable[[], None]) -> QPushButton:
    return _flat_button(tr("Ignorer"), theme_manager.current.slate_500, "transparent", on_click)


def _tabs(shows_rewrite: bool, on_choose: Callable[[bool], None]) -> QWidget:
    """« Corrigée » ou « Reformulée »."""
    theme = theme_manager.current
    tabs = QWidget()
    row = QHBoxLayout(tabs)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(4)
    for text, is_rewrite in (("Corrigée", False), ("Reformulée", True)):
        selected = is_rewrite is shows_rewrite
        color, background = (
            (theme.teal, theme.teal_tint_active) if selected else (theme.slate_500, "transparent")
        )
        tab = _flat_button(tr(text), color, background, partial(on_choose, is_rewrite))
        tab.setFixedHeight(_TAB_HEIGHT_PX)
        tab.setCheckable(True)
        tab.setChecked(selected)
        row.addWidget(tab)
    row.addStretch(1)
    return tabs


def _flat_button(
    text: str, color: str, background: str, on_click: Callable[[], None]
) -> QPushButton:
    theme = theme_manager.current
    button = QPushButton(text)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setStyleSheet(
        f"QPushButton {{ color: {color}; background: {background}; border: none;"
        f" border-radius: {_TAB_HEIGHT_PX // 2}px; font-size: 11px; font-weight: 600;"
        f" font-family: {theme.font_family}; padding: 2px 10px; }}"
        f"QPushButton:hover {{ color: {theme.slate_900}; }}"
    )
    button.clicked.connect(lambda: on_click())
    return button


def _attachment_card(on_ignore: Callable[[str], None]) -> QFrame:
    theme = theme_manager.current
    card, column = _card(theme.orange)
    first_line = QHBoxLayout()
    title = panel_label(tr("Pièce jointe absente"), theme.orange, 13, bold=True)
    first_line.addWidget(title, 1)
    first_line.addWidget(_ignore_button(partial(on_ignore, ATTACHMENT_KEY)))
    column.addLayout(first_line)
    text = tr("Ton message l'annonce, mais il n'y en a pas encore.")
    column.addWidget(panel_label(text, theme.slate_600, 12))
    return card


def _failure_card() -> QFrame:
    theme = theme_manager.current
    card, column = _card(theme.amber)
    text = tr(
        "Iris n'a pas pu tout corriger : le texte a changé ou l'application a "
        "refusé. Clique dans ton texte et réessaie, ou utilise « Copier »."
    )
    column.addWidget(panel_label(text, theme.amber_dark, 13, bold=True))
    return card


def _card(tint: str | None) -> tuple[QFrame, QVBoxLayout]:
    """Cadre arrondi, teinté de `tint` ou neutre."""
    theme = theme_manager.current
    background, border = theme.bg_card, theme.border_card
    if tint is not None:
        background, border = _faded(tint, _SURFACE_ALPHA), _faded(tint, _BORDER_ALPHA)
    card = QFrame()
    card.setObjectName("card")
    card.setStyleSheet(
        f"#card {{ background: {background}; border: 1px solid {border};"
        f" border-radius: {_CARD_RADIUS_PX}px; }}"
    )
    column = QVBoxLayout(card)
    column.setContentsMargins(*[_CARD_PADDING_PX] * 4)
    column.setSpacing(_FAULT_SPACING_PX)
    return card, column


def _faded(color: str, alpha: float) -> str:
    base = QColor(color)
    return f"rgba({base.red()}, {base.green()}, {base.blue()}, {alpha})"


def _column(widget: QWidget) -> QVBoxLayout:
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(_SPACING_PX)
    return layout
