"""Tests des helpers de présentation de `main.py` (racine de composition)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import cast

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from main import (
    _EMPTY_BAR_HEIGHT,
    _app_slots,
    _apply_and_save,
    _bar_value,
    _connect_alert_popups,
    _connect_break_reminder_popup,
    _day_bars,
    _displayed_hours,
    _event_rows,
    _format_duration_label,
    _if_still_on_distraction,
    _restore_settings,
    _Toast,
)
from modules.focus_guard.background import run_in_thread
from modules.focus_guard.detector import DistractionAlert
from modules.focus_guard.entities.activity_summary import (
    AppTime,
    DailySummary,
    DailyTotal,
    HourBucket,
)
from modules.focus_guard.entities.event_log import EventKind, EventLogEntry
from modules.focus_guard.focus_guard import FocusGuard
from modules.focus_guard.widgets import DistractionNotification
from modules.focus_guard.window_watcher import ActiveWindow
from shared.app_settings import SettingsStore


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

    assert bars == ((date(2026, 12, 1), _EMPTY_BAR_HEIGHT, "empty", "0 min"),)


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


@pytest.mark.parametrize(
    ("window", "expected_calls"),
    [
        (ActiveWindow(process_name="chrome.exe", title="Instagram"), 1),
        (ActiveWindow(process_name="Code.exe", title="Visual Studio Code"), 0),
        (None, 0),
    ],
)
def test_popup_actions_only_apply_while_the_distraction_is_still_in_front(
    monkeypatch: pytest.MonkeyPatch, window: ActiveWindow | None, expected_calls: int
) -> None:
    """ "Reprendre le travail" ne doit jamais minimiser l'éditeur où l'on est revenu."""
    monkeypatch.setattr("main.get_active_window", lambda: window)
    calls: list[None] = []

    def _action() -> bool:
        calls.append(None)
        return True

    _if_still_on_distraction(DistractionAlert("Instagram", None, 60, 0), _action)

    assert len(calls) == expected_calls


def test_durations_under_a_minute_are_shown_in_seconds() -> None:
    assert _format_duration_label(33) == "33 s"
    assert _format_duration_label(0) == "0 min"


def test_hourly_chart_follows_office_hours_and_keeps_late_activity() -> None:
    summary = DailySummary(
        day=date(2026, 12, 1),
        productive_seconds=60,
        distracting_seconds=0,
        alert_count=0,
        top_productive_apps=(),
        top_distracting_apps=(),
        hourly_buckets=(HourBucket(hour=22, productive_seconds=60, distracting_seconds=0),),
    )

    assert _displayed_hours(summary, (8, 18)) == range(8, 23)


class _FakeGuard(QObject):
    """Juste les signaux et réglages de `FocusGuard` lus par les popups."""

    alert_triggered = Signal(object)
    break_reminder_triggered = Signal(int)
    popup_auto_close_ms = 10_000

    def snooze_alerts_for(self, scope: str) -> None:
        del scope


def test_break_reminder_and_distraction_alert_are_never_on_screen_together(
    qt_app: QApplication,
) -> None:
    del qt_app
    guard = _FakeGuard()
    toasts: list[_Toast] = []
    alerts: list[DistractionNotification] = []
    _connect_alert_popups(cast(FocusGuard, guard), toasts, alerts)
    _connect_break_reminder_popup(cast(FocusGuard, guard), toasts, alerts)

    guard.break_reminder_triggered.emit(3600)
    guard.break_reminder_triggered.emit(3600)
    assert len(toasts) == 1

    guard.alert_triggered.emit(DistractionAlert("Instagram", None, 60, 0))
    assert toasts == []

    # Revenu au travail, alerte encore à l'écran : pas de rappel par-dessus.
    guard.break_reminder_triggered.emit(3600)
    assert toasts == []


def test_bar_grows_with_every_tracked_minute() -> None:
    one, two, full = (_bar_value(seconds, 3600) for seconds in (60, 120, 7200))

    assert _EMPTY_BAR_HEIGHT < _bar_value(1, 3600) < one < two
    assert full == 1.0


class _FakeHoursGuard:
    def __init__(self) -> None:
        self.hours = (9, 20)

    def set_office_hours(self, start_h: int, end_h: int) -> None:
        if start_h >= end_h:
            raise ValueError("plage vide")
        self.hours = (start_h, end_h)


def test_only_accepted_settings_are_saved_then_restored(tmp_path: Path) -> None:
    guard = _FakeHoursGuard()
    path = tmp_path / "settings.json"
    setters: dict[str, Callable[..., None]] = {"office_hours": guard.set_office_hours}

    _apply_and_save(SettingsStore(path), "office_hours", guard.set_office_hours, 8, 23)
    _apply_and_save(SettingsStore(path), "office_hours", guard.set_office_hours, 23, 8)

    guard.hours = (9, 20)
    _restore_settings(SettingsStore(path), setters)
    assert guard.hours == (8, 23)


@pytest.mark.parametrize("saved", ['["8", "23"]', "[8]", '"8-23"', "[23, 8]"])
def test_a_tampered_setting_is_ignored_at_startup(tmp_path: Path, saved: str) -> None:
    path = tmp_path / "settings.json"
    path.write_text(f'{{"office_hours": {saved}}}', encoding="utf-8")
    guard = _FakeHoursGuard()

    _restore_settings(SettingsStore(path), {"office_hours": guard.set_office_hours})

    assert guard.hours == (9, 20)


def test_run_in_thread_returns_the_answer_or_none_on_failure() -> None:
    def _fail() -> bool:
        raise RuntimeError("réseau")

    assert run_in_thread(lambda: True).result(timeout=5) is True
    assert run_in_thread(_fail).result(timeout=5) is None
