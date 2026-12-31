"""Écran du module Autonomous Actions : demander, confirmer, retrouver ce qui a été fait."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from shared.i18n import tr
from shared.launcher.actions_ask_page import (
    ACTIONS_AI_DESCRIPTION,
    ACTIONS_AI_TITLE,
    AskPage,
    UnsentRequest,
)
from shared.launcher.actions_controls import ActionsControls
from shared.launcher.actions_history_page import HistoryPage
from shared.launcher.actions_settings_page import SettingsPage
from shared.launcher.widgets import (
    build_module_breadcrumb,
    make_icon_badge,
    make_label,
    make_line,
    make_status_pill,
    scroll_area_of,
    style_frame,
    swap_widget,
)
from shared.ui_theme.theme import Theme

__all__ = ["ACTIONS_AI_DESCRIPTION", "ACTIONS_AI_TITLE", "TABS", "ActionsScreen", "UnsentRequest"]

_NAME, _ICON = "Autonomous Actions", "autonomous"
_TAB_GAP_PX = 20
_ASK, _HISTORY, _SETTINGS = "Demander", "Historique", "Réglages"
# Titre de chaque onglet (texte source en français). Le premier s'ouvre d'abord.
TABS = (_ASK, _HISTORY, _SETTINGS)


class ActionsScreen(QWidget):
    """Se met à jour seul : la fenêtre ne le reconstruit pas, pour garder la saisie."""

    def __init__(
        self,
        theme: Theme,
        actions: ActionsControls,
        on_back: Callable[[], None],
        *,
        unsent: UnsentRequest = UnsentRequest(),
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        """Construit l'écran, sur son premier onglet.

        Args:
            theme: Thème actif.
            actions: Le module.
            on_back: Appelé au clic sur « Modules », dans le fil d'Ariane.
            unsent: Demande commencée avant de quitter l'écran.
            now: Moment présent, pour savoir si une date est passée.
        """
        super().__init__()
        self._theme, self._actions, self._now = theme, actions, now
        style_frame(self, "ui-actions-screen", f"background-color: {theme.bg_app};")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(32, 20, 32, 32)
        self._layout.setSpacing(10)
        self._layout.addWidget(build_module_breadcrumb(theme, _NAME, on_back))
        self._status = actions.status
        self._header = self._build_header()
        self._layout.addWidget(self._header)
        self._tabs = {title: _make_tab(theme, tr(title)) for title in TABS}
        self._layout.addWidget(self._build_tabs())
        self._layout.addSpacing(6)
        self._chosen, self._unsent = "", unsent
        self._page = QWidget()
        self._layout.addWidget(self._page)
        self._layout.addStretch(1)
        self._open(_ASK)
        actions.changed.connect(self._show_status)

    @property
    def unsent(self) -> UnsentRequest:
        """Demande commencée et pas encore envoyée."""
        return self._page.unsent if isinstance(self._page, AskPage) else self._unsent

    def _open(self, chosen: str) -> None:
        """Montre un onglet. Celui d'avant est détruit, mais la demande commencée est gardée."""
        for title, tab in self._tabs.items():
            tab.setChecked(title == chosen)
        if chosen == self._chosen:
            return
        self._chosen = chosen
        self._unsent = self.unsent
        self._page = swap_widget(self._layout, self._page, self._build_page(chosen))
        if (area := scroll_area_of(self)) is not None:
            area.verticalScrollBar().setValue(0)

    def _build_page(self, chosen: str) -> QWidget:
        if chosen == _HISTORY:
            return HistoryPage(self._theme, self._actions)
        if chosen == _SETTINGS:
            return SettingsPage(self._theme, self._actions)
        return AskPage(self._theme, self._actions, self._now, self._unsent)

    def _show_status(self) -> None:
        if self._actions.status is not self._status:
            self._status = self._actions.status
            self._header = swap_widget(self._layout, self._header, self._build_header())

    def _build_header(self) -> QWidget:
        """Nom du module, et ce qu'il fait en ce moment."""
        theme, header = self._theme, QWidget()
        row = QHBoxLayout(header)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        badge = make_icon_badge(
            _ICON,
            accent=theme.teal,
            tint=theme.teal_tint_active,
            box_size=34,
            icon_size=18,
        )
        row.addWidget(badge)
        row.addWidget(make_label(_NAME, color=theme.slate_900, size=20, bold=True))
        row.addWidget(make_status_pill(theme, self._status))
        row.addStretch(1)
        return header

    def _build_tabs(self) -> QWidget:
        box = QWidget()
        column = QVBoxLayout(box)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        row = QHBoxLayout()
        row.setSpacing(_TAB_GAP_PX)
        for title, tab in self._tabs.items():
            tab.clicked.connect(lambda _=False, title=title: self._open(title))
            row.addWidget(tab)
        row.addStretch(1)
        column.addLayout(row)
        column.addWidget(make_line(self._theme))
        return box


def _make_tab(theme: Theme, text: str) -> QPushButton:
    """Titre d'onglet, souligné quand sa page est affichée."""
    tab = QPushButton(text)
    tab.setCursor(Qt.CursorShape.PointingHandCursor)
    tab.setCheckable(True)
    look = "border: none; background: transparent; padding: 8px 2px; font-size: 13px;"
    tab.setStyleSheet(
        f"QPushButton {{ {look} font-weight: 600; color: {theme.slate_600};"
        " border-bottom: 2px solid transparent; }"
        f"QPushButton:hover {{ color: {theme.teal}; }}"
        f"QPushButton:checked {{ color: {theme.teal}; border-bottom: 2px solid {theme.teal}; }}"
    )
    return tab
