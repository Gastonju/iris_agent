"""Une ligne par document du cours en préparation : son nom, où il en est, et son texte."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QLocale, QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from modules.tutor.course_draft import CourseDraft, DocumentKind, DocumentState, DraftDocument
from modules.tutor.flash_card import CARD_WIDTH_PX
from modules.tutor.parts import ProgressBar, WritingBox, tinted_card
from shared.i18n.translator import tr, translator
from shared.side_panel.parts import link_button, text_label
from shared.ui_theme.icons import icon_pixmap
from shared.ui_theme.theme import theme_manager

_ICON_PX = 18
_REMOVE_PX = 24
_TEXT_HEIGHT_PX = 150
# Ce que l'icône, la croix et les marges laissent au titre.
_TITLE_WIDTH_PX = CARD_WIDTH_PX - 140
_KIND_NAMES = {DocumentKind.PDF: "PDF", DocumentKind.PHOTO: "Photo"}
_ICONS = {
    DocumentKind.PDF: "article",
    DocumentKind.PHOTO: "picture",
    DocumentKind.RECORDING: "play",
    DocumentKind.LISTENING: "play",
}


class DraftDocumentRow(QWidget):
    """Avance sans se reconstruire : le texte ouvert garde sa place."""

    def __init__(self, draft: CourseDraft, document: DraftDocument) -> None:
        """Construit la ligne.

        Args:
            draft: Cours en préparation, d'où retirer le document.
            document: Document à montrer.
        """
        super().__init__()
        self.document = document
        self._draft = draft
        theme = theme_manager.current
        around = QVBoxLayout(self)
        around.setContentsMargins(0, 0, 0, 0)
        card, inside = tinted_card(theme.slate_100)
        around.addWidget(card)
        line = QHBoxLayout()
        line.setSpacing(10)
        icon = QLabel()
        icon.setPixmap(icon_pixmap(_ICONS[document.kind], theme.teal, _ICON_PX))
        line.addWidget(icon)
        line.addWidget(_title_label(document.title), 1)
        if document.kind in _KIND_NAMES:
            name = text_label(tr(_KIND_NAMES[document.kind]), theme.slate_500, 12)
            name.setWordWrap(False)
            line.addWidget(name)
        line.addWidget(_remove_button(document.title, self._remove))
        inside.addLayout(line)
        self._bar = ProgressBar(0)
        inside.addWidget(self._bar)
        self._progress = QWidget()
        below = QHBoxLayout(self._progress)
        below.setContentsMargins(0, 0, 0, 0)
        self._status = text_label("", theme.slate_600, 12)
        below.addWidget(self._status, 1)
        self._finish = link_button(tr("Terminer l'écoute"), draft.stop_listening)
        below.addWidget(self._finish)
        self._show_text = link_button("", self._toggle_text)
        below.addWidget(self._show_text)
        inside.addWidget(self._progress)
        # Rien à attendre d'un PDF ni d'une photo : une seule ligne suffit.
        self._progress.setVisible(document.kind not in _KIND_NAMES)
        self._text = notes_box(_TEXT_HEIGHT_PX)
        self._text.hide()
        inside.addWidget(self._text)
        self.refresh()

    def refresh(self) -> None:
        """Montre où en est le document."""
        document, notes = self.document, self.document.notes
        is_writing = document.state is DocumentState.WRITING
        self._status.setText(document_status(self._draft, document))
        # La durée d'une vidéo écoutée n'est pas connue : une barre mentirait.
        self._bar.setVisible(is_writing and document.kind is DocumentKind.RECORDING)
        self._bar.set_value(notes.share if notes is not None else 0)
        self._finish.setVisible(document is self._draft.listening)
        self._show_text.setVisible(bool(document.text))
        is_open = self._text.isVisibleTo(self)
        self._show_text.setText(tr("Cacher le texte") if is_open else tr("Voir le texte"))
        if is_open:
            show_notes(self._text, document.text)

    def _toggle_text(self) -> None:
        self._text.setVisible(not self._text.isVisibleTo(self))
        self.refresh()

    def _remove(self) -> None:
        self._draft.remove(self.document)


def notes_box(height_px: int, while_empty: str = "") -> WritingBox:
    """Zone où se lit ce qu'Iris a écrit. On peut y copier, pas y écrire.

    Args:
        height_px: Hauteur fixe : un long texte défile.
        while_empty: Ce qui s'affiche avant le premier mot, déjà traduit.
    """
    box = WritingBox(while_empty, height_px)
    box.setReadOnly(True)
    return box


def show_notes(box: WritingBox, text: str) -> None:
    """Met le texte à jour, et suit la fin si l'élève y était déjà."""
    if box.toPlainText() == text:
        return
    bar = box.verticalScrollBar()
    place, was_at_end = bar.value(), bar.value() == bar.maximum()
    box.setPlainText(text)
    bar.setValue(bar.maximum() if was_at_end else place)


