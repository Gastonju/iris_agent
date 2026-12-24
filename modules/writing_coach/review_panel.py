"""Panneau de droite de Writing Coach : choisit quoi montrer pour chaque relecture."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial

from PySide6.QtCore import QObject
from PySide6.QtGui import QGuiApplication

from modules.writing_coach.ai_review import AiState, AiStatus
from modules.writing_coach.faults import Fault
from modules.writing_coach.views import AppliedView, ReviewActions, ReviewView
from modules.writing_coach.watcher import Review
from shared.i18n.translator import translator
from shared.mail_advice import MailAdvice
from shared.screen_area import screen_of
from shared.side_panel.side_panel import SidePanel
from shared.ui_theme.theme import theme_manager

_TITLE = "Writing Coach"
_MAIL_TITLE = "Email Coach"
_LOCAL_FOOTER = "Relu sur ton ordinateur. Rien n'est envoyé sur Internet."
_AI_FOOTER = "Ton texte est envoyé à l'IA pour la relecture."


@dataclass(frozen=True)
class PanelRequests:
    """Ce que le panneau demande au module."""

    # Remplace des morceaux de ce texte dans l'application.
    apply: Callable[[str, Sequence[Fault]], None]
    ignore: Callable[[str], None]
    ask_ai: Callable[[Review], None]


class ReviewPanel(QObject):
    """Garde ce que le panneau montre, pour ne le refaire que s'il change."""

    def __init__(self, requests: PanelRequests) -> None:
        """Construit le panneau, masqué.

        Args:
            requests: Ce que les boutons demandent au module.
        """
        super().__init__()
        self._requests = requests
        self.window = SidePanel(_TITLE)
        self._review: Review | None = None
        self._ai = AiState(AiStatus.REFUSED)
        self._shows_rewrite = False
        self._apply_failed = False
        self._just_applied = False
        self._ai_was_asked = False
        # Couleurs et textes sont fixés à la construction : un changement oblige à tout refaire.
        theme_manager.theme_changed.connect(self._rebuild)
        translator.language_changed.connect(self._rebuild)

    def is_showing_review(self) -> bool:
        """Le panneau est ouvert sur une relecture, pas sur « Texte corrigé »."""
        return self.window.isVisible() and not self._just_applied

    def open(self, review: Review, ai: AiState) -> None:
        """Ouvre le panneau sur une relecture."""
        self._apply_failed = self._just_applied = self._shows_rewrite = False
        self._ai_was_asked = False
        self._fill(review, ai)
        self.window.open_on(screen_of(review.area))

    def update_review(self, review: Review, ai: AiState) -> None:
        """Suit le texte pendant que le panneau est ouvert."""
        if not self.window.isVisible():
            return
        # La relecture qui suit une correction réussie la confirme : le message reste.
        if self._just_applied and not review.faults:
            mail = self._review.mail if self._review is not None else None
            is_same = mail == review.mail and ai.status is self._ai.status
            self._review, self._ai = review, ai
            if not is_same:
                self._rebuild()
            return
        if self._just_applied or not _same_content(self._review, review) or ai != self._ai:
            self._just_applied = False
            self._fill(review, ai)

    def show_applied(self, done: bool) -> None:
        """Annonce que le remplacement est fait, ou n'a pas pu aller au bout."""
        self._apply_failed, self._just_applied = not done, done
        if done and self._ai.is_allowed:
            # Ce qu'elle a dit concernait le texte d'avant.
            self._ai = AiState(AiStatus.IDLE)
        self._rebuild()

    def close(self) -> None:
        """Ferme le panneau."""
        self.window.dismiss()

    def _rebuild(self) -> None:
        if self._just_applied:
            mail = self._review.mail if self._review is not None else MailAdvice()
            self._update_footer()
            self.window.set_content(AppliedView(self._requests.ignore, mail, self._ai))
        elif self._review is not None:
            self._fill(self._review, self._ai)

    def _fill(self, review: Review, ai: AiState) -> None:
        self._review, self._ai = review, ai
        self._update_footer()
        has_mail_advice = review.familiar_words or review.mail.has_attachment is not None
        self.window.set_title(_MAIL_TITLE if has_mail_advice else _TITLE)
        actions = ReviewActions(
            apply=partial(self._on_apply, review),
            copy=_copy,
            ignore=self._requests.ignore,
            ask_ai=partial(self._requests.ask_ai, review),
            show_rewrite=self._on_show_rewrite,
        )
        self.window.set_content(
            ReviewView(
                review,
                ai,
                actions,
                shows_rewrite=self._shows_rewrite,
                apply_failed=self._apply_failed,
            )
        )

    def _update_footer(self) -> None:
        """Dit que le texte est parti, même si la version affichée depuis n'a pas été envoyée."""
        if self._ai.status in (AiStatus.WAITING, AiStatus.READY, AiStatus.FAILED):
            self._ai_was_asked = True
        self.window.set_footer(_AI_FOOTER if self._ai_was_asked else _LOCAL_FOOTER)

    def _on_apply(self, review: Review, changes: Sequence[Fault]) -> None:
        self._apply_failed = False
        self._requests.apply(review.text, changes)

    def _on_show_rewrite(self, shows_rewrite: bool) -> None:
        self._shows_rewrite = shows_rewrite
        if self._review is None:
            return
        if shows_rewrite and self._ai.status is AiStatus.IDLE:
            self._requests.ask_ai(self._review)
        else:
            self._fill(self._review, self._ai)


def _same_content(first: Review | None, second: Review) -> bool:
    """Seule la position a changé : refaire le panneau le ferait clignoter."""
    return first is not None and _content(first) == _content(second)


def _content(review: Review) -> tuple[object, ...]:
    return review.text, review.faults, review.mail


def _copy(text: str) -> None:
    QGuiApplication.clipboard().setText(text)
