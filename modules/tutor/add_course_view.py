"""« Ajoute ton cours » : fichiers, vidéo écoutée, photos et texte, réunis en un seul cours."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QMimeData, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from modules.tutor.computer_sound import can_listen_to_computer
from modules.tutor.course_draft import (
    PHOTO_SUFFIXES,
    RECORDING_SUFFIXES,
    CourseDraft,
    DocumentKind,
    DocumentState,
)
from modules.tutor.draft_document_row import DraftDocumentRow
from modules.tutor.flash_card import CARD_WIDTH_PX
from modules.tutor.parts import (
    SCROLLBAR_WIDTH_PX,
    ProgressBar,
    WritingBox,
    in_the_middle,
    scrolling,
    serif_label,
    tinted_card,
)
from shared.i18n.translator import tr
from shared.pdf_text.pdf_file import PdfProblem
from shared.side_panel.parts import link_button, panel_button, text_label
from shared.ui_theme.icons import icon_pixmap
from shared.ui_theme.theme import theme_manager
from shared.voice.ear_download import EAR_SIZE_MB

_TEXT_HEIGHT_PX = 84
_CHOICE_HEIGHT_PX = 112
_CHOICE_ICON_PX = 24
# Le temps restant et le minuteur avancent entre deux morceaux écrits.
_REFRESH_MS = 1000

# Textes sources en français, à traduire avec `tr()`.
PDF_PROBLEM_MESSAGES = {
    PdfProblem.UNREADABLE: "Iris n'arrive pas à ouvrir ce PDF. Essaie un autre fichier, ou colle "
    "le texte du cours.",
    PdfProblem.PROTECTED: "Ce PDF est protégé par un mot de passe. Colle plutôt le texte du cours.",
    PdfProblem.SCANNED: "Ce PDF est fait d'images, et Iris n'arrive pas à y lire de texte. Colle "
    "plutôt le texte du cours.",
    PdfProblem.TOO_LONG: "Ce PDF est trop long à lire. Essaie un fichier plus court, ou colle le "
    "texte du cours.",
    PdfProblem.NO_READER: "Il manque à Iris la pièce qui lit les PDF. Réinstalle Iris, ou colle le "
    "texte du cours.",
}
NO_VIDEO_TEXT = (
    "Iris ne peut pas encore écouter une vidéo en direct sur cet ordinateur. Choisis le fichier de "
    "la vidéo, ou colle sa transcription ici."
)
NO_DOCUMENT_TEXT = (
    "Iris n'arrive pas à lire ce document. Enregistre-le en PDF, ou colle son texte ici."
)
MISSING_FILE_TEXT = (
    "Un de tes fichiers a été déplacé ou supprimé. Retire-le de la liste, puis ajoute-le de "
    "nouveau."
)
TOO_SHORT_TEXT = (
    "Il n'y a pas encore assez de texte pour un cours, au moins un paragraphe : sans lui, les "
    "fiches n'auraient pas de sens."
)
_NOTHING_TEXT = "Ajoute d'abord ton cours : un fichier, une vidéo à écouter ou un texte."
_NO_EAR_TEXT = "Installe d'abord l'oreille d'Iris, ou retire l'enregistrement de la liste."


@dataclass(frozen=True)
class DraftActions:
    """Ce que l'écran demande à la fenêtre."""

    create: Callable[[], None]
    # Écoute ce que joue l'ordinateur, une fois l'oreille installée.
    listen: Callable[[], None]


