"""Onglet « Historique » d'Autonomous Actions : ce qui a été fait, et quand."""

from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from shared.action_texts import past_moment_text
from shared.actions import PastAction
from shared.i18n import long_date, tr
from shared.launcher.actions_controls import ActionsControls
from shared.launcher.actions_fields import breakable, make_plain_button
from shared.launcher.confirm_dialog import confirm
from shared.launcher.holdings_form import REFUSED
from shared.launcher.widgets import (
    Card,
    build_message_card,
    fill_card,
    make_line,
    make_paragraph,
    swap_widget,
)
from shared.ui_theme.theme import Theme


class HistoryPage(QWidget):
    """La liste des actions terminées, la plus récente d'abord."""

    def __init__(self, theme: Theme, actions: ActionsControls) -> None:
        """Construit la page.

        Args:
            theme: Thème actif.
            actions: Le module.
        """
        super().__init__()
        self._theme, self._actions = theme, actions
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._refused = make_paragraph(tr(REFUSED), theme.red)
        self._refused.hide()
        self._layout.addWidget(self._refused)
        self._shown = self._state()
        self._list = self._build_list()
        self._layout.addWidget(self._list)
        actions.changed.connect(self._refresh)

    def _refresh(self) -> None:
        if self._state() == self._shown:
            return
        self._shown = self._state()
        self._list = swap_widget(self._layout, self._list, self._build_list())

    def _state(self) -> tuple[tuple[PastAction, ...], bool]:
        return self._actions.history, self._actions.is_memory_broken

    def _build_empty(self, *, is_broken: bool) -> QWidget:
        title = tr("Rien pour l'instant")
        text = tr("Tes réservations, messages, évènements et tâches terminés seront ici.")
        if is_broken:
            title = tr("Ton historique ne s'ouvre pas")
            text = tr(
                "Le coffre à mots de passe de ce PC ne répond pas. L'onglet « Réglages » dit quoi "
                "faire."
            )
        return build_message_card(self._theme, title, text)

    def _build_list(self) -> QWidget:
        theme, (history, is_broken) = self._theme, self._shown
        if not history:
            return self._build_empty(is_broken=is_broken)
        card = Card(bg=theme.bg_card, border=theme.border_card, shadow=False)
        column = fill_card(card, spacing=12)
        head = QHBoxLayout()
        head.addWidget(
            make_paragraph(tr("Ce qui est fait"), theme.slate_900, size=15, bold=True), 1
        )
        clear = make_plain_button(theme, tr("Tout effacer"))
        clear.clicked.connect(self._clear)
        head.addWidget(clear)
        column.addLayout(head)
        for past in history:
            column.addWidget(make_line(theme))
            texts = QVBoxLayout()
            texts.setSpacing(2)
            texts.addWidget(make_paragraph(breakable(past.title), theme.slate_900, bold=True))
            texts.addWidget(make_paragraph(_when(past), theme.slate_600, size=12))
            column.addLayout(texts)
        return card

    def _clear(self) -> None:
        question = tr(
            "Effacer cette liste ? Ton agenda, tes tâches et tes messages ne changent pas."
        )
        if confirm(self, tr("Effacer l'historique"), question, tr("Tout effacer"), is_final=True):
            self._refused.setVisible(not self._actions.clear_history())


def _when(past: PastAction) -> str:
    done = long_date(past.done_at)
    if past.starts is None:
        return tr("Fait le {day}").format(day=done)
    when = past_moment_text(past.starts, is_all_day=past.is_all_day)
    return tr("{when} · fait le {day}").format(when=when, day=done)
