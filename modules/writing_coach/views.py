"""Contenus du panneau « Writing Coach » : fautes, version proposée, texte corrigé."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from modules.writing_coach.faults import Fault
from modules.writing_coach.watcher import Review
from shared.i18n.translator import tr
from shared.side_panel.parts import panel_button, panel_label
from shared.ui_theme.theme import theme_manager

_SPACING_PX = 10
_CARD_PADDING_PX = 12
_CARD_RADIUS_PX = 10
_FAULT_SPACING_PX = 8
_SURFACE_ALPHA = 0.08
_BORDER_ALPHA = 0.22


class FaultsView(QWidget):
    """Liste des fautes, version corrigée, et les deux façons de l'utiliser."""

    def __init__(
        self,
        review: Review,
        *,
        on_apply: Callable[[], None],
        on_copy: Callable[[], None],
        on_ignore: Callable[[str], None],
        apply_failed: bool = False,
    ) -> None:
        """Construit la vue.

        Args:
            review: Relecture à montrer, avec au moins une faute.
            on_apply: Corrige le texte dans l'application.
            on_copy: Copie la version corrigée.
            on_ignore: Ne signale plus la faute dont la clé est donnée.
            apply_failed: La dernière correction n'a pas pu aller au bout.
        """
        super().__init__()
        theme = theme_manager.current
        self._on_apply, self._on_copy = on_apply, on_copy
        layout = _column(self)
        if apply_failed:
            layout.addWidget(
                _message_card(
                    tr(
                        "Iris n'a pas pu tout corriger : le texte a changé ou l'application a "
                        "refusé. Clique dans ton texte et réessaie, ou utilise « Copier »."
                    ),
                    theme.amber_dark,
                    theme.amber,
                )
            )
        faults_card, faults = _card(theme.red)
        count = len(review.faults)
        title = tr("1 faute") if count == 1 else tr("{count} fautes").format(count=count)
        faults.addWidget(panel_label(title, theme.red, 13, bold=True))
        for fault in review.faults:
            faults.addWidget(_FaultRow(fault, on_ignore))
        layout.addWidget(faults_card)
        version_card, version = _card(None)
        version.addWidget(panel_label(tr("Version proposée"), theme.slate_500, 11, bold=True))
        version.addWidget(panel_label(review.corrected_passage, theme.slate_700, 13))
        layout.addWidget(version_card)
        self.apply_button = panel_button(tr("Appliquer"), self._apply, primary=True)
        self.copy_button = panel_button(tr("Copier"), self._copy, primary=False)
        layout.addWidget(self.apply_button)
        layout.addWidget(self.copy_button)

    def _apply(self) -> None:
        # Un double clic ne doit pas lancer deux corrections.
        self.apply_button.setEnabled(False)
        self.apply_button.setText(tr("Correction en cours…"))
        self._on_apply()

    def _copy(self) -> None:
        self._on_copy()
        self.copy_button.setText(tr("Copié"))


class GoodView(QWidget):
    """Une seule bonne nouvelle, en vert."""

    def __init__(self, text: str) -> None:
        """Construit la vue.

        Args:
            text: Texte source en français.
        """
        super().__init__()
        theme = theme_manager.current
        _column(self).addWidget(_message_card(tr(text), theme.green_dark, theme.green))


class _FaultRow(QWidget):
    """« envoi → envoie », la règle, et de quoi ne plus voir cette faute."""

    def __init__(self, fault: Fault, on_ignore: Callable[[str], None]) -> None:
        super().__init__()
        theme = theme_manager.current
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_FAULT_SPACING_PX)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(panel_label(f"{fault.wrong} → {fault.fix}", theme.slate_900, 13, bold=True))
        texts.addWidget(panel_label(fault.rule, theme.slate_600, 12))
        layout.addLayout(texts, 1)
        ignore = QPushButton(tr("Ignorer"))
        ignore.setCursor(Qt.CursorShape.PointingHandCursor)
        ignore.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        ignore.setStyleSheet(
            f"QPushButton {{ color: {theme.slate_500}; background: transparent; border: none;"
            f" font-size: 11px; font-family: {theme.font_family}; padding: 2px; }}"
            f"QPushButton:hover {{ color: {theme.slate_900}; }}"
        )
        ignore.clicked.connect(partial(self._ignore, on_ignore, fault.key))
        layout.addWidget(ignore, 0, Qt.AlignmentFlag.AlignTop)

    @staticmethod
    def _ignore(on_ignore: Callable[[str], None], key: str, _checked: bool = False) -> None:
        on_ignore(key)


def _message_card(text: str, text_color: str, tint: str) -> QFrame:
    card, column = _card(tint)
    column.addWidget(panel_label(text, text_color, 13, bold=True))
    return card


def _card(tint: str | None) -> tuple[QFrame, QVBoxLayout]:
    """Cadre arrondi, teinté de `tint` ou neutre."""
    theme = theme_manager.current
    background, border = theme.bg_card, theme.border_card
    if tint is not None:
        background, border = _faded(tint, _SURFACE_ALPHA), _faded(tint, _BORDER_ALPHA)
    card = QFrame()
    card.setObjectName("card")
    card.setStyleSheet(
        f"#card {{ background: {background}; border: 1px solid {border};"
        f" border-radius: {_CARD_RADIUS_PX}px; }}"
    )
    column = QVBoxLayout(card)
    column.setContentsMargins(*[_CARD_PADDING_PX] * 4)
    column.setSpacing(_FAULT_SPACING_PX)
    return card, column


def _faded(color: str, alpha: float) -> str:
    base = QColor(color)
    return f"rgba({base.red()}, {base.green()}, {base.blue()}, {alpha})"


def _column(widget: QWidget) -> QVBoxLayout:
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(_SPACING_PX)
    return layout