def clock_label(seconds: float) -> str:
    """« 4:05 », ou « 1:04:05 » au-delà d'une heure."""
    minutes, rest = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{rest:02}" if hours else f"{minutes}:{rest:02}"


def document_status(draft: CourseDraft, document: DraftDocument) -> str:
    """Où en est l'écriture d'un enregistrement, en une phrase déjà traduite."""
    if document.state is DocumentState.WAITING:
        return tr("Attend son tour") if draft.has_ear else tr("Attend l'oreille d'Iris")
    if document.state is DocumentState.WRITING:
        return _writing_status(draft, document)
    if document.state is DocumentState.FAILED:
        return _failure(document)
    if not document.text:
        return tr("Iris n'a entendu personne parler.")
    words = QLocale(translator.language).toString(len(document.text.split()))
    return tr("Écrit : {count} mots").format(count=words)


def _writing_status(draft: CourseDraft, document: DraftDocument) -> str:
    notes = document.notes
    if notes is None:
        return ""
    if document is draft.listening:
        return tr("Iris écoute · {time}").format(time=clock_label(notes.heard_s))
    if document.kind is DocumentKind.LISTENING:
        return tr("Iris finit d'écrire…")
    remaining_s = notes.remaining_s
    if remaining_s is None:
        return tr("Iris commence à écouter…")
    share = round(100 * notes.share)
    if remaining_s < 60:
        return tr("Iris écrit · {share} % · moins d'une minute").format(share=share)
    minutes = round(remaining_s / 60)
    return tr("Iris écrit · {share} % · encore {minutes} min environ").format(
        share=share, minutes=minutes
    )


def _failure(document: DraftDocument) -> str:
    if document.text:
        return tr("Le son s'est arrêté avant la fin : le début est gardé.")
    if document.kind is DocumentKind.LISTENING:
        return tr("Iris n'arrive pas à entendre cet ordinateur.")
    return tr("Iris n'arrive pas à lire le son de ce fichier.")


def _title_label(title: str) -> QLabel:
    """Titre sur une ligne, coupé s'il est trop long."""
    label = text_label("", theme_manager.current.slate_900, 13, bold=True)
    label.setWordWrap(False)
    # Sinon la police mesurée n'est pas celle qui s'affiche.
    label.ensurePolished()
    shown = label.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, _TITLE_WIDTH_PX)
    label.setText(shown)
    label.setToolTip(title)
    return label


def _remove_button(title: str, on_click: Callable[[], None]) -> QPushButton:
    theme = theme_manager.current
    button = QPushButton()
    button.setIcon(icon_pixmap("window_close", theme.slate_500, 11))
    button.setIconSize(QSize(11, 11))
    button.setAccessibleName(tr("Retirer {title}").format(title=title))
    button.setToolTip(tr("Retirer"))
    button.setFixedSize(_REMOVE_PX, _REMOVE_PX)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(
        "QPushButton { background: transparent; border: none;"
        f" border-radius: {_REMOVE_PX // 2}px; }}"
        f"QPushButton:hover {{ background: {theme.slate_200}; }}"
    )
    button.clicked.connect(lambda: on_click())
    return button
