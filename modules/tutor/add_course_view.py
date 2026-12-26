"""Ajout d'un cours dans la fenêtre du Tutor : un fichier PDF, ou un texte collé."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QFileDialog, QVBoxLayout, QWidget

from modules.tutor.parts import WritingBox, serif_label, tinted_card
from shared.i18n.translator import tr
from shared.pdf_text.pdf_file import PdfProblem
from shared.side_panel.parts import outline_button, panel_button, text_label
from shared.ui_theme.theme import theme_manager

_TEXT_HEIGHT_PX = 118
# Quelques mots ne suffisent pas : l'IA écrirait des fiches passe-partout.
_MIN_TEXT_CHARS = 150

# Textes sources en français, à traduire avec `tr()`.
PDF_PROBLEM_MESSAGES = {
    PdfProblem.UNREADABLE: "Iris n'arrive pas à ouvrir ce PDF. Essaie un autre fichier, ou colle "
    "le texte du cours.",
    PdfProblem.PROTECTED: "Ce PDF est protégé par un mot de passe. Colle plutôt le texte du cours.",
    PdfProblem.SCANNED: "Ce PDF est fait d'images, et Iris n'arrive pas à y lire de texte. Colle "
    "plutôt le texte du cours.",
}
NO_VIDEO_TEXT = (
    "Iris ne peut pas écouter une vidéo. Sur YouTube, clique sur « Afficher la transcription » "
    "sous la vidéo, puis colle le texte ici."
)
NO_DOCUMENT_TEXT = (
    "Iris n'arrive pas à lire ce document. Enregistre-le en PDF, ou colle son texte ici."
)
_TOO_SHORT = (
    "Colle un passage plus long, au moins un paragraphe : sans le cours, les fiches n'auraient "
    "pas de sens."
)


class AddCourseView(QWidget):
    """Un bouton pour choisir un PDF, et un champ pour coller un texte."""

    def __init__(
        self,
        on_pdf: Callable[[Path], None],
        on_text: Callable[[str], None],
        warning: str = "",
    ) -> None:
        """Construit la vue.

        Args:
            on_pdf: Reçoit le fichier choisi.
            on_text: Reçoit le texte collé.
            warning: Pourquoi le cours n'a pas pu être lu (texte source en français).
        """
        super().__init__()
        self._on_pdf, self._on_text = on_pdf, on_text
        theme = theme_manager.current
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        column.addWidget(serif_label(tr("Ajoute ton cours"), 20))
        text = tr(
            "Iris en tire un plan de révision, une carte mentale, un podcast, des quiz, des fiches "
            "et des explications. Le cours reste sur ton ordinateur. L'IA ne reçoit que les pages "
            "étudiées, ou tout le texte si tu lui demandes de lire le cours en entier."
        )
        column.addWidget(text_label(text, theme.slate_500, 13))
        self._warning, inside = tinted_card(theme.amber_surface)
        self._warning_text = text_label("", theme.slate_900, 13)
        inside.addWidget(self._warning_text)
        column.addWidget(self._warning)
        column.addWidget(panel_button(tr("Choisir un PDF"), self._choose_pdf, primary=True))
        column.addWidget(text_label(tr("ou colle le texte de ton cours"), theme.slate_500, 12))
        self._text = WritingBox(tr("Colle ton cours ici"), _TEXT_HEIGHT_PX)
        column.addWidget(self._text)
        column.addWidget(outline_button(tr("Utiliser ce texte"), self._send_text))
        self._warn(tr(warning) if warning else "")

    def _choose_pdf(self) -> None:
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        name, _filter = QFileDialog.getOpenFileName(
            self.window(), tr("Choisir un PDF"), folder, "PDF (*.pdf)"
        )
        if name:
            self._on_pdf(Path(name))

    def _send_text(self) -> None:
        text = self._text.toPlainText().strip()
        if len(text) < _MIN_TEXT_CHARS:
            self._warn(tr(_TOO_SHORT))
            return
        self._on_text(text)

    def _warn(self, message: str) -> None:
        self._warning_text.setText(message)
        self._warning.setVisible(bool(message))