class AddCourseView(QWidget):
    """Suit le cours en préparation, sans se reconstruire : le texte tapé reste."""

    def __init__(self, draft: CourseDraft, actions: DraftActions, warning: str = "") -> None:
        """Construit la vue.

        Args:
            draft: Cours en préparation.
            actions: Ce que les boutons demandent à la fenêtre.
            warning: Pourquoi le cours n'a pas pu être lu (texte source en français).
        """
        super().__init__()
        self._draft, self._actions = draft, actions
        theme = theme_manager.current
        outside = QVBoxLayout(self)
        outside.setContentsMargins(0, 0, 0, 0)
        outside.setSpacing(12)
        documents, column = _narrow_column()
        content = QWidget()
        around = QVBoxLayout(content)
        around.setContentsMargins(0, 0, 0, 0)
        around.addLayout(in_the_middle(documents))
        around.addStretch(1)
        area = scrolling(content)
        outside.addWidget(area, 1)
        # Hors du défilement : le bouton reste visible, quel que soit le nombre de documents.
        end, below = _narrow_column()
        bottom = in_the_middle(end)
        outside.addLayout(bottom)
        # La barre de défilement décale les documents : le bouton les suit.
        area.verticalScrollBar().rangeChanged.connect(
            lambda _, last: bottom.setContentsMargins(0, 0, SCROLLBAR_WIDTH_PX if last else 0, 0)
        )
        column.addWidget(serif_label(tr("Ajoute ton cours"), 20))
        text = tr("Un seul document ou plusieurs ensemble : Iris en fait un seul cours.")
        column.addWidget(text_label(text, theme.slate_500, 13))
        self._warning, inside = tinted_card(theme.amber_surface)
        self._warning_text = text_label("", theme.slate_900, 13)
        inside.addWidget(self._warning_text)
        column.addWidget(self._warning)
        column.addLayout(self._choices())
        self._ear = _EarCard(draft, actions.listen)
        column.addWidget(self._ear)
        self._rows: list[DraftDocumentRow] = []
        self._list = QVBoxLayout()
        self._list.setSpacing(8)
        column.addLayout(self._list)
        self._text = WritingBox(tr("Ou colle ici le texte de ton cours"), _TEXT_HEIGHT_PX)
        # Un fichier lâché sur le champ est un document, pas une adresse à y écrire.
        self._text.setAcceptDrops(False)
        self.setAcceptDrops(True)
        self._text.setPlainText(draft.text)
        self._text.textChanged.connect(self._keep_text)
        column.addWidget(self._text)
        self._create = panel_button(tr("Créer mon cours"), self._on_create, primary=True)
        below.addWidget(self._create)
        self._wanted, inside = tinted_card(theme.teal_tint_active)
        text = tr(
            "C'est noté : ton cours se crée tout seul dès qu'Iris a fini d'écrire. Tu peux fermer "
            "cette fenêtre."
        )
        inside.addWidget(text_label(text, theme.slate_900, 13))
        inside.addWidget(link_button(tr("Attendre, je veux encore ajouter"), self._not_yet))
        below.addWidget(self._wanted)
        self._note = text_label("", theme.slate_500, 12)
        below.addWidget(self._note)
        draft.changed.connect(self.refresh)
        self._timer = QTimer(self)
        self._timer.setInterval(_REFRESH_MS)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.refresh()
        self._warn(tr(warning) if warning else "")

    def refresh(self) -> None:
        """Montre où en est le cours en préparation."""
        documents = self._draft.documents
        if documents != tuple(row.document for row in self._rows):
            self._show_rows()
        for row in self._rows:
            row.refresh()
        self._ear.refresh()
        self._create.setVisible(not self._draft.is_wanted)
        self._wanted.setVisible(self._draft.is_wanted)
        is_busy = self._draft.is_writing and self._draft.has_ear
        self._note.setVisible(not self._draft.is_wanted)
        self._note.setText(
            tr("Iris écrit encore, mais tu peux déjà cliquer : le cours se créera à la fin.")
            if is_busy
            else tr(
                "Le cours reste sur ton ordinateur. L'IA ne reçoit que les pages étudiées et les "
                "photos, ou tout le texte si tu lui demandes de lire le cours en entier."
            )
        )

    # ─── Morceaux ─────────────────────────────────────────────────────────────

    def _choices(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)
        files = tr("PDF, vidéo, audio, photos. Tu peux aussi les glisser ici.")
        row.addWidget(
            _choice_card("paperclip", tr("Choisir des fichiers"), files, self._choose_files)
        )
        if can_listen_to_computer():
            text = tr("Elle joue, Iris écrit ce qui est dit")
            row.addWidget(_choice_card("play", tr("Écouter une vidéo"), text, self._actions.listen))
        return row

    def _show_rows(self) -> None:
        kept = {row.document: row for row in self._rows}
        self._rows = [
            kept.pop(document) if document in kept else DraftDocumentRow(self._draft, document)
            for document in self._draft.documents
        ]
        for row in kept.values():
            self._list.removeWidget(row)
            row.hide()
            # Pas tout de suite : la demande vient de sa croix.
            row.deleteLater()
        for row in self._rows:
            if self._list.indexOf(row) < 0:
                self._list.addWidget(row)
                # Sinon Qt ne l'affiche qu'au tour suivant.
                row.show()

    # ─── Choix de l'élève ─────────────────────────────────────────────────────

    def _choose_files(self) -> None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        suffixes = " ".join(f"*{suffix}" for suffix in sorted(_all_suffixes()))
        names, _filter = QFileDialog.getOpenFileNames(
            self.window(), tr("Choisir des fichiers"), folder, f"{tr('Cours')} ({suffixes})"
        )
        if names:
            self._warn(self._draft.add_files([Path(name) for name in names]))

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """Accepte les fichiers de l'ordinateur."""
        if _dragged_files(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        """Ajoute les fichiers lâchés sur l'écran."""
        event.acceptProposedAction()
        self._warn(self._draft.add_files(_dragged_files(event.mimeData())))

    def _keep_text(self) -> None:
        self._draft.text = self._text.toPlainText()

    def _on_create(self) -> None:
        if self._draft.is_empty:
            self._warn(tr(_NOTHING_TEXT))
        elif not self._draft.has_ear and any(
            document.state is DocumentState.WAITING for document in self._draft.documents
        ):
            self._warn(tr(_NO_EAR_TEXT))
        else:
            self._warn("")
            self._actions.create()

    def _not_yet(self) -> None:
        self._draft.is_wanted = False
        self.refresh()

    def _warn(self, message: str) -> None:
        self._warning_text.setText(message)
        self._warning.setVisible(bool(message))


class _EarCard(QWidget):
    """Installe l'oreille d'Iris, seulement quand elle sert."""

    def __init__(self, draft: CourseDraft, on_listen: Callable[[], None]) -> None:
        super().__init__()
        self._draft = draft
        theme = theme_manager.current
        around = QVBoxLayout(self)
        around.setContentsMargins(0, 0, 0, 0)
        card, inside = tinted_card(theme.teal_tint_active)
        around.addWidget(card)
        self._title = text_label("", theme.slate_900, 14, bold=True)
        inside.addWidget(self._title)
        self._text = text_label("", theme.slate_600, 13)
        inside.addWidget(self._text)
        self._bar = ProgressBar(0)
        inside.addWidget(self._bar)
        self._install = panel_button("", draft.download.start, primary=True)
        inside.addWidget(self._install)
        self._listen = panel_button(tr("Commencer à écouter"), on_listen, primary=True)
        inside.addWidget(self._listen)
        self._stop = link_button(tr("Arrêter"), draft.stop_download)
        inside.addWidget(self._stop)

    def refresh(self) -> None:
        """Montre l'étape en cours, rien si l'oreille n'est pas utile."""
        draft, share = self._draft, self._draft.download.share
        wants_video, has_ear = draft.video_title is not None, draft.has_ear
        is_needed = wants_video or any(
            document.kind is DocumentKind.RECORDING and document.state is DocumentState.WAITING
            for document in draft.documents
        )
        self.setVisible(share is not None or wants_video or (is_needed and not has_ear))
        self._bar.setVisible(share is not None)
        self._stop.setVisible(share is not None)
        self._install.setVisible(share is None and not has_ear)
        self._listen.setVisible(share is None and has_ear)
        if share is not None:
            self._bar.set_value(share)
            title = tr("Installation de l'oreille d'Iris : {share} %")
            self._title.setText(title.format(share=int(100 * share)))
            self._text.setText(tr("Tu peux fermer cette fenêtre : elle continue."))
        elif has_ear:
            self._title.setText(tr("L'oreille d'Iris est prête"))
            self._text.setText(tr("Prépare ta vidéo, puis clique ici."))
        elif draft.download.has_failed:
            self._title.setText(tr("L'installation s'est arrêtée"))
            self._text.setText(
                tr("Vérifie ta connexion. Iris reprendra là où elle s'était arrêtée.")
            )
            self._install.setText(tr("Reprendre"))
        else:
            self._title.setText(tr("Iris a besoin de son oreille"))
            self._text.setText(
                tr(
                    "C'est elle qui écrit ce qui est dit, sur ton ordinateur et sans Internet : le "
                    "son ne part nulle part. Elle s'installe une seule fois."
                )
            )
            self._install.setText(tr("Installer ({size} Mo)").format(size=EAR_SIZE_MB))


def _narrow_column() -> tuple[QWidget, QVBoxLayout]:
    """Bloc de la largeur d'une fiche, et la colonne où placer son contenu."""
    block = QWidget()
    block.setFixedWidth(CARD_WIDTH_PX)
    column = QVBoxLayout(block)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(12)
    return block, column


def _all_suffixes() -> frozenset[str]:
    return RECORDING_SUFFIXES | PHOTO_SUFFIXES | {".pdf"}


def _dragged_files(content: QMimeData) -> list[Path]:
    """Fichiers de l'ordinateur, sans les adresses d'un site."""
    return [Path(url.toLocalFile()) for url in content.urls() if url.isLocalFile()]


def _choice_card(icon_key: str, title: str, text: str, on_click: Callable[[], None]) -> QPushButton:
    """Gros bouton : une icône, un titre et une ligne d'explication."""
    theme = theme_manager.current
    button = QPushButton()
    button.setObjectName("courseChoice")
    button.setAccessibleName(title)
    button.setAccessibleDescription(text)
    button.setFixedHeight(_CHOICE_HEIGHT_PX)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setStyleSheet(
        f"#courseChoice {{ background: {theme.bg_card}; border: 1px solid {theme.slate_200};"
        " border-radius: 14px; }"
        f"#courseChoice:hover, #courseChoice:focus {{ border-color: {theme.teal};"
        f" background: {theme.teal_tint_active}; }}"
    )
    column = QVBoxLayout(button)
    column.setContentsMargins(14, 12, 14, 12)
    column.setSpacing(4)
    icon = QLabel()
    icon.setPixmap(icon_pixmap(icon_key, theme.teal, _CHOICE_ICON_PX))
    labels = (
        icon,
        text_label(title, theme.slate_900, 14, bold=True),
        text_label(text, theme.slate_500, 12),
    )
    for label in labels:
        # Le clic est pour le bouton.
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        column.addWidget(label)
    column.addStretch(1)
    button.clicked.connect(lambda: on_click())
    return button
