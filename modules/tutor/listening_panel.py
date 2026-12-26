"""Panneau « Notes de cours » : le texte d'une vidéo s'écrit à côté d'elle, pendant qu'elle joue."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QScreen
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

from modules.tutor.course_draft import CourseDraft
from modules.tutor.draft_document_row import clock_label, notes_box, show_notes
from modules.tutor.note_taker import NoteTaker
from shared.i18n.translator import tr
from shared.side_panel.parts import link_button, panel_button, text_label
from shared.side_panel.side_panel import SidePanel, is_panel_open, panel_events
from shared.side_panel.themed_view import ThemedView
from shared.ui_theme.theme import theme_manager

_TITLE = "Notes de cours"
_FOOTER = (
    "Le son n'est pas gardé, seulement le texte. Rien n'est envoyé avant que tu crées ton cours."
)
_TEXT_HEIGHT_PX = 260
_REFRESH_MS = 1000


class ListeningPanel(QObject):
    """Affiché tant qu'Iris écoute : elle n'écoute jamais sans que ça se voie.

    Un autre panneau d'Iris peut prendre sa place. L'écoute continue, et il revient ensuite.
    """

    def __init__(self, draft: CourseDraft, on_finished: Callable[[], None]) -> None:
        """Prépare le panneau, masqué.

        Args:
            draft: Cours en préparation, qui écoute.
            on_finished: Appelé quand l'élève clique sur « Terminer ».
        """
        super().__init__()
        self._draft, self._on_finished = draft, on_finished
        self._view: _ListeningView | None = None
        self._was_dismissed = False
        self.window = SidePanel(_TITLE)
        self.window.set_footer(_FOOTER)
        self.window.closed.connect(self._on_dismissed)
        panel_events.changed.connect(self._settle_soon)
        draft.changed.connect(self._refresh)
        self._timer = QTimer(self)
        self._timer.setInterval(_REFRESH_MS)
        self._timer.timeout.connect(self._refresh)

    def open(self, screen: QScreen) -> None:
        """Montre l'écoute en cours."""
        document = self._draft.listening
        if document is None or document.notes is None:
            return
        self._view = _ListeningView(document.notes, self._finish, self.window.refit)
        self.window.set_content(self._view)
        self.window.open_on(screen)
        self._timer.start()

    def _finish(self) -> None:
        self._draft.stop_listening()
        self._on_finished()

    def _refresh(self) -> None:
        if self._draft.listening is None:
            # Terminée ici, dans la grande fenêtre, ou coupée par une panne de son.
            self._timer.stop()
            self.window.hide()
        elif self._view is not None:
            self._view.refresh()

    def _on_dismissed(self) -> None:
        self._was_dismissed = True
        self._settle_soon()

    def _settle_soon(self) -> None:
        # Au prochain tour de Qt : le panneau qui prend la place n'est pas encore affiché.
        QTimer.singleShot(0, self, self._settle)

    def _settle(self) -> None:
        """Fermé par l'élève : l'écoute s'arrête. Par un autre panneau : il reviendra."""
        was_dismissed, self._was_dismissed = self._was_dismissed, False
        if self._draft.listening is None or is_panel_open():
            return
        if was_dismissed:
            self._draft.stop_listening()
        else:
            self.window.open_on(self.window.screen())


class _ListeningView(ThemedView):
    """Ce qu'Iris entend, le texte, et le bouton pour finir."""

    def __init__(
        self, notes: NoteTaker, on_finish: Callable[[], None], on_resized: Callable[[], None]
    ) -> None:
        super().__init__()
        self._notes, self._on_finish, self._on_resized = notes, on_finish, on_resized
        self._is_text_shown = True
        self.rebuild()

    def build(self, column: QVBoxLayout) -> None:
        """État et minuteur, consigne, texte, boutons."""
        theme = theme_manager.current
        line = QHBoxLayout()
        self._state = text_label("", theme.teal, 14, bold=True)
        line.addWidget(self._state, 1)
        self._clock = text_label("", theme.slate_500, 13)
        line.addWidget(self._clock)
        column.addLayout(line)
        self._advice = text_label("", theme.slate_600, 13)
        column.addWidget(self._advice)
        waiting = tr("Le texte arrive ici, quelques secondes après ce qui est dit.")
        self._text = notes_box(_TEXT_HEIGHT_PX, waiting)
        column.addWidget(self._text)
        self._text.setVisible(self._is_text_shown)
        column.addWidget(panel_button(tr("Terminer"), self._on_finish, primary=True))
        label = tr("Cacher le texte") if self._is_text_shown else tr("Voir le texte")
        column.addWidget(link_button(label, self._toggle_text))
        self.refresh()

    def refresh(self) -> None:
        """Avance le minuteur et le texte."""
        notes = self._notes
        has_begun = notes.heard_s > 0
        is_paused = notes.is_hearing_nothing
        if not has_begun:
            state = tr("Lance ta vidéo")
            advice = tr("Iris entend tout ce que joue ton ordinateur : coupe ta musique.")
        elif is_paused:
            state = tr("En pause")
            advice = tr("Iris reprend dès que ta vidéo reprend.")
        else:
            state = tr("Iris écoute")
            advice = tr("Elle écrit au fur et à mesure. Clique sur « Terminer » à la fin.")
        is_new = self._advice.text() != advice
        self._state.setText(state)
        self._advice.setText(advice)
        self._clock.setText(clock_label(notes.heard_s))
        show_notes(self._text, notes.text)
        if is_new:
            self._on_resized()

    def _toggle_text(self) -> None:
        self._is_text_shown = not self._is_text_shown
        self.rebuild()
        self._on_resized()
