"""Tests de `shared/ui_theme/flower_geometry.py` (logique pure, sans Qt)."""

from __future__ import annotations

import math

import pytest

from shared.ui_theme import flower_geometry


class TestCurvesToSvgPath:
    def test_starts_with_a_move_to_the_first_curve_s_start(self) -> None:
        path = flower_geometry.curves_to_svg_path(flower_geometry.PETAL_CURVES)

        assert path.startswith("M50 57")

    def test_has_one_cubic_segment_per_curve(self) -> None:
        path = flower_geometry.curves_to_svg_path(flower_geometry.PETAL_CURVES)

        assert path.count(" C") == len(flower_geometry.PETAL_CURVES)

    def test_ends_with_a_closing_z(self) -> None:
        path = flower_geometry.curves_to_svg_path(flower_geometry.THROAT_CURVES)

        assert path.endswith(" Z")


class TestSampleCurve:
    def test_returns_the_requested_number_of_points(self) -> None:
        points = flower_geometry.sample_curve(flower_geometry.PETAL_CURVES[0], steps=10)

        assert len(points) == 10

    def test_last_point_is_the_curve_s_end(self) -> None:
        curve = flower_geometry.PETAL_CURVES[0]

        points = flower_geometry.sample_curve(curve)

        assert points[-1] == pytest.approx(curve[3])

    def test_excludes_the_curve_s_start(self) -> None:
        curve = flower_geometry.PETAL_CURVES[0]

        points = flower_geometry.sample_curve(curve)

        assert curve[0] not in points


class TestRotatePoint:
    def test_a_full_turn_returns_the_same_point(self) -> None:
        point = (70.0, 30.0)

        rotated = flower_geometry.rotate_point(point, 360.0)

        assert rotated == pytest.approx(point)

    def test_rotating_by_zero_degrees_is_a_no_op(self) -> None:
        point = (12.0, 84.0)

        assert flower_geometry.rotate_point(point, 0.0) == pytest.approx(point)

    def test_a_half_turn_mirrors_the_point_through_the_center(self) -> None:
        center = (50.0, 57.0)
        point = (70.0, 57.0)

        rotated = flower_geometry.rotate_point(point, 180.0, center)

        assert rotated == pytest.approx((30.0, 57.0))

    def test_a_quarter_turn_matches_manual_trigonometry(self) -> None:
        center = (0.0, 0.0)
        point = (10.0, 0.0)

        rotated = flower_geometry.rotate_point(point, 90.0, center)

        assert rotated == pytest.approx(
            (10.0 * math.cos(math.pi / 2), 10.0 * math.sin(math.pi / 2))
        )


class TestPetalColors:
    def test_has_one_color_per_angle(self) -> None:
        assert len(flower_geometry.PETAL_COLORS) == len(flower_geometry.PETAL_ANGLES_DEG)

    def test_colors_are_distinct(self) -> None:
        assert len(set(flower_geometry.PETAL_COLORS)) == len(flower_geometry.PETAL_COLORS)
