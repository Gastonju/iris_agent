"""Petite fenêtre au style d'Iris, et la question posée avant une action."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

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
    dialog = IrisDialog(parent, title)
    label = make_label(question, color=theme_manager.current.slate_600, size=13)
    label.setWordWrap(True)
    dialog.body.addWidget(label)
    accept, cancel = dialog.add_buttons(action, is_final=is_final)
    # Une touche Entrée de trop ne doit rien effacer.
    accept.setAutoDefault(False)
    cancel.setDefault(True)
    cancel.setFocus()
    return dialog.ask()


class IrisDialog(QDialog):
    """Fenêtre sans cadre, au thème d'Iris. Le reste d'Iris s'assombrit derrière."""

    def __init__(self, parent: QWidget, title: str) -> None:
        """Prépare la fenêtre, à remplir par `body` puis `add_buttons`.

        Args:
            parent: Élément de la fenêtre d'Iris qui l'ouvre.
            title: Titre.
        """
        flags = Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint
        self._window = parent.window()
        super().__init__(self._window, flags)
        theme = theme_manager.current
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(title)
        self.setFixedWidth(_WIDTH_PX)
        around = QVBoxLayout(self)
        around.setContentsMargins(*[_SHADOW_ROOM_PX] * 4)
        card = Card(bg=theme.bg_card, border=theme.slate_300)
        around.addWidget(card)
        self.body = QVBoxLayout(card)
        self.body.setContentsMargins(22, 20, 22, 18)
        self.body.setSpacing(8)
        label = make_label(title, color=theme.slate_900, size=16, bold=True)
        label.setWordWrap(True)
        self.body.addWidget(label)

    def add_buttons(
        self, action: str, *, is_final: bool = False
    ) -> tuple[QPushButton, QPushButton]:
        """Ajoute en bas le bouton qui accepte, et « Annuler ».

        Args:
            action: Texte du bouton qui accepte.
            is_final: L'action ne peut pas être annulée : bouton rouge.
        """
        theme = theme_manager.current
        self.body.addSpacing(10)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        cancel = make_button(
            tr("Annuler"), bg=theme.bg_card, fg=theme.slate_700, border=theme.slate_200
        )
        cancel.clicked.connect(self.reject)
        accept = make_button(action, bg=theme.red if is_final else theme.teal, fg=theme.white)
        accept.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(accept)
        self.body.addLayout(buttons)
        return accept, cancel

    def ask(self) -> bool:
        """Ouvre la fenêtre et attend. Vrai si l'utilisateur accepte."""
        veil = QWidget(self._window)
        style_frame(veil, "ui-veil", _VEIL)
        veil.setGeometry(self._window.rect())
        veil.show()
        is_agreed = self.exec() == QDialog.DialogCode.Accepted
        for widget in (veil, self):
            widget.hide()
            widget.deleteLater()
        return is_agreed
