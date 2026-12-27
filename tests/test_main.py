"""Tests des helpers de présentation de `main.py` (racine de composition)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from PySide6.QtWidgets import QApplication

from main import (
    _EMPTY_BAR_HEIGHT,
    _app_slots,
    _apply_and_save,
    _bar_value,
    _build_summary_view,
    _day_bars,
    _event_rows,
    _format_duration_label,
    _hourly_bars,
    _hours_around,
    _restore_settings,
    _start_logging,
)
from modules.focus_guard.background import run_in_thread
from modules.focus_guard.detector import ActivityCategory
from modules.focus_guard.entities.activity_summary import (
    AppTime,
    DailySummary,
    DailyTotal,
    HourBucket,
)
from modules.focus_guard.entities.event_log import EventKind, EventLogEntry
from shared.app_settings import SettingsStore
from shared.ask_ai import AiError, AiProblem
from tests._iris_simulation import IrisSimulation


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


def test_the_time_of_yesterday_is_the_real_one(qt_app: QApplication, tmp_path: Path) -> None:
    """« +22 min vs hier » s'affichait pour tout le monde (retour de Lucas, 2026-12-25)."""
    del qt_app
    iris = IrisSimulation(tmp_path)
    today = datetime.now().date()
    yesterday = today - timedelta(days=1)

    def work(day: date, minutes: int) -> None:
        iris.repository.add_activity_seconds(
            day, 10, ActivityCategory.PRODUCTIVE, "Word", minutes * 60
        )

    work(today, 2)
    assert _build_summary_view(iris.guard).yesterday_focused_label == "0 min"
    work(yesterday, 80)
    view = _build_summary_view(iris.guard)
    assert (view.focused_time_label, view.yesterday_focused_label) == ("2 min", "1 h 20")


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


def test_durations_under_a_minute_are_shown_in_seconds() -> None:
    assert _format_duration_label(33) == "33 s"
    assert _format_duration_label(0) == "0 min"


@pytest.mark.parametrize(
    ("hour", "expected"),
    [
        (14, [9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19]),
        (0, [19, 20, 21, 22, 23, 0, 1, 2, 3, 4, 5]),
        (22, [17, 18, 19, 20, 21, 22, 23, 0, 1, 2, 3]),
    ],
)
def test_hourly_chart_is_centred_on_the_current_hour(hour: int, expected: list[int]) -> None:
    hours = _hours_around(datetime(2026, 12, 25, hour, 10))

    assert [moment.hour for moment in hours] == expected


def test_hourly_chart_shows_the_evening_before_once_midnight_has_passed() -> None:
    """23 h vient du bilan d'hier ; 0 h d'aujourd'hui, jamais 0 h d'hier."""
    midnight = datetime(2026, 12, 25, 0, 10)
    minutes = {(date(2026, 12, 24), 23): 45, (date(2026, 12, 24), 0): 59, (midnight.date(), 0): 10}

    def _summary_of(day: date) -> DailySummary:
        return DailySummary(
            day=day,
            productive_seconds=0,
            distracting_seconds=0,
            alert_count=0,
            top_productive_apps=(),
            top_distracting_apps=(),
            hourly_buckets=tuple(
                HourBucket(
                    hour=hour,
                    productive_seconds=minutes.get((day, hour), 0) * 60,
                    distracting_seconds=0,
                )
                for hour in range(24)
            ),
        )

    durations = [duration for _, _, duration in _hourly_bars(_summary_of, _hours_around(midnight))]

    assert durations == ["0 min"] * 4 + ["45 min", "10 min"] + ["0 min"] * 5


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


def test_run_in_thread_passes_on_why_the_ai_did_not_answer() -> None:
    def _fail() -> bool:
        raise AiError(AiProblem.LIMIT_REACHED, 30)

    with pytest.raises(AiError) as raised:
        run_in_thread(_fail).result(timeout=5)
    assert raised.value.retry_after_s == 30


def test_a_failure_in_the_background_never_logs_what_was_sent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def _fail() -> bool:
        raise RuntimeError("Titre de page confidentiel")

    run_in_thread(_fail).result(timeout=5)

    assert "RuntimeError" in caplog.text
    assert "confidentiel" not in caplog.text


def test_the_address_of_a_request_never_reaches_the_log(caplog: pytest.LogCaptureFixture) -> None:
    """Elle contient le code d'accès du relais, ou l'adresse e-mail de l'utilisateur."""
    caplog.set_level(logging.INFO)
    _start_logging()
    answer = httpx.MockTransport(lambda _: httpx.Response(200))
    with httpx.Client(transport=answer) as client:
        client.get("https://relais.example/code-secret/moi@example.com")
    assert "example" not in caplog.text
