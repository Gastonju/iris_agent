"""Rangée qui passe sur plusieurs lignes : rien n'est jamais coupé quand la fenêtre rétrécit."""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from PySide6.QtWidgets import QWidget

from shared.launcher.fit_row import FitRow

_GAP = 10

pytestmark = pytest.mark.usefixtures("qt_app")


def _placed(
    width: int,
    least: Sequence[int],
    stretches: Sequence[int] = (),
    height: int = 0,
    line_gap: int | None = None,
) -> list[tuple[int, int, int, int]]:
    """Place de chaque élément : à gauche, en haut, sa largeur et sa hauteur."""
    line = QWidget()
    row = FitRow(_GAP, stretches, line_gap)
    line.setLayout(row)
    items = [QWidget() for _ in least]
    for rank, (item, smallest) in enumerate(zip(items, least, strict=True), start=1):
        item.setMinimumSize(smallest, 10 * rank)
        row.addWidget(item)
    line.resize(width, height or row.heightForWidth(width))
    row.activate()
    places = [item.geometry() for item in items]
    return [(place.x(), place.y(), place.width(), place.height()) for place in places]


def test_side_by_side_when_there_is_room() -> None:
    assert _placed(210, (50, 50)) == [(0, 0, 100, 20), (110, 0, 100, 20)]


def test_widths_follow_what_was_asked() -> None:
    assert [place[2] for place in _placed(410, (50, 50), (3, 1))] == [300, 100]


def test_an_element_never_gets_less_than_it_needs() -> None:
    assert [place[2] for place in _placed(210, (50, 150))] == [50, 150]


def test_without_a_stretch_an_element_keeps_its_smallest_width() -> None:
    assert [place[2] for place in _placed(310, (50, 80), (1, 0))] == [220, 80]


def test_four_go_two_by_two_then_one_under_the_other() -> None:
    two_by_two = _placed(210, (60, 60, 60, 60))
    assert [place[:2] for place in two_by_two] == [(0, 0), (110, 0), (0, 30), (110, 30)]
    alone = _placed(100, (60, 60, 60, 60))
    assert [place[0] for place in alone] == [0, 0, 0, 0]
    assert [place[2] for place in alone] == [100, 100, 100, 100]


def test_nothing_overlaps_nor_leaves_the_row() -> None:
    for width in range(150, 900, 7):
        places = _placed(width, (120, 150, 90, 60, 140), (2, 1, 1, 3, 1))
        for rank, (left, top, wide, high) in enumerate(places):
            assert left >= 0 and left + wide <= width
            for other_left, other_top, _wide, _high in places[rank + 1 :]:
                assert other_top >= top + high or other_left >= left + wide


def test_the_last_line_takes_the_height_that_is_left() -> None:
    places = _placed(100, (60, 60), height=200)
    assert places[0][3] == 10
    assert places[1][1] + places[1][3] == 200


def test_lines_can_be_closer_than_elements() -> None:
    places = _placed(100, (60, 60), line_gap=0)
    assert [place[1] for place in places] == [0, 10]


def test_an_empty_row_takes_no_room() -> None:
    row = FitRow(_GAP)
    assert (row.count(), row.heightForWidth(100), row.itemAt(0), row.takeAt(0)) == (
        0,
        0,
        None,
        None,
    )
