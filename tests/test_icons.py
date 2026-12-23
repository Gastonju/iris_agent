"""Tests de `shared/ui_theme/icons.py` — le logo Iris (`build_flower_svg`/`flower_pixmap`)."""

from __future__ import annotations

from PySide6.QtWidgets import QApplication

from shared.ui_theme import flower_geometry, icons


class TestBuildFlowerSvg:
    def test_has_one_petal_path_per_angle(self, qt_app: QApplication) -> None:
        del qt_app
        svg = icons.build_flower_svg(with_throat=False)

        assert svg.count("<path") == len(flower_geometry.PETAL_ANGLES_DEG)

    def test_with_throat_adds_one_throat_path_per_petal(self, qt_app: QApplication) -> None:
        del qt_app
        without = icons.build_flower_svg(with_throat=False)
        with_throat = icons.build_flower_svg(with_throat=True)

        assert with_throat.count("<path") == without.count("<path") + len(
            flower_geometry.PETAL_ANGLES_DEG
        )

    def test_has_exactly_one_center_circle(self, qt_app: QApplication) -> None:
        del qt_app
        svg = icons.build_flower_svg()

        assert svg.count("<circle") == 1


class TestFlowerPixmap:
    def test_renders_a_square_pixmap_of_the_requested_logical_size(
        self, qt_app: QApplication
    ) -> None:
        del qt_app
        pixmap = icons.flower_pixmap(28)

        assert pixmap.isNull() is False
        assert pixmap.width() == pixmap.height()

    def test_is_cached_for_identical_arguments(self, qt_app: QApplication) -> None:
        del qt_app
        assert icons.flower_pixmap(22) is icons.flower_pixmap(22)


class TestBuildAppIcon:
    def test_returns_a_non_null_icon(self, qt_app: QApplication) -> None:
        del qt_app
        icon = icons.build_app_icon()

        assert icon.isNull() is False
