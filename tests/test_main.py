"""Tests des helpers de présentation de `main.py` (racine de composition)."""

from __future__ import annotations

from datetime import date, datetime

from main import _app_slots, _day_bars, _event_rows
from modules.focus_guard.entities.activity_summary import AppTime, DailyTotal
from modules.focus_guard.entities.event_log import EventKind, EventLogEntry


def test_app_slots_does_not_pad_with_empty_entries_below_three_apps() -> None:
    """Une seule app suivie -> 1 seul emplacement, pas 3 dont 2 vides sans nom."""
    slots = _app_slots((AppTime(label="Instagram", seconds=120),))

    assert slots == (("Instagram", "2 min", 1.0),)


def test_app_slots_returns_empty_tuple_when_no_apps_tracked() -> None:
    assert _app_slots(()) == ()


def test_app_slots_caps_at_three_most_time_consuming_apps() -> None:
    apps = (
        AppTime(label="Instagram", seconds=600),
        AppTime(label="YouTube", seconds=300),
        AppTime(label="Reddit", seconds=150),
        AppTime(label="Netflix", seconds=60),
    )
    slots = _app_slots(apps)

    assert len(slots) == 3
    assert [name for name, _, _ in slots] == ["Instagram", "YouTube", "Reddit"]


def test_event_rows_formats_time_kind_and_label() -> None:
    events = (
        EventLogEntry(
            moment=datetime(2026, 10, 15, 14, 32),
            kind=EventKind.ALERT_SENT,
            label="Instagram",
        ),
    )

    rows = _event_rows(events)

    assert rows == (("14:32", "alert_sent", "Instagram"),)


def test_event_rows_returns_empty_tuple_when_no_events() -> None:
    assert _event_rows(()) == ()


def test_day_bars_marks_empty_days_with_the_empty_kind() -> None:
    totals = (DailyTotal(day=date(2026, 12, 1), productive_seconds=0, distracting_seconds=0),)

    bars = _day_bars(totals)

    assert bars == ((date(2026, 12, 1), 0.12, "empty", "0 min"),)


def test_day_bars_marks_distracted_days_when_distraction_dominates() -> None:
    totals = (DailyTotal(day=date(2026, 12, 1), productive_seconds=60, distracting_seconds=3600),)

    bars = _day_bars(totals)

    assert bars[0][2] == "distracted"


def test_day_bars_marks_high_productive_days() -> None:
    totals = (
        DailyTotal(day=date(2026, 12, 1), productive_seconds=8 * 3600, distracting_seconds=0),
    )

    bars = _day_bars(totals)

    assert bars[0][2] == "high"
    assert bars[0][1] == 1.0
