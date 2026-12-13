"""Tests de `modules/focus_guard/pomodoro.py` — minuteur piloté par horodatage."""

from __future__ import annotations

from datetime import datetime, timedelta

from modules.focus_guard import constants
from modules.focus_guard.pomodoro import PomodoroPhase, PomodoroTimer, build_phase_change_message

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


def test_phase_change_messages_are_distinct_per_phase() -> None:
    short_break = build_phase_change_message(PomodoroPhase.SHORT_BREAK, 5 * 60)
    long_break = build_phase_change_message(PomodoroPhase.LONG_BREAK, 15 * 60)
    back_to_work = build_phase_change_message(PomodoroPhase.WORK, 25 * 60)

    assert len({short_break, long_break, back_to_work}) == 3


def test_phase_change_message_mentions_the_phase_duration() -> None:
    message = build_phase_change_message(PomodoroPhase.SHORT_BREAK, 5 * 60)
    assert "5 min" in message
