"""Tests de `shared/launcher/widgets.py` — widgets génériques réutilisables."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from shared.launcher.widgets import HourlyBars, build_settings_row, make_label
from shared.ui_theme.theme import LIGHT

# 3 barres, écart de 8px (`HourlyBars._BAR_GAP_PX`) : largeur choisie pour
# obtenir une largeur de barre ronde (70px) et des calculs simples à vérifier.
# (226 - 2*8) / 3 == 70.
_WIDTH = 226


def _three_bars() -> HourlyBars:
    bars = HourlyBars([(0.5, "#000000"), (0.5, "#000000"), (0.5, "#000000")])
    bars.resize(_WIDTH, 96)
    return bars


def test_bar_index_at_center_of_first_bar(qt_app: QApplication) -> None:
    del qt_app
    assert _three_bars()._bar_index_at(35) == 0


def test_bar_index_at_center_of_last_bar(qt_app: QApplication) -> None:
    del qt_app
    assert _three_bars()._bar_index_at(191) == 2


def test_bar_index_at_bar_edges_is_still_the_bar(qt_app: QApplication) -> None:
    del qt_app
    bars = _three_bars()
    assert bars._bar_index_at(0) == 0
    assert bars._bar_index_at(70) == 0
    assert bars._bar_index_at(78) == 1


def test_bar_index_at_gap_between_bars_is_none(qt_app: QApplication) -> None:
    del qt_app
    assert _three_bars()._bar_index_at(74) is None


def test_bar_index_at_outside_the_widget_is_none(qt_app: QApplication) -> None:
    del qt_app
    bars = _three_bars()
    assert bars._bar_index_at(-5) is None
    assert bars._bar_index_at(1000) is None


def test_bar_index_at_with_no_bars_is_always_none(qt_app: QApplication) -> None:
    del qt_app
    empty = HourlyBars([])
    empty.resize(_WIDTH, 96)
    assert empty._bar_index_at(10) is None


def test_a_label_never_interprets_html(qt_app: QApplication) -> None:
    """Un titre de page web s'affiche tel quel, même s'il contient des balises."""
    del qt_app
    label = make_label("<img src='http://exemple.test/x.png'>", color="#000000", size=13)
    assert label.textFormat() is Qt.TextFormat.PlainText


def test_a_settings_row_without_description_has_no_empty_line(qt_app: QApplication) -> None:
    del qt_app
    row = build_settings_row(LIGHT, "discord", "", QWidget())
    assert [label.text() for label in row.findChildren(QLabel)] == ["discord"]
