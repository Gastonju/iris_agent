"""Tests de `shared/launcher/widgets.py` — widgets génériques réutilisables."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QVBoxLayout, QWidget

from shared.launcher.widgets import (
    FramelessWindowBody,
    HourlyBars,
    build_settings_row,
    make_label,
    scroll_to,
)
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


def test_the_resize_cursor_stays_on_the_window_edge(qt_app: QApplication) -> None:
    """La double flèche du bord restait sur la barre de défilement, puis dans la page."""
    del qt_app
    body = FramelessWindowBody(bg="#ffffff", border="#ffffff")
    page = QScrollArea()
    page.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    body.content_layout.addWidget(page)
    body.resize(400, 300)
    body.show()
    window = body.windowHandle()
    scroll_bar = page.verticalScrollBar()
    on_scroll_bar = scroll_bar.mapTo(body, scroll_bar.rect().center())

    def cursor_at(point: QPoint) -> Qt.CursorShape:
        QTest.mouseMove(window, point)
        return window.cursor().shape()

    # Deux fois : la première fait entrer la souris, la seconde la fait bouger sur le bord.
    cursor_at(QPoint(397, 150))
    assert cursor_at(QPoint(397, 151)) == Qt.CursorShape.SizeHorCursor
    assert cursor_at(on_scroll_bar) == Qt.CursorShape.ArrowCursor
    assert cursor_at(QPoint(200, 150)) == Qt.CursorShape.ArrowCursor
    body.close()


def test_a_page_scrolls_at_once_to_what_was_just_pushed_down(qt_app: QApplication) -> None:
    """Rangé à plusieurs étages : Qt ne remonte que d'un étage par tour de boucle."""
    floors = [QWidget()]
    for _ in range(6):
        floors.append(QWidget())
        QVBoxLayout(floors[-2]).addWidget(floors[-1])
    above, wanted = QWidget(), QWidget()
    column = QVBoxLayout(floors[-1])
    for part in (above, wanted):
        part.setFixedHeight(20)
        column.addWidget(part)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(floors[0])
    area.resize(300, 300)
    area.show()
    qt_app.processEvents()
    above.setFixedHeight(900)
    scroll_to(wanted)
    # Sinon il n'est poussé hors de l'écran qu'après tous les étages.
    for _ in range(2 * len(floors)):
        qt_app.processEvents()
    top = wanted.mapTo(area.viewport(), QPoint()).y()
    area.close()
    assert 0 <= top <= area.viewport().height() - wanted.height()
