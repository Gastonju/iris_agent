"""Podcast du cours : la liste des épisodes, puis un épisode qui se lit pendant qu'on l'écoute."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt, QTimer
from PySide6.QtGui import QHideEvent
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from modules.tutor.flash_card import CARD_WIDTH_PX
from modules.tutor.parts import (
    PAGE_WIDTH_PX,
    SCROLLBAR_WIDTH_PX,
    choice_button,
    in_the_middle,
    reading_page,
    scroll_to,
    serif_label,
    tinted_card,
)
from modules.tutor.podcast import Episode, Reply
from shared.i18n.translator import tr
from shared.side_panel.parts import link_button, outline_button, panel_button, text_label
from shared.ui_theme.theme import theme_manager
from shared.voice.audio_bar import AudioBar
from shared.voice.listening import Listening
from shared.voice.voice import save_sound

_SAVE_WIDTH_PX = 170
_END_WIDTH_PX = 280
_REPLY_PADDING_PX = (14, 10, 14, 10)
_REPLY_RADIUS_PX = 14
# Celle qui explique, et celle qui apprend.
_SPEAKERS = ("Iris", "Léa")
_NOT_IN_A_FILE_NAME = re.compile(r'[\\/:*?"<>|]+')


class EpisodesView(QWidget):
    """Les épisodes d'un cours. Rien n'est demandé à l'IA avant que l'élève en choisisse un."""

    def __init__(
        self, titles: Sequence[str], on_choose: Callable[[int], None], *, can_speak: bool
    ) -> None:
        """Construit la liste.

        Args:
            titles: Titres des épisodes, dans l'ordre du cours.
            on_choose: Reçoit le rang de l'épisode choisi.
            can_speak: Les voix sont sur cet ordinateur.
        """
        super().__init__()
        theme = theme_manager.current
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        column.addWidget(serif_label(tr("Écoute ton cours"), 20))
        if not can_speak:
            card, inside = tinted_card(theme.amber_surface)
            text = tr("Les voix du podcast ne sont pas installées sur cet ordinateur.")
            inside.addWidget(text_label(text, theme.slate_900, 13))
            column.addWidget(card)
            return
        text = tr(
            "Iris et Léa discutent d'un thème avec des exemples de tous les jours, puis te posent "
            "quelques questions. Environ cinq minutes par épisode."
        )
        column.addWidget(text_label(text, theme.slate_600, 13))
        for rank, title in enumerate(titles):
            name = f"{rank + 1}. {title}"
            column.addWidget(choice_button(name, partial(on_choose, rank), CARD_WIDTH_PX))


@dataclass(frozen=True)
class EpisodeActions:
    """Ce que l'élève peut faire d'un épisode."""

    on_back: Callable[[], None]
    on_quiz: Callable[[], None]
    # `None` après le dernier.
    on_next: Callable[[], None] | None


class EpisodeView(QWidget):
    """La barre d'écoute reste en haut, et le texte suit la voix."""

    def __init__(
        self, title: str, episode: Episode, listening: Listening, actions: EpisodeActions
    ) -> None:
        """Construit l'épisode, en pause.

        Args:
            title: Titre de l'épisode.
            episode: Ce qui s'y dit.
            listening: Son écoute, qui appartient à la fenêtre.
            actions: Ce que l'élève peut en faire.
        """
        super().__init__()
        self._title, self._episode, self._listening = title, episode, listening
        self._cards = [_ReplyCard(reply) for reply in episode.replies]
        # Rang de chaque réponse encore cachée, et le bouton qui la montre.
        self._hidden: dict[int, QPushButton] = {}
        self._current: int | None = None
        self._save_button = outline_button("", self._save)
        self._save_button.setFixedWidth(_SAVE_WIDTH_PX)
        theme = theme_manager.current
        self._save_button.setStyleSheet(
            f"{self._save_button.styleSheet()}"
            f"QPushButton:disabled {{ color: {theme.slate_500}; background: transparent; }}"
        )
        self._notice = text_label("", theme.slate_600, 12)
        self._notice.hide()
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(12)
        head = in_the_middle(self._head(actions))
        # À l'aplomb du texte, que sa barre de défilement décale.
        head.addSpacing(SCROLLBAR_WIDTH_PX)
        whole.addLayout(head)
        whole.addWidget(reading_page(self._page(actions)), 1)
        listening.changed.connect(self._refresh)
        self._refresh()

    def hideEvent(self, event: QHideEvent) -> None:
        """Se tait quand l'élève part ailleurs, mais pas quand il réduit la fenêtre."""
        super().hideEvent(event)
        if not event.spontaneous():
            self._listening.pause()

    def _head(self, actions: EpisodeActions) -> QWidget:
        head = QWidget()
        head.setFixedWidth(PAGE_WIDTH_PX)
        column = QVBoxLayout(head)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        back = link_button(f"‹  {tr('Tous les épisodes')}", actions.on_back)
        column.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
        column.addWidget(serif_label(self._title, 22))
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(AudioBar(self._listening), 1)
        row.addWidget(self._save_button)
        column.addLayout(row)
        column.addWidget(self._notice)
        return head

    def _page(self, actions: EpisodeActions) -> QWidget:
        theme = theme_manager.current
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        first_asked = len(self._episode.talk)
        for card in self._cards[:first_asked]:
            column.addWidget(card)
        if self._episode.recall:
            column.addSpacing(10)
            column.addWidget(serif_label(tr("À toi"), 18, bold=True))
            text = tr("Réponds dans ta tête : la réponse vient après un silence.")
            column.addWidget(text_label(text, theme.slate_600, 13))
        for rank in range(first_asked, len(self._cards)):
            card = self._cards[rank]
            if not self._episode.replies[rank].is_question:
                show = link_button(tr("Voir la réponse"), partial(self._reveal, rank))
                column.addWidget(show, 0, Qt.AlignmentFlag.AlignLeft)
                self._hidden[rank] = show
                card.hide()
            column.addWidget(card)
        column.addSpacing(8)
        quiz = panel_button(tr("Teste-moi sur ce thème"), actions.on_quiz, primary=True)
        buttons = [quiz]
        if actions.on_next is not None:
            buttons.append(outline_button(tr("Épisode suivant"), actions.on_next))
        for button in buttons:
            button.setFixedWidth(_END_WIDTH_PX)
            column.addWidget(button, 0, Qt.AlignmentFlag.AlignHCenter)
        return page

    def _refresh(self) -> None:
        """Appelé vingt fois par seconde pendant l'écoute : ne refait que ce qui change."""
        is_complete = self._listening.is_complete
        percent = int(self._listening.ready_share * 100)
        self._save_button.setEnabled(is_complete)
        self._save_button.setText(
            tr("Enregistrer")
            if is_complete
            else tr("Voix prêtes à {percent} %").format(percent=percent)
        )
        current = self._listening.current
        if current == self._current:
            return
        if self._current is not None:
            self._cards[self._current].show_heard(False)
        self._current = current
        if current is None:
            return
        for rank in [rank for rank in self._hidden if rank <= current]:
            self._reveal(rank)
        card = self._cards[current]
        card.show_heard(True)
        # Une fois tout placé : la réponse vient peut-être d'apparaître.
        QTimer.singleShot(0, self, lambda: scroll_to(card))

    def _reveal(self, rank: int) -> None:
        self._hidden.pop(rank).hide()
        self._cards[rank].show()

    def _save(self) -> None:
        """Écrit l'épisode là où l'élève le demande, pour l'écouter ailleurs."""
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MusicLocation)
        proposed = Path(folder) / file_name(self._title)
        name, _filter = QFileDialog.getSaveFileName(
            self.window(), tr("Enregistrer l'épisode"), str(proposed), "WAV (*.wav)"
        )
        if not name:
            return
        try:
            save_sound(Path(name), self._listening.sound)
        except OSError:
            message = tr("Impossible d'enregistrer ici. Choisis un autre dossier.")
        else:
            message = tr("Épisode enregistré. Copie ce fichier sur ton téléphone pour l'emporter.")
        self._notice.setText(message)
        self._notice.show()


