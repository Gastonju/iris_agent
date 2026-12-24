"""Révision des fiches d'une matière, une par une."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QVBoxLayout, QWidget

from modules.tutor.flash_card import CARD_WIDTH_PX, FlashCard
from modules.tutor.notebook import Card, Notebook
from modules.tutor.parts import serif_label
from shared.i18n.translator import tr
from shared.side_panel.parts import link_button, outline_button, panel_button, text_label
from shared.ui_theme.theme import theme_manager

# Le temps de lire quand la fiche reviendra, et de voir la barre monter.
_NEXT_CARD_MS = 1800
_BUTTON_WIDTH_PX = 280


@dataclass(frozen=True)
class RevisionActions:
    """Ce que la révision demande à la fenêtre."""

    # Une fiche est notée : les barres ont changé.
    on_graded: Callable[[], None]
    on_explain: Callable[[Card], None]
    on_add_course: Callable[[], None]
    # Prépare la partie suivante du cours. `None` à la fin du cours, ou sans cours.
    on_continue: Callable[[], None] | None = None
    # Bouton qui le demande, déjà traduit.
    next_pages: str = ""


class RevisionView(QWidget):
    """Montre les fiches du jour, puis propose la suite du cours."""

    def __init__(self, notebook: Notebook, subject_id: int, actions: RevisionActions) -> None:
        """Construit la vue sur la première fiche à revoir.

        Args:
            notebook: Carnet de l'élève.
            subject_id: Matière révisée.
            actions: Ce que les boutons demandent à la fenêtre.
        """
        super().__init__()
        self._notebook = notebook
        self._subject_id = subject_id
        self._actions = actions
        self._cards = notebook.due_cards(subject_id)
        self._index = 0
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(16)
        self._column.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        if self._cards:
            self._start()
        else:
            self._show_done()

    def _start(self) -> None:
        self._flash_card = FlashCard()
        self._message = text_label("", theme_manager.current.teal, 13, bold=True)
        self._message.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._message.setFixedWidth(CARD_WIDTH_PX)
        self._explain = link_button(tr("Je n'ai pas compris, explique-moi"), self._ask_explanation)
        self._column.addWidget(self._flash_card)
        self._column.addWidget(self._message)
        self._column.addWidget(self._explain, 0, Qt.AlignmentFlag.AlignHCenter)
        self._show_question()

    def _show_question(self) -> None:
        card = self._cards[self._index]
        label = tr("Question {number} sur {total}").format(
            number=self._index + 1, total=len(self._cards)
        )
        self._message.hide()
        self._explain.hide()
        self._flash_card.show_question(label, card.question, lambda: self._reveal(card))

    def _reveal(self, card: Card) -> None:
        # Seules les pages d'un vrai document portent un numéro.
        course = None if card.course_id is None else self._notebook.course(card.course_id)
        source = ""
        if course is not None and course.course.is_numbered and card.page:
            source = tr("page {page} de ton cours").format(page=card.page)
        self._flash_card.show_answer(card.answer, source, lambda known: self._grade(card, known))
        self._explain.show()

    def _ask_explanation(self) -> None:
        self._actions.on_explain(self._cards[self._index])

    def _grade(self, card: Card, is_known: bool) -> None:
        self._flash_card.lock()
        days = self._notebook.grade(card, is_known=is_known)
        if not is_known:
            message = tr("D'accord. Cette fiche reviendra demain.")
        elif days == 1:
            message = tr("Bien. Cette fiche reviendra demain.")
        else:
            message = tr("Bien. Cette fiche reviendra dans {days} jours.").format(days=days)
        self._message.setText(message)
        self._explain.hide()
        self._message.show()
        self._actions.on_graded()
        self._index += 1
        QTimer.singleShot(_NEXT_CARD_MS, self, self._show_next)

    def _show_next(self) -> None:
        if self._index < len(self._cards):
            self._show_question()
            return
        self._clear()
        self._show_done()

    def _show_done(self) -> None:
        theme = theme_manager.current
        self._column.addSpacing(50)
        has_cards = bool(self._notebook.all_cards(self._subject_id))
        title = tr("Rien à revoir aujourd'hui") if has_cards else tr("Pas encore de fiche")
        text = (
            tr("Tes fiches reviendront au bon moment pour que tu les retiennes.")
            if has_cards
            else tr("Ajoute ton cours, ou demande de l'aide sur une page : tes fiches iront ici.")
        )
        for label in (serif_label(title, 20), text_label(text, theme.slate_500, 13)):
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            label.setFixedWidth(CARD_WIDTH_PX)
            self._column.addWidget(label)
        if self._actions.on_continue is not None:
            onward = panel_button(self._actions.next_pages, self._actions.on_continue, primary=True)
            onward.setFixedWidth(_BUTTON_WIDTH_PX)
            self._column.addWidget(onward, 0, Qt.AlignmentFlag.AlignHCenter)
        add = outline_button(tr("Ajouter un cours"), self._actions.on_add_course)
        add.setFixedWidth(_BUTTON_WIDTH_PX)
        self._column.addWidget(add, 0, Qt.AlignmentFlag.AlignHCenter)
        if has_cards:
            again = link_button(tr("Revoir les fiches quand même"), self._review_all)
            self._column.addWidget(again, 0, Qt.AlignmentFlag.AlignHCenter)

    def _review_all(self) -> None:
        self._cards, self._index = self._notebook.all_cards(self._subject_id), 0
        self._clear()
        self._start()

    def _clear(self) -> None:
        while (item := self._column.takeAt(0)) is not None:
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
