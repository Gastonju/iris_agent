"""Fiche de révision qui se retourne, comme une carte en papier."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEasingCurve, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from modules.tutor.parts import outline_button, reading_label, text_label
from shared.animation_preference import animations_enabled
from shared.i18n.translator import tr
from shared.side_panel.parts import panel_button
from shared.ui_theme.theme import theme_manager

CARD_WIDTH_PX, CARD_HEIGHT_PX = 456, 292
_PADDING_PX = 30
_RADIUS_PX = 20
_FLIP_MS = 420
_BUTTON_WIDTH_PX = 176
_SHADOW_BLUR_PX, _SHADOW_OFFSET_PX, _SHADOW_ALPHA = 36, 10, 30


class FlashCard(QWidget):
    """Une question, puis sa réponse au dos."""

    def __init__(self) -> None:
        """Construit une fiche vide."""
        super().__init__()
        self.setFixedSize(CARD_WIDTH_PX, CARD_HEIGHT_PX)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(_SHADOW_BLUR_PX)
        shadow.setOffset(0, _SHADOW_OFFSET_PX)
        shadow.setColor(QColor(15, 23, 42, _SHADOW_ALPHA))
        self.setGraphicsEffect(shadow)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._face: QFrame | None = None
        # Image du recto puis du verso, dessinée pendant que la fiche tourne.
        self._sides: tuple[QPixmap, QPixmap] | None = None
        self._turned = 0.0
        self._flip = QVariantAnimation(self)
        self._flip.setDuration(_FLIP_MS)
        self._flip.setStartValue(0.0)
        self._flip.setEndValue(1.0)
        self._flip.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._flip.valueChanged.connect(self._on_turning)
        self._flip.finished.connect(self._on_turned)

    def show_question(self, label: str, question: str, on_reveal: Callable[[], None]) -> None:
        """Montre le recto.

        Args:
            label: Rang de la fiche, déjà traduit.
            question: Question.
            on_reveal: Appelé au clic sur « Voir la réponse ».
        """
        self._flip.stop()
        self._on_turned()
        theme = theme_manager.current
        reveal = panel_button(tr("Voir la réponse"), on_reveal, primary=True)
        reveal.setStyleSheet(
            f"{reveal.styleSheet()} color: {theme.bg_card}; background: {theme.slate_900};"
        )
        self._set_face(_face(label, question, [reveal], theme.bg_card))

    def show_answer(self, answer: str, source: str, on_grade: Callable[[bool], None]) -> None:
        """Retourne la fiche.

        Args:
            answer: Réponse.
            source: D'où elle vient dans le cours, déjà traduit, vide si l'on ne sait pas.
            on_grade: Reçoit `True` si l'élève savait.
        """
        front = self.grab()
        buttons = [
            outline_button(tr("À revoir"), lambda: on_grade(False)),
            panel_button(tr("Je savais"), lambda: on_grade(True), primary=True),
        ]
        theme = theme_manager.current
        label = f"{tr('Réponse')} · {source}" if source else tr("Réponse")
        self._set_face(_face(label, answer, buttons, theme.teal_surface))
        if animations_enabled() and self.isVisible():
            self._sides = (front, self.grab())
            self._turned = 0.0
            if self._face is not None:
                self._face.hide()
            self._flip.start()

    def lock(self) -> None:
        """Désactive les boutons : la réponse est notée."""
        for button in self.findChildren(QPushButton):
            button.setEnabled(False)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Pendant qu'elle tourne, la fiche se rétrécit puis montre l'autre côté."""
        del event
        if self._sides is None:
            return
        side = self._sides[0] if self._turned < 0.5 else self._sides[1]
        width = self.width() * abs(1 - 2 * self._turned)
        target = QRectF((self.width() - width) / 2, 0, width, self.height())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(target, side, QRectF(side.rect()))
        painter.end()

    def _on_turning(self, value: float) -> None:
        self._turned = value
        self.update()

    def _on_turned(self) -> None:
        self._sides = None
        if self._face is not None:
            self._face.show()
        self.update()

    def _set_face(self, face: QFrame) -> None:
        if self._face is not None:
            self._layout.removeWidget(self._face)
            # Pas tout de suite : la demande vient d'un de ses boutons.
            self._face.hide()
            self._face.deleteLater()
        self._face = face
        self._layout.addWidget(face)
        face.show()
        self._layout.activate()


def _face(label: str, text: str, buttons: list[QPushButton], background: str) -> QFrame:
    theme = theme_manager.current
    face = QFrame()
    face.setObjectName("tutorFace")
    face.setStyleSheet(
        f"#tutorFace {{ background: {background}; border: 1px solid {theme.slate_200};"
        f" border-radius: {_RADIUS_PX}px; }}"
    )
    column = QVBoxLayout(face)
    column.setContentsMargins(_PADDING_PX, _PADDING_PX - 4, _PADDING_PX, _PADDING_PX - 4)
    column.setSpacing(14)
    column.addWidget(text_label(label, theme.teal, 12, bold=True))
    column.addWidget(reading_label(text))
    column.addStretch(1)
    row = QHBoxLayout()
    row.setSpacing(18)
    row.setAlignment(Qt.AlignmentFlag.AlignHCenter)
    for button in buttons:
        button.setFixedWidth(_BUTTON_WIDTH_PX)
        row.addWidget(button)
    column.addLayout(row)
    return face