def file_name(title: str) -> str:
    """Nom proposé pour le fichier d'un épisode, sans les signes que Windows refuse."""
    return f"{_NOT_IN_A_FILE_NAME.sub('-', title).strip(' -')}.wav"


class _ReplyCard(QFrame):
    """Une réplique, mise en avant pendant qu'on l'entend."""

    def __init__(self, reply: Reply) -> None:
        super().__init__()
        self.setObjectName("tutorReply")
        theme = theme_manager.current
        self._background = theme.slate_100 if reply.is_learner else theme.bg_card
        column = QVBoxLayout(self)
        column.setContentsMargins(*_REPLY_PADDING_PX)
        column.setSpacing(2)
        color = theme.slate_500 if reply.is_learner else theme.teal
        column.addWidget(text_label(_SPEAKERS[reply.is_learner], color, 12, bold=True))
        column.addWidget(text_label(reply.text, theme.slate_900, 14))
        self.show_heard(False)

    def show_heard(self, is_heard: bool) -> None:
        """Entoure la réplique, ou la rend comme les autres."""
        theme = theme_manager.current
        background = theme.teal_surface if is_heard else self._background
        border = theme.teal if is_heard else theme.slate_200
        self.setStyleSheet(
            f"#tutorReply {{ background: {background}; border: 1px solid {border};"
            f" border-radius: {_REPLY_RADIUS_PX}px; }}"
        )
