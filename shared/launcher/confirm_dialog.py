"""Question posée avant une action, dans une fenêtre au style d'Iris."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget

from shared.i18n import tr
from shared.launcher.widgets import Card, make_button, make_label, style_frame
from shared.ui_theme.theme import theme_manager

_WIDTH_PX = 460
# Place laissée à l'ombre autour de la carte.
_SHADOW_ROOM_PX = 24
# Assombrit la fenêtre d'Iris derrière la question, dans tous les thèmes.
_VEIL = "background-color: rgba(2, 6, 23, 120);"


def confirm(
    parent: QWidget, title: str, question: str, action: str, *, is_final: bool = False
) -> bool:
    """Demande l'accord de l'utilisateur, et attend sa réponse.

    Args:
        parent: Élément de la fenêtre d'Iris qui pose la question.
        title: Ce qui va se passer.
        question: La question, avec ses conséquences.
        action: Texte du bouton qui accepte, comme « Supprimer ».
        is_final: L'action ne peut pas être annulée : bouton rouge.

    Returns:
        Vrai si l'utilisateur accepte. Échap et la touche Entrée refusent.
    """
    window = parent.window()
    veil = QWidget(window)
    style_frame(veil, "ui-veil", _VEIL)
    veil.setGeometry(window.rect())
    veil.show()
    dialog = _ConfirmDialog(window, title, question, action, is_final=is_final)
    is_agreed = dialog.exec() == QDialog.DialogCode.Accepted
    for widget in (veil, dialog):
        widget.hide()
        widget.deleteLater()
    return is_agreed


class _ConfirmDialog(QDialog):
    def __init__(
        self, window: QWidget, title: str, question: str, action: str, *, is_final: bool
    ) -> None:
        super().__init__(window, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        theme = theme_manager.current
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(title)
        self.setFixedWidth(_WIDTH_PX)
        around = QVBoxLayout(self)
        around.setContentsMargins(*[_SHADOW_ROOM_PX] * 4)
        card = Card(bg=theme.bg_card, border=theme.slate_300)
        around.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(8)
        for label in (
            make_label(title, color=theme.slate_900, size=16, bold=True),
            make_label(question, color=theme.slate_600, size=13),
        ):
            label.setWordWrap(True)
            layout.addWidget(label)
        layout.addSpacing(10)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        cancel = make_button(
            tr("Annuler"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        cancel.clicked.connect(self.reject)
        # Une touche Entrée de trop ne doit rien effacer.
        cancel.setDefault(True)
        accept = make_button(action, bg=theme.red if is_final else theme.teal, fg=theme.white)
        accept.setAutoDefault(False)
        accept.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(accept)
        layout.addLayout(buttons)
        cancel.setFocus()
