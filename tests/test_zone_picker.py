"""Tests du voile qui laisse entourer une image à l'écran."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from modules.article_reader.zone_picker import ScreenVeil, ZonePicker

_LEFT, _RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton


class _Bench:
    def __init__(self, scale: int = 1) -> None:
        screen = QGuiApplication.primaryScreen()
        size = screen.geometry().size()
        photo = QPixmap(size * scale)
        photo.fill(QColor("white"))
        self.veil = ScreenVeil(screen, photo)
        self.images: list[QImage] = []
        self.cancelled = 0
        self.veil.picked.connect(self.images.append)
        self.veil.cancelled.connect(self._on_cancelled)
        self.veil.show()

    def _on_cancelled(self) -> None:
        self.cancelled += 1

    def circle(self, start: tuple[int, int], end: tuple[int, int]) -> None:
        QTest.mousePress(self.veil, _LEFT, pos=QPoint(*start))
        QTest.mouseMove(self.veil, QPoint(*end))
        QTest.mouseRelease(self.veil, _LEFT, pos=QPoint(*end))

    @property
    def sizes(self) -> list[tuple[int, int]]:
        return [(image.width(), image.height()) for image in self.images]


@pytest.fixture
def bench(qt_app: QApplication) -> Iterator[_Bench]:
    del qt_app
    made = _Bench()
    yield made
    made.veil.close()


def test_the_circled_zone_is_returned_whatever_the_direction(bench: _Bench) -> None:
    bench.circle((100, 100), (400, 300))
    bench.circle((400, 300), (100, 100))
    # À un point près : le bord de la zone est sous la souris.
    assert [(round(w, -1), round(h, -1)) for w, h in bench.sizes] == [(300, 200), (300, 200)]


def test_focus_guard_can_name_the_veil(bench: _Bench) -> None:
    assert bench.veil.windowTitle() == "Iris — Expliquer une image"


def test_a_simple_click_chooses_nothing(bench: _Bench) -> None:
    bench.circle((100, 100), (110, 300))
    QTest.mouseClick(bench.veil, _LEFT, pos=QPoint(50, 50))
    assert (bench.images, bench.cancelled) == ([], 0)
    bench.circle((100, 100), (200, 200))
    assert len(bench.images) == 1


def test_the_zone_never_leaves_the_screen(bench: _Bench) -> None:
    bench.circle((100, 100), (-300, -300))
    assert bench.sizes == [(100, 100)]


def test_a_zone_can_be_given_up(bench: _Bench) -> None:
    QTest.keyClick(bench.veil, Qt.Key.Key_A)
    assert bench.cancelled == 0
    QTest.keyClick(bench.veil, Qt.Key.Key_Escape)
    QTest.mouseClick(bench.veil, _RIGHT, pos=QPoint(50, 50))
    assert (bench.cancelled, bench.images) == (2, [])


def test_the_image_keeps_all_its_points_on_an_enlarged_screen(qt_app: QApplication) -> None:
    del qt_app
    bench = _Bench(scale=2)
    bench.circle((100, 100), (299, 199))
    bench.veil.close()
    assert bench.sizes == [(400, 200)]


def test_the_screen_is_photographed_once_iris_is_out_of_the_way(
    qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    del qt_app
    screen = QGuiApplication.primaryScreen()
    photo = QPixmap(screen.geometry().size())
    photo.fill(QColor("white"))
    monkeypatch.setattr(type(screen), "grabWindow", lambda *_: photo)
    picker = ZonePicker()
    images: list[QImage] = []
    picker.picked.connect(images.append)
    picker.start()
    assert picker.veils == []
    QTest.qWait(400)
    [veil] = picker.veils
    assert veil.isVisible()
    veil.picked.emit(QImage(50, 50, QImage.Format.Format_RGB32))
    # Le voile s'en va avant que l'IA ne réponde, et les photos avec lui.
    assert (len(images), picker.veils, veil.isVisible()) == (1, [], False)


def test_giving_up_removes_the_veil(qt_app: QApplication) -> None:
    del qt_app
    picker = ZonePicker()
    picker.start()
    picker.stop()
    QTest.qWait(400)
    assert picker.veils == []
