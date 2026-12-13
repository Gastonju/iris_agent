"""Tests de `modules/focus_guard/pomodoro.py` — minuteur piloté par horodatage."""

from __future__ import annotations

from datetime import datetime, timedelta

from modules.focus_guard import constants
from modules.focus_guard.pomodoro import PomodoroPhase, PomodoroTimer

_T0 = datetime(2026, 10, 15, 10, 0, 0)


def test_start_enters_work_phase() -> None:
    timer = PomodoroTimer()
    timer.start(_T0)
    assert timer.phase is PomodoroPhase.WORK
    assert timer.remaining_s(_T0) == constants.POMODORO_WORK_MIN * 60


def test_stop_returns_to_idle() -> None:
    timer = PomodoroTimer()
    timer.start(_T0)
    timer.stop()
    assert timer.phase is PomodoroPhase.IDLE
    assert timer.remaining_s(_T0) == 0


def test_advance_if_elapsed_is_noop_while_idle() -> None:
    timer = PomodoroTimer()
    assert timer.advance_if_elapsed(_T0) is False


def test_advance_if_elapsed_is_noop_before_phase_ends() -> None:
    timer = PomodoroTimer()
    timer.start(_T0)
    assert timer.advance_if_elapsed(_T0 + timedelta(minutes=1)) is False
    assert timer.phase is PomodoroPhase.WORK


def test_work_phase_transitions_to_short_break() -> None:
    timer = PomodoroTimer()
    timer.start(_T0)
    now = _T0 + timedelta(minutes=constants.POMODORO_WORK_MIN)
    assert timer.advance_if_elapsed(now) is True
    assert timer.phase is PomodoroPhase.SHORT_BREAK
    assert timer.remaining_s(now) == constants.POMODORO_SHORT_BREAK_MIN * 60


def test_short_break_transitions_back_to_work() -> None:
    timer = PomodoroTimer()
    timer.start(_T0)
    now = _T0 + timedelta(minutes=constants.POMODORO_WORK_MIN)
    timer.advance_if_elapsed(now)
    now += timedelta(minutes=constants.POMODORO_SHORT_BREAK_MIN)
    assert timer.advance_if_elapsed(now) is True
    assert timer.phase is PomodoroPhase.WORK


def test_long_break_after_configured_number_of_work_cycles() -> None:
    timer = PomodoroTimer()
    timer.start(_T0)
    now = _T0
    for _ in range(constants.POMODORO_CYCLES_BEFORE_LONG_BREAK - 1):
        now += timedelta(minutes=constants.POMODORO_WORK_MIN)
        timer.advance_if_elapsed(now)
        assert timer.phase is PomodoroPhase.SHORT_BREAK
        now += timedelta(minutes=constants.POMODORO_SHORT_BREAK_MIN)
        timer.advance_if_elapsed(now)
        assert timer.phase is PomodoroPhase.WORK
    now += timedelta(minutes=constants.POMODORO_WORK_MIN)
    timer.advance_if_elapsed(now)
    assert timer.phase is PomodoroPhase.LONG_BREAK
    assert timer.cycle == constants.POMODORO_CYCLES_BEFORE_LONG_BREAK
