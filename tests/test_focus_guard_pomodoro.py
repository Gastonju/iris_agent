"""Tests de `modules/focus_guard/pomodoro.py` — minuteur piloté par horodatage."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from modules.focus_guard import constants
from modules.focus_guard.pomodoro import (
    PomodoroPhase,
    PomodoroTimer,
    build_cycles_finished_message,
    build_phase_change_message,
)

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


def _run_until_stable(timer: PomodoroTimer) -> list[tuple[PomodoroPhase, int, int]]:
    """Déroule toutes les phases jusqu'à l'attente : (phase, session, cycle) de chacune."""
    timer.start(_T0)
    now = _T0
    history = [(timer.phase, timer.session, timer.cycle)]
    while timer.phase is not PomodoroPhase.FINISHED:
        assert len(history) < 100, "le Pomodoro ne s'arrête jamais de lui-même"
        now += timedelta(seconds=timer.phase_duration_s)
        assert timer.advance_if_elapsed(now) is True
        history.append((timer.phase, timer.session, timer.cycle))
    return history


def test_default_cycle_is_four_sessions_then_a_long_break_then_waits_for_an_answer() -> None:
    work, short, long = PomodoroPhase.WORK, PomodoroPhase.SHORT_BREAK, PomodoroPhase.LONG_BREAK
    assert _run_until_stable(PomodoroTimer()) == [
        (work, 1, 1),
        (short, 1, 1),
        (work, 2, 1),
        (short, 2, 1),
        (work, 3, 1),
        (short, 3, 1),
        (work, 4, 1),
        (long, 4, 1),
        (PomodoroPhase.FINISHED, 4, 1),
    ]


@pytest.mark.parametrize("sessions", [1, 2, 4, 12])
@pytest.mark.parametrize("cycles", [1, 2, 3, 12])
def test_configured_sessions_and_cycles_are_all_done_before_waiting(
    sessions: int, cycles: int
) -> None:
    timer = PomodoroTimer()
    timer.set_cycles(sessions_per_cycle=sessions, cycles=cycles)
    timer.start(_T0)
    phases: list[PomodoroPhase] = [timer.phase]
    now = _T0
    while timer.phase is not PomodoroPhase.FINISHED:
        now += timedelta(seconds=timer.phase_duration_s)
        timer.advance_if_elapsed(now)
        phases.append(timer.phase)

    assert phases.count(PomodoroPhase.WORK) == sessions * cycles
    assert phases.count(PomodoroPhase.LONG_BREAK) == cycles
    assert phases.count(PomodoroPhase.SHORT_BREAK) == (sessions - 1) * cycles
    assert (timer.session, timer.cycle) == (sessions, cycles)


def test_finished_waits_forever_until_restarted() -> None:
    timer = PomodoroTimer()
    _run_until_stable(timer)
    much_later = _T0 + timedelta(days=2)

    assert timer.advance_if_elapsed(much_later) is False
    assert timer.phase is PomodoroPhase.FINISHED
    assert timer.remaining_s(much_later) == 0

    timer.start(much_later)
    assert (timer.phase, timer.session, timer.cycle) == (PomodoroPhase.WORK, 1, 1)
    assert timer.remaining_s(much_later) == constants.POMODORO_WORK_MIN * 60


def test_lowering_the_sessions_mid_cycle_ends_the_cycle_after_the_current_session() -> None:
    timer = PomodoroTimer()
    timer.start(_T0)
    now = _T0
    for _ in range(4):  # travail, pause, travail, pause -> 3e session
        now += timedelta(seconds=timer.phase_duration_s)
        timer.advance_if_elapsed(now)
    assert timer.session == 3

    timer.set_cycles(sessions_per_cycle=2, cycles=1)
    now += timedelta(seconds=timer.phase_duration_s)
    timer.advance_if_elapsed(now)

    assert timer.phase is PomodoroPhase.LONG_BREAK


@pytest.mark.parametrize(("sessions", "cycles"), [(0, 1), (1, 0), (13, 1), (1, 13), (-1, 1)])
def test_set_cycles_rejects_out_of_range_values(sessions: int, cycles: int) -> None:
    timer = PomodoroTimer()
    with pytest.raises(ValueError, match="plage"):
        timer.set_cycles(sessions_per_cycle=sessions, cycles=cycles)
    assert (timer.sessions_per_cycle, timer.cycles) == (4, 1)


def test_phase_change_messages_name_the_phase_and_its_full_duration() -> None:
    assert build_phase_change_message(PomodoroPhase.SHORT_BREAK, 5 * 60, 1, 4) == (
        "Pause courte",
        "5 min pour souffler avant de reprendre.",
    )
    assert build_phase_change_message(PomodoroPhase.LONG_BREAK, 15 * 60, 4, 4) == (
        "Pause longue",
        "15 min de vraie coupure, bien mérité.",
    )
    assert build_phase_change_message(PomodoroPhase.WORK, 25 * 60, 2, 4) == (
        "Au travail",
        "Session 2 sur 4 : 25 min de concentration.",
    )


def test_cycles_finished_message_asks_a_question() -> None:
    title, question = build_cycles_finished_message(1)
    assert title == "Cycle terminé"
    assert question.endswith("nouveau cycle ?")
    assert build_cycles_finished_message(3)[0] == "3 cycles terminés"


# ─── set_durations ──────────────────────────────────────────────────────────


def test_set_durations_applies_to_the_next_phase_entered() -> None:
    timer = PomodoroTimer()
    timer.set_durations(work_min=10, short_break_min=2, long_break_min=20)
    timer.start(_T0)
    assert timer.remaining_s(_T0) == 10 * 60


def test_set_durations_does_not_affect_a_phase_already_in_progress() -> None:
    timer = PomodoroTimer()
    timer.start(_T0)
    timer.set_durations(work_min=10, short_break_min=2, long_break_min=20)
    assert timer.remaining_s(_T0) == constants.POMODORO_WORK_MIN * 60


def test_set_durations_applies_to_the_short_break_phase() -> None:
    timer = PomodoroTimer()
    timer.set_durations(work_min=10, short_break_min=2, long_break_min=20)
    timer.start(_T0)
    now = _T0 + timedelta(minutes=10)
    timer.advance_if_elapsed(now)
    assert timer.phase is PomodoroPhase.SHORT_BREAK
    assert timer.remaining_s(now) == 2 * 60


@pytest.mark.parametrize(
    ("work_min", "short_break_min", "long_break_min"),
    [(0, 5, 15), (25, 0, 15), (25, 5, 0), (-1, 5, 15)],
)
def test_set_durations_rejects_durations_below_one_minute(
    work_min: int, short_break_min: int, long_break_min: int
) -> None:
    timer = PomodoroTimer()
    with pytest.raises(ValueError, match="minute"):
        timer.set_durations(
            work_min=work_min, short_break_min=short_break_min, long_break_min=long_break_min
        )


def test_two_timers_have_independent_durations() -> None:
    """`phase_durations_s` est une copie par instance, pas une référence partagée."""
    timer_a = PomodoroTimer()
    timer_b = PomodoroTimer()
    timer_a.set_durations(work_min=1, short_break_min=1, long_break_min=1)
    timer_b.start(_T0)
    assert timer_b.remaining_s(_T0) == constants.POMODORO_WORK_MIN * 60
