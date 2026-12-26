"""Choix entre les entraînements : rien n'est demandé à l'IA avant que l'élève ait choisi."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from PySide6.QtWidgets import QVBoxLayout, QWidget

from modules.tutor.lesson import StudyMode
from modules.tutor.parts import serif_label, tinted_card
from shared.i18n.translator import tr
from shared.side_panel.parts import panel_button, text_label
from shared.ui_theme.theme import theme_manager

# Textes sources en français, à traduire avec `tr()`.
_CHOICES = (
    (
        StudyMode.QUIZ,
        "Quiz",
        "Quatre réponses, une seule est juste. Ce que tu rates revient jusqu'à ce que tu le "
        "comprennes.",
    ),
    (
        StudyMode.PROGRESSIVE,
        "Questions progressives",
        "Iris commence facile, puis monte d'un cran à chaque bonne réponse.",
    ),
    (
        StudyMode.ORAL,
        "Oral blanc",
        "Iris joue l'examinateur : il te demande d'expliquer et rebondit sur tes réponses.",
    ),
)


class PracticeChoice(QWidget):
    """Ce que propose chaque entraînement, et un bouton pour le commencer."""

    def __init__(self, on_choose: Callable[[StudyMode], None]) -> None:
        """Construit la vue.

        Args:
            on_choose: Reçoit l'entraînement choisi.
        """
        super().__init__()
        theme = theme_manager.current
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(14)
        column.addWidget(serif_label(tr("Comment veux-tu t'entraîner ?"), 20))
        for mode, name, text in _CHOICES:
            card, inside = tinted_card(theme.bg_card, theme.slate_200)
            inside.addWidget(text_label(tr(name), theme.slate_900, 15, bold=True))
            inside.addWidget(text_label(tr(text), theme.slate_600, 13))
            inside.addSpacing(4)
            start = panel_button(tr("Commencer"), partial(on_choose, mode), primary=True)
            # Lu à voix haute, « Commencer » ne dirait pas quoi.
            start.setAccessibleName(tr(name))
            inside.addWidget(start)
            column.addWidget(card)
