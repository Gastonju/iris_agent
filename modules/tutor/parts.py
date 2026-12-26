"""Éléments visuels communs au panneau et à la fenêtre du Tutor."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from shared.side_panel.parts import outline_button, text_label
from shared.side_panel.side_panel import CONTENT_WIDTH_PX
from shared.ui_theme.theme import theme_manager

_CARD_PADDING_PX = 14
_CARD_SPACING_PX = 6
_CARD_RADIUS_PX = 14
_SERIF_FAMILY = "Georgia"
# Place perdue de chaque côté du texte d'un bouton.
_BUTTON_PADDING_PX = 16
# Taille des lettres selon la longueur : un long texte doit tenir sur la fiche.
_READING_SIZES = ((110, 20), (220, 17))
_SMALLEST_READING_PX = 14
_BAR_HEIGHT_PX = 6
# Largeur où un long texte se lit bien.
PAGE_WIDTH_PX = 660
SCROLLBAR_WIDTH_PX = 6


def tinted_card(background: str, border: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    """Bloc arrondi et la colonne où placer son contenu.

    Args:
        background: Couleur de fond du thème courant.
        border: Couleur du contour, `None` pour ne pas en mettre.
    """
    card = QFrame()
    card.setObjectName("tutorCard")
    outline = f"1px solid {border}" if border else "none"
    card.setStyleSheet(
        f"#tutorCard {{ background: {background}; border: {outline};"
        f" border-radius: {_CARD_RADIUS_PX}px; }}"
    )
    column = QVBoxLayout(card)
    column.setContentsMargins(*(_CARD_PADDING_PX,) * 4)
    column.setSpacing(_CARD_SPACING_PX)
    return card, column


def reading_label(text: str) -> QLabel:
    """Texte à lire et à réfléchir (question, réponse), dans une police de livre."""
    sizes = (size for max_chars, size in _READING_SIZES if len(text) <= max_chars)
    return serif_label(text, next(sizes, _SMALLEST_READING_PX))


def serif_label(text: str, size_px: int, *, bold: bool = False) -> QLabel:
    """Texte dans une police de livre."""
    label = text_label(text, theme_manager.current.slate_900, size_px, bold=bold)
    label.setStyleSheet(f"{label.styleSheet()} font-family: {_SERIF_FAMILY};")
    return label


def choice_button(
    text: str, on_click: Callable[[], None], width_px: int = CONTENT_WIDTH_PX
) -> QPushButton:
    """Un choix d'une liste, sur une ligne, coupé s'il est trop long.

    Args:
        text: Texte tel quel : il peut venir d'une autre application.
        on_click: Appelé au clic.
        width_px: Place où il s'affiche, celle du panneau par défaut.
    """
    button = outline_button("", on_click)
    style = "QPushButton { text-align: left; font-weight: 500; }"
    button.setStyleSheet(button.styleSheet() + style)
    # Sinon la police mesurée n'est pas celle qui s'affiche.
    button.ensurePolished()
    room = width_px - 2 * _BUTTON_PADDING_PX
    shown = button.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, room)
    # Pour Qt, « & » souligne la lettre qui suit.
    button.setText(shown.replace("&", "&&"))
    button.setAccessibleName(text)
    return button


def in_the_middle(content: QWidget) -> QHBoxLayout:
    """Place `content`, de largeur fixe, à égale distance des deux côtés.

    Un alignement ferait la même chose, mais couperait la dernière ligne des longs textes.
    """
    row = QHBoxLayout()
    row.addStretch(1)
    row.addWidget(content)
    row.addStretch(1)
    return row


def scrolling(content: QWidget) -> QScrollArea:
    """Zone sans cadre, où `content` défile de haut en bas."""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(content)
    area.setStyleSheet(
        "QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }"
        + _scroll_bar_style()
    )
    return area


def _scroll_bar_style() -> str:
    return (
        f"QScrollBar:vertical {{ background: transparent; width: {SCROLLBAR_WIDTH_PX}px;"
        " margin: 0; }"
        f"QScrollBar:horizontal {{ background: transparent; height: {SCROLLBAR_WIDTH_PX}px;"
        " margin: 0; }"
        f"QScrollBar::handle {{ background: {theme_manager.current.scrollbar_thumb};"
        " border-radius: 3px; min-height: 24px; min-width: 24px; }"
        "QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }"
        "QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }"
    )


def scroll_to(widget: QWidget) -> None:
    """Fait défiler la zone où se trouve `widget`, s'il y en a une, jusqu'à le voir."""
    parent = widget.parentWidget()
    while parent is not None and not isinstance(parent, QScrollArea):
        parent = parent.parentWidget()
    if parent is not None:
        parent.ensureWidgetVisible(widget)


def reading_page(page: QWidget) -> QScrollArea:
    """Zone où `page` se lit d'un trait, au milieu, sur une largeur confortable."""
    page.setFixedWidth(PAGE_WIDTH_PX)
    content = QWidget()
    around = QVBoxLayout(content)
    around.setContentsMargins(0, 0, 0, 0)
    around.addLayout(in_the_middle(page))
    around.addStretch(1)
    return scrolling(content)


class ProgressBar(QWidget):
    """Barre arrondie."""

    def __init__(self, value: float) -> None:
        """Construit la barre.

        Args:
            value: Part remplie, de 0 à 1.
        """
        super().__init__()
        self._value = value
        self.setFixedHeight(_BAR_HEIGHT_PX)

    def set_value(self, value: float) -> None:
        """Change la part remplie, de 0 à 1."""
        if value != self._value:
            self._value = value
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Fond gris, puis la part remplie. Rien n'est rempli à zéro."""
        del event
        theme = theme_manager.current
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        radius = _BAR_HEIGHT_PX / 2
        painter.setBrush(QColor(theme.slate_200))
        painter.drawRoundedRect(QRectF(self.rect()), radius, radius)
        if self._value > 0:
            painter.setBrush(QColor(theme.teal))
            width = max(float(_BAR_HEIGHT_PX), self.width() * self._value)
            painter.drawRoundedRect(QRectF(0, 0, width, self.height()), radius, radius)
        painter.end()


class WritingBox(QPlainTextEdit):
    """Champ sur plusieurs lignes. Avec `on_send`, Entrée envoie et Maj+Entrée va à la ligne."""

    def __init__(
        self, placeholder: str, height_px: int, on_send: Callable[[], None] | None = None
    ) -> None:
        """Construit un champ vide.

        Args:
            placeholder: Ce qu'il faut y écrire, déjà traduit.
            height_px: Hauteur fixe : un long texte défile.
            on_send: Appelé par Entrée, `None` pour que Entrée aille à la ligne.
        """
        super().__init__()
        self._on_send = on_send
        theme = theme_manager.current
        self.setPlaceholderText(placeholder)
        self.setFixedHeight(height_px)
        self.setTabChangesFocus(True)
        self.setStyleSheet(
            f"QPlainTextEdit {{ color: {theme.slate_900}; background: {theme.bg_card};"
            f" border: 1px solid {theme.slate_200}; border-radius: 12px; padding: 8px;"
            f" font-size: 13px; font-family: {theme.font_family}; }}" + _scroll_bar_style()
        )

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Entrée envoie, s'il y a quelqu'un à qui envoyer."""
        is_enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        is_new_line = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if self._on_send is not None and is_enter and not is_new_line:
            self._on_send()
        else:
            super().keyPressEvent(event)
