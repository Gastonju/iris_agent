"""Dessins des tableaux de bord : ce qu'ils montrent, lu dans leurs pixels."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from modules.portfolio.use_cases import measure_risk
from shared.launcher import ideas_page, risk_cards
from shared.launcher.charts import (
    Bar,
    Column,
    Columns,
    Donut,
    Level,
    LineChart,
    Marks,
    Part,
    RangeBar,
    Series,
    Sparkline,
    ZoneBar,
    scale_step,
)
from shared.launcher.dashboard import (
    Figure,
    RankedBar,
    make_change,
    make_figure_card,
    make_more_button,
    make_ranked_bars,
)
from shared.ui_theme.theme import THEMES

_THEME = THEMES["light"]
_FIRST, _SECOND = _THEME.chart[0], _THEME.chart[1]
_WIDE = 200
_DAYS = [date(2026, 1, 1) + timedelta(days=rank) for rank in range(5)]

pytestmark = pytest.mark.usefixtures("qt_app")


def _drawn(widget: QWidget, width: int = _WIDE) -> QImage:
    widget.setStyleSheet(f"background-color: {_THEME.bg_card};")
    widget.resize(width, widget.height())
    image = widget.grab().toImage()
    image.setDevicePixelRatio(1)
    return image


def _columns_of(image: QImage, color: str, y: int | None = None) -> list[int]:
    """Colonnes de pixels où cette couleur est posée, sur une ligne ou sur toutes."""
    wanted = QColor(color).rgb()
    rows = range(image.height()) if y is None else (y,)
    return [x for x in range(image.width()) if any(image.pixel(x, row) == wanted for row in rows)]


def _rows_of(image: QImage, color: str, x: int) -> list[int]:
    wanted = QColor(color).rgb()
    return [y for y in range(image.height()) if image.pixel(x, y) == wanted]


def _point_at(widget: QWidget, x: float, y: float) -> None:
    place = QPointF(x, y)
    none = Qt.MouseButton.NoButton
    widget.mouseMoveEvent(
        QMouseEvent(QEvent.Type.MouseMove, place, place, none, none, Qt.KeyboardModifier.NoModifier)
    )


# ─── Courbes ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("low", "high", "step"),
    [(0, 100, 50), (0, 4, 1), (-0.12, 0.31, 0.2), (98, 104, 2), (0, 0.08, 0.02), (7, 7, 0.005)],
)
def test_steps_are_round_and_few(low: float, high: float, step: float) -> None:
    assert scale_step(low, high) == pytest.approx(step)


def _chart(*lines: Sequence[float]) -> LineChart:
    series = [
        Series(f"Courbe {rank}", values, _THEME.chart[rank]) for rank, values in enumerate(lines)
    ]
    return LineChart(_THEME, _DAYS, series, str, lambda rank: f"jour {rank}")


def test_a_curve_goes_up_when_its_values_do() -> None:
    chart = _chart([0, 1, 2, 3, 4], [4, 3, 2, 1, 0])
    image = _drawn(chart, 400)
    seen = _columns_of(image, _FIRST)
    start, end = seen[2], seen[-3]
    assert min(_rows_of(image, _FIRST, start)) > max(_rows_of(image, _FIRST, end))
    assert min(_rows_of(image, _SECOND, end)) > max(_rows_of(image, _SECOND, start))


def test_the_scale_holds_every_value() -> None:
    chart = _chart([-3.0, 1, 2, 11, 4], [0, 0, 0, 0, 12.5])
    assert chart._marks[0] <= -3 and chart._marks[-1] >= 12.5
    assert len(chart._marks) <= 6


@pytest.mark.parametrize(("lowest", "start"), [(50.0, 0.0), (80.0, 80.0)])
def test_a_filled_curve_that_halves_is_measured_from_zero(lowest: float, start: float) -> None:
    series = [Series("a", (100.0, 90.0, lowest, 90.0, 100.0), _FIRST, is_filled=True)]
    chart = LineChart(_THEME, _DAYS, series, str, str)
    assert chart._marks[0] == start


def test_a_flat_curve_is_drawn_all_the_same() -> None:
    assert _columns_of(_drawn(_chart([100.0] * 5), 400), _FIRST)


def test_the_mouse_picks_the_nearest_day_and_leaving_goes_back_to_the_last() -> None:
    chart = _chart([0, 1, 2, 3, 4])
    _drawn(chart, 400)
    assert chart.accessibleName() == "jour 4"
    left, right = chart._at(0, 0).x(), chart._at(4, 0).x()
    for x, expected in ((-50, 0), (left + (right - left) * 0.52, 2), (right + 50, 4)):
        _point_at(chart, x, 20)
        assert chart._pointed == expected
    chart.leaveEvent(QEvent(QEvent.Type.Leave))
    assert chart._pointed is None


def test_a_small_curve_that_does_not_move_stays_in_the_middle() -> None:
    image = _drawn(Sparkline(_THEME, [5, 5, 5], "stable", _FIRST))
    rows = _rows_of(image, _FIRST, _WIDE // 2)
    assert rows and abs(rows[0] - image.height() / 2) < 4


@pytest.mark.parametrize(
    ("values", "from_zero", "level"),
    [
        ([50, 100], False, 0.0),
        # La moitié de l'autre, et cela se voit. Il reste un peu de place tout en haut.
        ([50, 100], True, 0.4),
        ([100, 100], True, 0.8),
        ([-100, 100], True, 0.0),
        ([0, 0], True, 0.0),
    ],
)
def test_a_small_curve_starts_from_its_lowest_value_or_from_zero(
    values: list[float], from_zero: bool, level: float
) -> None:
    image = _drawn(Sparkline(_THEME, values, "", _FIRST, from_zero=from_zero))
    rows = _rows_of(image, _FIRST, 3)
    assert 1 - rows[0] / image.height() == pytest.approx(level, abs=0.12)


def test_an_incomplete_value_is_dashed_in_a_small_curve() -> None:
    whole, cut = (
        _drawn(Sparkline(_THEME, [5, 5, 5, 5, 5], "", _FIRST, partial=ranks))
        for ranks in ((), (4,))
    )
    middle = _rows_of(whole, _FIRST, 10)[0]
    line, dashes = (set(_columns_of(image, _FIRST, middle)) for image in (whole, cut))
    # Jusqu'à l'avant-dernière valeur, rien ne change. Ensuite, la ligne a des trous.
    last = set(range(_WIDE * 3 // 4 + 2, _WIDE - 2))
    assert last < line and line - last == dashes - last
    assert 0 < len(last & dashes) < len(last) * 0.9


# ─── Anneau ───────────────────────────────────────────────────────────────────


def _donut() -> Donut:
    parts = [Part("France", 0.5, "50 %", _FIRST), Part("Japon", 0.25, "25 %", _SECOND)]
    return Donut(_THEME, parts, "2", "pays", size=100)


@pytest.mark.parametrize(
    ("x", "y", "part"),
    [(95, 50, 0), (40, 94, 1), (5, 60, 1), (5, 40, None), (50, 50, None), (1, 1, None)],
    ids=("droite", "bas", "gauche", "part inconnue", "trou", "coin"),
)
def test_each_part_of_a_ring_is_where_the_mouse_finds_it(x: int, y: int, part: int | None) -> None:
    donut = _donut()
    assert donut.part_at(x, y) == part
    # La couleur dessinée et la part trouvée ne se contredisent pas.
    colors = {0: _FIRST, 1: _SECOND}
    if part is not None:
        assert _drawn(donut, 100).pixel(x, y) == QColor(colors[part]).rgb()


def test_what_is_missing_to_a_ring_stays_grey() -> None:
    donut = _donut()
    assert donut.accessibleName() == "France 50 %, Japon 25 %"
    assert _drawn(donut, 100).pixel(8, 35) == QColor(_THEME.track_bg).rgb()


def test_the_part_under_the_mouse_stands_out() -> None:
    donut = _donut()
    _point_at(donut, 95, 50)
    image = _drawn(donut, 100)
    assert image.pixel(95, 50) == QColor(_FIRST).rgb()
    assert image.pixel(40, 94) != QColor(_SECOND).rgb()
    donut.leaveEvent(QEvent(QEvent.Type.Leave))
    assert _drawn(donut, 100).pixel(40, 94) == QColor(_SECOND).rgb()


# ─── Barres ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("value", "filled"), [(10, 1.0), (5, 0.5), (1, 0.1), (25, 1.0)])
def test_a_bar_is_as_long_as_its_value(value: float, filled: float) -> None:
    seen = _columns_of(_drawn(Bar(_THEME, value, 10, _FIRST)), _FIRST)
    assert seen[-1] - seen[0] + 1 == pytest.approx(_WIDE * filled, abs=3)


@pytest.mark.parametrize("largest", [10, 0])
def test_nothing_is_drawn_for_nothing(largest: float) -> None:
    assert not _columns_of(_drawn(Bar(_THEME, 0, largest, _FIRST)), _FIRST)


@pytest.mark.parametrize("is_signed", [False, True])
def test_the_track_goes_as_far_as_a_full_bar(is_signed: bool) -> None:
    """Sans elle, rien ne dit ce que vaudrait une barre pleine."""
    shown, hidden = (
        _columns_of(
            _drawn(Bar(_THEME, 2, 10, _FIRST, is_signed=is_signed, has_track=has_track)),
            _THEME.track_bg,
        )
        for has_track in (True, False)
    )
    assert hidden == []
    # Une barre pleine d'un seul côté couvre le début de la sienne.
    assert (shown[0] <= 3) is is_signed and shown[-1] >= _WIDE - 4


def test_a_loss_goes_left_and_a_gain_goes_right() -> None:
    lost, won = (
        _columns_of(_drawn(Bar(_THEME, value, 10, _FIRST, is_signed=True)), _FIRST)
        for value in (-5, 5)
    )
    assert max(lost) <= _WIDE / 2 <= min(won) + 1
    assert len(lost) == pytest.approx(_WIDE / 4, abs=3) == len(won)


@pytest.mark.parametrize(("first", "share"), [(5.0, 0.5), (0.0, 0.0), (10.0, 1.0)])
def test_a_bar_in_two_colours_says_where_the_first_ends(first: float, share: float) -> None:
    image = _drawn(Bar(_THEME, 10, 10, _FIRST, first=first))
    owned, through = (_columns_of(image, color, y=4) for color in (_FIRST, _SECOND))
    assert len(owned) == pytest.approx(_WIDE * share, abs=3)
    assert len(through) == pytest.approx(_WIDE * (1 - share), abs=5)


def test_the_mark_of_a_bar_is_where_the_other_value_is() -> None:
    image = _drawn(Bar(_THEME, 2, 10, _FIRST, mark=8))
    seen = _columns_of(image, _THEME.slate_700)
    assert sum(seen) / len(seen) == pytest.approx(_WIDE * 0.8, abs=3)


# ─── Repères ──────────────────────────────────────────────────────────────────


def _zones(limits: tuple[float, float]) -> list[int]:
    """Milieu de chaque zone, dans l'ordre vert, orange, rouge."""
    image = _drawn(ZoneBar(_THEME, 0, limits, 5, "mesure"))
    colors = (_THEME.green, _THEME.amber, _THEME.red)
    found = [_columns_of(image, color, y=9) for color in colors]
    return [seen[len(seen) // 2] for seen in found]


def test_a_zone_that_cannot_be_reached_is_not_drawn() -> None:
    image = _drawn(ZoneBar(_THEME, 1.0, (3.0, 0.0), 6.0, ""))
    assert not _columns_of(image, _THEME.red)
    assert _columns_of(image, _THEME.amber) and _columns_of(image, _THEME.green)


def test_the_red_zone_is_on_the_side_that_is_bad() -> None:
    green, amber, red = _zones((2, 3))
    assert green < amber < red
    green, amber, red = _zones((3, 2))
    assert red < amber < green


@pytest.mark.parametrize(("value", "share"), [(0, 0.0), (2.5, 0.5), (5, 1.0), (50, 1.0)])
def test_the_mark_of_a_scale_never_leaves_it(value: float, share: float) -> None:
    seen = _columns_of(_drawn(ZoneBar(_THEME, value, (2, 3), 5, "mesure")), _THEME.slate_900)
    assert sum(seen) / len(seen) == pytest.approx(7 + (_WIDE - 14) * share, abs=1.5)


def test_a_range_shows_its_value_and_what_to_compare_it_with() -> None:
    image = _drawn(RangeBar(_THEME, (0, 10), (2, 8), 4, 9, "fourchette"))
    value, reference = (_columns_of(image, color) for color in (_FIRST, _THEME.slate_500))
    assert sum(value) / len(value) == pytest.approx(7 + 0.4 * (_WIDE - 14), abs=1.5)
    assert sum(reference) / len(reference) == pytest.approx(7 + 0.9 * (_WIDE - 14), abs=1.5)


def test_marks_start_at_zero_and_leave_out_what_is_unknown() -> None:
    image = _drawn(Marks(_THEME, 10, 5, None, "dix, cinq d'habitude"))
    value, usual = (_columns_of(image, color) for color in (_FIRST, _THEME.slate_500))
    assert sum(value) / len(value) > _WIDE - 12
    assert sum(usual) / len(usual) == pytest.approx(_WIDE / 2, abs=2)
    assert not _columns_of(image, _SECOND)
    assert _columns_of(_drawn(Marks(_THEME, 0, None, 0, "zéro")), _FIRST)


# ─── Barres debout ────────────────────────────────────────────────────────────


def _tall(image: QImage, rank: int, count: int, color: str = _FIRST) -> list[int]:
    return _rows_of(image, color, round(image.width() * (rank + 0.5) / count))


def test_columns_are_as_tall_as_their_values() -> None:
    columns = [Column("a", 10, "10", _FIRST), Column("b", 5, "5", _FIRST)]
    image = _drawn(Columns(_THEME, columns))
    high, half = (len(_tall(image, rank, 2)) for rank in (0, 1))
    assert half == pytest.approx(high / 2, abs=2)


def test_an_unknown_value_draws_no_column_but_keeps_its_name() -> None:
    columns = [Column("2025", None, "–", _FIRST), Column("2026", 5, "5", _FIRST)]
    drawn = Columns(_THEME, columns)
    assert not _tall(_drawn(drawn), 0, 2)
    assert drawn.accessibleName() == "2025 –, 2026 5"


def test_an_incomplete_value_is_an_outline() -> None:
    columns = [Column("a", 10, "10", _FIRST), Column("b", 10, "10", _FIRST, is_partial=True)]
    image = _drawn(Columns(_THEME, columns))
    whole, outline = _tall(image, 0, 2), _tall(image, 1, 2)
    # Aussi haute que l'autre, mais à peine teintée à l'intérieur.
    assert outline[0] == pytest.approx(whole[0], abs=2)
    assert len(outline) <= 6 < len(whole)
    paper, inside = QColor(_THEME.bg_card).rgb(), image.pixel(_WIDE * 3 // 4, whole[0] + 40)
    assert inside not in (paper, QColor(_FIRST).rgb())


def test_two_bars_side_by_side_share_their_scale() -> None:
    columns = [Column("a", 10, "+5", _FIRST, beside=(5, _SECOND)), Column("b", 4, "4", _FIRST)]
    image = _drawn(Columns(_THEME, columns))
    first, second = _columns_of(image, _FIRST), _columns_of(image, _SECOND)
    pair = [x for x in first if x < _WIDE // 2]
    assert pair[-1] < second[0] and second[-1] < _WIDE // 2
    tall, short = (
        len(_rows_of(image, color, xs[len(xs) // 2]))
        for color, xs in ((_FIRST, pair), (_SECOND, second))
    )
    assert short == pytest.approx(tall / 2, abs=2)


def test_the_line_never_strikes_an_amount_through() -> None:
    column = Column("a", 90, "90", _FIRST)
    alone = _drawn(Columns(_THEME, [column], highest=100), _WIDE - 10)
    # Une ligne sans nom garde dix pixels à droite : le montant est à la même place.
    crossed = _drawn(Columns(_THEME, [column], highest=100, level=Level(100, "")))
    middle, tall = (_WIDE - 10) // 2, 30
    amount = QRect(middle - 9, 0, 18, tall)
    assert crossed.copy(amount) == alone.copy(amount)
    aside = QRect(0, 0, middle - 20, tall)
    assert crossed.copy(aside) != alone.copy(aside)


def test_a_click_gives_the_rank_of_the_column(qt_app: QApplication) -> None:
    del qt_app
    chosen: list[int] = []
    columns = [Column(name, 1, "1", _FIRST, detail=f"mois {name}") for name in "abc"]
    drawn = Columns(_THEME, columns, chosen=1, on_choose=chosen.append)
    assert drawn.accessibleName() == "mois a, mois b, mois c"
    _drawn(drawn)
    for share in (0.1, 0.5, 0.9):
        place = QPoint(round(drawn.width() * share), 5)
        QTest.mouseClick(drawn, Qt.MouseButton.LeftButton, pos=place)
    QTest.mouseClick(drawn, Qt.MouseButton.RightButton)
    assert chosen == [0, 1, 2]


def test_a_loss_hangs_below_zero() -> None:
    columns = [Column("a", 10, "10", _FIRST), Column("b", -10, "−10", _SECOND)]
    image = _drawn(Columns(_THEME, columns))
    above, below = _tall(image, 0, 2), _tall(image, 1, 2, _SECOND)
    assert max(above) <= min(below) + 1
    assert len(above) == pytest.approx(len(below), abs=2)


def test_two_charts_to_compare_share_their_zero() -> None:
    column = [Column("a", 5, "5", _FIRST)]
    alone, compared = (
        _tall(_drawn(Columns(_THEME, column, highest=5, lowest=low)), 0, 1) for low in (0.0, -5.0)
    )
    # La place d'une barre vers le bas est gardée, même quand ce graphique n'en a pas.
    assert max(compared) < max(alone)


def test_two_charts_to_compare_share_their_height() -> None:
    alone, compared = (
        _tall(_drawn(Columns(_THEME, [Column("a", 5, "5", _FIRST)], highest=high)), 0, 1)
        for high in (0.0, 10.0)
    )
    assert len(compared) == pytest.approx(len(alone) / 2, abs=2)


def test_the_level_crosses_at_its_value_and_no_column_hides_its_name() -> None:
    columns = [Column("a", 10, "10", _FIRST), Column("b", 5, "5", _FIRST)]
    image = _drawn(Columns(_THEME, columns, level=Level(5, "seuil")), 300)
    seen = _columns_of(image, _FIRST)
    # Au bord gauche, rien d'autre que la ligne, puis le zéro.
    paper = QColor(_THEME.bg_card).rgb()
    lines = [y for y in range(image.height()) if image.pixel(1, y) != paper]
    half = _rows_of(image, _FIRST, seen[-1] - 8)
    assert lines and min(half) == pytest.approx(lines[0], abs=2)
    # Le nom de la ligne garde sa place à droite des barres.
    assert seen[-1] < 300 - 30


# ─── Cartes ───────────────────────────────────────────────────────────────────


def test_the_explanation_of_a_figure_opens_with_a_click() -> None:
    card = make_figure_card(_THEME, Figure("Valeur", "12 €", info="Aux derniers cours."))
    (button,) = card.findChildren(QPushButton)
    (text,) = (label for label in card.findChildren(QLabel) if label.text() == button.toolTip())
    assert button.accessibleDescription() == "Aux derniers cours." and text.isHidden()
    button.click()
    assert not text.isHidden()
    button.click()
    assert text.isHidden()


@pytest.mark.parametrize(
    ("move", "text", "color"),
    [(0.1, "▲ 10 %", "green_dark"), (-0.1, "▼ 10 %", "red"), (0.0, "10 %", "slate_600")],
)
def test_a_change_is_told_by_its_arrow_as_well_as_its_colour(
    move: float, text: str, color: str
) -> None:
    label = make_change(_THEME, "10 %", move)
    assert label.text() == text and getattr(_THEME, color) in label.styleSheet()


def test_the_largest_of_a_list_fills_its_bar_even_when_it_is_only_a_mark() -> None:
    bars = [RankedBar("a", 0.2, "20 %", mark=0.4), RankedBar("b", 0.1, "10 %")]
    shares = [bar._share for bar in make_ranked_bars(_THEME, bars).findChildren(Bar)]
    assert shares == pytest.approx([0.5, 0.25])
    assert make_ranked_bars(_THEME, []).findChildren(Bar) == []


@pytest.mark.parametrize("is_signed", [False, True])
def test_a_list_shows_the_track_only_when_a_full_bar_means_something(is_signed: bool) -> None:
    bars = [RankedBar("a", 0.2, "20 %")]
    for largest, has_track in ((0.0, False), (0.5, True)):
        (drawn,) = make_ranked_bars(
            _THEME, bars, is_signed=is_signed, largest=largest
        ).findChildren(Bar)
        assert drawn._has_track is has_track


def test_a_loss_has_its_own_colour_in_a_list_that_goes_both_ways() -> None:
    bars = [RankedBar("a", 0.2, "+20 %"), RankedBar("b", -0.1, "−10 %")]
    drawn = make_ranked_bars(_THEME, bars, is_signed=True).findChildren(Bar)
    assert [bar._color for bar in drawn] == [_FIRST, _THEME.chart[3]]


def test_the_button_that_opens_more_says_what_it_opens() -> None:
    button = make_more_button(_THEME, "Tes idées")
    assert button.accessibleName() == "Tout voir : Tes idées"


def test_the_scales_of_the_risk_are_those_of_its_lights() -> None:
    """Un repère dans le vert avec un voyant orange se contredirait."""
    assert (measure_risk.CROWDED_LINE, measure_risk.TOO_CROWDED_LINE) == risk_cards.CROWDED
    assert (measure_risk.FEW_BETS, measure_risk.TOO_FEW_BETS) == ideas_page.BETS
    assert (measure_risk.STRONG_MOVES, measure_risk.TOO_STRONG_MOVES) == risk_cards.MOVES


@pytest.mark.parametrize("name", sorted(THEMES))
def test_every_theme_has_enough_different_colours(qt_app: QApplication, name: str) -> None:
    del qt_app
    colors = THEMES[name].chart
    assert len(set(colors)) == len(colors) == len(_THEME.chart)
