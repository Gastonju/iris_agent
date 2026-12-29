"""Zone du micro d'Autonomous Actions : dire sa demande au lieu de l'écrire."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QHideEvent, QIcon
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from shared.i18n import tr
from shared.launcher.actions_controls import VoiceControls, VoiceState
from shared.launcher.actions_fields import breakable, make_plain_button
from shared.launcher.ideas_page import percent
from shared.launcher.widgets import LabeledProgress, make_paragraph, swap_widget
from shared.ui_theme import icons
from shared.ui_theme.theme import Theme

_ICON_PX = 16
# Iris écoute, ou finit d'écrire ce qui a été dit : rien ne bouge entre les deux.
_HEARING = (VoiceState.LISTENING, VoiceState.WRITING)
# Textes sources en français, à traduire avec `tr()`.
VOICE_TEXTS = {
    VoiceState.NOT_INSTALLED: (
        "Pour parler à Iris, il faut télécharger son oreille, qui écrit ce que tu dis : {mb} Mo, "
        "une seule fois. Ta voix reste sur ce PC."
    ),
    VoiceState.LISTENING: "J'écoute…",
    VoiceState.WRITING: "J'écris ce que tu as dit…",
    VoiceState.NO_MICROPHONE: (
        "Aucun micro ne répond. Branche-en un, ou autorise-le dans les réglages de ton PC."
    ),
    VoiceState.FAILED: "Ça n'a pas marché. Réessaie, ou écris ta demande.",
}


class VoiceZone(QWidget):
    """Se redessine seule : ce qu'Iris entend change plusieurs fois par seconde."""

    # Des boutons ont changé : l'ordre de la touche Tab est à refaire.
    rebuilt = Signal()

    def __init__(self, theme: Theme, voice: VoiceControls) -> None:
        """Construit la zone.

        Args:
            theme: Thème actif.
            voice: La demande à la voix.
        """
        super().__init__()
        self._theme, self._voice = theme, voice
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._content = QWidget()
        self._layout.addWidget(self._content)
        self._shown: VoiceState | None = None
        # Un échec pendant le téléchargement se répare en téléchargeant, pas en écoutant.
        self._was_downloading = False
        # Reçoit le clavier quand le bouton choisi s'éteint : la touche Tab repart d'ici.
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._heard: QLabel | None = None
        self._progress: QWidget | None = None
        self._show()
        voice.changed.connect(self._show)

    def hideEvent(self, event: QHideEvent) -> None:
        """Le micro ne reste pas ouvert derrière une page que la personne a quittée."""
        super().hideEvent(event)
        if not event.spontaneous() and self._voice.state is VoiceState.LISTENING:
            self._voice.cancel()

    def _show(self) -> None:
        state = self._voice.state
        if state is not self._shown:
            if state is not VoiceState.FAILED:
                self._was_downloading = state is VoiceState.DOWNLOADING
            self._shown = state
            self._rebuild(state)
        # Le bouton sous la souris reste le même : reconstruit, il perdrait le clic en cours.
        if self._heard is not None:
            self._heard.setText(breakable(self._voice.text))
            self._heard.setVisible(bool(self._voice.text))
        if self._progress is not None:
            self._progress = swap_widget(self._column, self._progress, self._build_progress())

    def _rebuild(self, state: VoiceState) -> None:
        focused = QApplication.focusWidget()
        had_focus = focused is not None and self._content.isAncestorOf(focused)
        content = QWidget()
        self._column = QVBoxLayout(content)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(8)
        self._heard = self._progress = None
        if state in VOICE_TEXTS:
            text = tr(VOICE_TEXTS[state]).format(mb=self._voice.download_mb)
            is_live = state is VoiceState.LISTENING
            color = self._theme.teal if is_live else self._theme.slate_600
            self._column.addWidget(make_paragraph(text, color, size=12, bold=is_live))
        if state in _HEARING:
            self._heard = make_paragraph("", self._theme.slate_900)
            self._column.addWidget(self._heard)
        if state is VoiceState.DOWNLOADING:
            self._progress = self._build_progress()
            self._column.addWidget(self._progress)
        buttons = self._buttons(state)
        if buttons:
            row = QHBoxLayout()
            row.setSpacing(8)
            for button in buttons:
                row.addWidget(button)
            row.addStretch(1)
            self._column.addLayout(row)
        self._content = swap_widget(self._layout, self._content, content)
        if had_focus:
            is_ready = bool(buttons) and buttons[0].isEnabled()
            (buttons[0] if is_ready else self).setFocus()
        self.rebuilt.emit()

    def _build_progress(self) -> QWidget:
        theme, share = self._theme, min(1.0, max(0.0, self._voice.download_share))
        return LabeledProgress(
            tr("Téléchargement de son oreille"),
            percent(share),
            share,
            bar_color=theme.teal,
            label_color=theme.slate_700,
            value_color=theme.slate_600,
            track_color=theme.track_bg,
        )

    def _buttons(self, state: VoiceState) -> list[QPushButton]:
        voice = self._voice
        if state is VoiceState.NOT_INSTALLED:
            return [self._button(tr("Télécharger"), voice.download)]
        if state is VoiceState.DOWNLOADING:
            return [self._button(tr("Annuler"), voice.cancel)]
        if state in (VoiceState.READY, VoiceState.HEARD):
            speak = self._button(tr("Parler"), voice.listen)
            speak.setIcon(self._microphone())
            return [speak]
        if state in _HEARING:
            finish = self._button(tr("Terminer et envoyer"), voice.finish)
            # Éteint, mais à sa place : au bout de 30 secondes, « Annuler » la prendrait, et un clic
            # déjà parti effacerait tout ce qui vient d'être dit.
            finish.setEnabled(state is VoiceState.LISTENING)
            return [finish, self._button(tr("Annuler"), voice.cancel)]
        again = voice.download if self._was_downloading else voice.listen
        return [self._button(tr("Réessayer"), again)]

    def _microphone(self) -> QIcon:
        theme = self._theme
        icon = QIcon(icons.icon_pixmap("microphone", theme.slate_700, _ICON_PX))
        grey = icons.icon_pixmap("microphone", theme.slate_400, _ICON_PX)
        icon.addPixmap(grey, QIcon.Mode.Disabled)
        return icon

    def _button(self, text: str, on_click: Callable[[], None]) -> QPushButton:
        button = make_plain_button(self._theme, text)
        button.clicked.connect(lambda: on_click())
        return button
