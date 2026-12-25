"""Tests des règles de synchronisation avec un compte en ligne (module Planner)."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

import pytest

from modules.planner.planner_db import PlannerDb
from modules.planner.sync_memory import SyncMemory
from modules.planner.task_list import Task
from modules.planner.use_cases import sync_agenda
from modules.planner.use_cases.sync_agenda import (
    AlreadyConnectedError,
    OnlineCalendar,
    SyncResult,
    UnavailableError,
    sync,
)
from shared.agenda import Event, EventKey
from shared.task_kind import TaskKind
from tests._fake_agendas import FakeOnline

TODAY = date(2026, 12, 25)
MAIN = OnlineCalendar("moi@example.com", "Perso", "moi@example.com", True, True, False)
COURSES = OnlineCalendar("cours", "Cours", "", False, True, False)
HIDDEN = OnlineCalendar("sport", "Sport", "", False, False, False)


@pytest.fixture
def memory(tmp_path: Path) -> SyncMemory:
    return SyncMemory(PlannerDb(tmp_path / "planner.db"), "google")


def _task(number: int, title: str, day: int | None = 28, *, is_done: bool = False) -> Task:
    due = None if day is None else date(2026, 12, day)
    return Task(number, title, TaskKind.HOMEWORK, due, is_done, f"u{number}")


def _sync(
    online: FakeOnline, memory: SyncMemory, tasks: Sequence[Task], others: Collection[str] = ()
) -> SyncResult:
    return sync(online, lambda _account_id: memory, tasks, TODAY, others)


def _event(title: str) -> Event:
    return Event(title, "", datetime(2026, 12, 28, 9), datetime(2026, 12, 28, 10), False)


def test_events_of_every_shown_calendar_are_read(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN, COURSES, HIDDEN)
    online.shown = {number: [("1", _event(number))] for number in ("cours", "sport")}
    result = _sync(online, memory, [])
    assert [(agenda.name, len(agenda.events)) for agenda in result.agendas] == [("Cours", 1)]
    assert result.owner == "moi@example.com"
    # Rien à envoyer : aucun agenda n'est créé chez l'utilisateur.
    assert online.created == []


def test_only_calendars_the_user_may_edit_can_be_changed(memory: SyncMemory) -> None:
    key = EventKey("cours", "1")
    online = FakeOnline(COURSES, replace(MAIN, can_edit=True))
    online.shown = {number: [("1", replace(_event("a"), key=key))] for number in ("cours", MAIN.id)}
    courses, mine = _sync(online, memory, []).agendas
    assert courses.events[0].key is None and mine.events[0].key == key


def test_a_calendar_that_disappeared_does_not_block_the_others(memory: SyncMemory) -> None:
    online = FakeOnline(COURSES, MAIN)
    online.gone = {"cours"}
    online.shown = {MAIN.id: [("1", _event("Dentiste"))]}
    assert [agenda.name for agenda in _sync(online, memory, []).agendas] == ["Perso"]


def test_dated_tasks_go_to_a_calendar_of_their_own(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN)
    _sync(online, memory, [_task(1, "Macro"), _task(2, "Un jour", None)])
    assert online.created == ["Iris"]
    assert online.saved == {"e-u1": ("Devoir : Macro", date(2026, 12, 28))}


def test_only_changes_are_sent(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN)
    _sync(online, memory, [_task(1, "Macro"), _task(2, "Stats"), _task(3, "Droit")])
    online.saved.clear()
    changed = [_task(1, "Macro"), _task(2, "Stats", is_done=True), _task(3, "Droit", None)]
    _sync(online, memory, changed)
    assert online.saved == {"e-u2": ("✓ Devoir : Stats", date(2026, 12, 28))}
    assert online.deleted == ["e-u3"]
    assert online.created == ["Iris"]


def test_nothing_the_user_wrote_is_ever_touched(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN, COURSES)
    _sync(online, memory, [_task(1, "Macro")])
    # L'utilisateur, ou Iris sur son autre ordinateur, ajoute un évènement dans l'agenda « Iris ».
    online.shown["iris1"] = [("e-u1", _event("Macro")), ("autre", _event("À lui"))]
    result = _sync(online, memory, [])
    assert online.deleted == ["e-u1"]
    result = _sync(online, memory, [_task(1, "Macro")])
    assert [event.title for agenda in result.agendas for event in agenda.events] == ["À lui"]


def test_a_cut_connection_loses_and_repeats_nothing(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN)
    online.problem, online.saves_before_problem = UnavailableError("coupé"), 2
    tasks = [_task(1, "Macro"), _task(2, "Stats"), _task(3, "Droit")]
    with pytest.raises(UnavailableError):
        _sync(online, memory, tasks)
    assert set(memory.sent()) == {"u1", "u2"}
    online.problem = None
    online.saved.clear()
    _sync(online, memory, tasks)
    assert set(online.saved) == {"e-u3"}


def test_a_deleted_iris_calendar_is_made_again(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN)
    _sync(online, memory, [_task(1, "Macro")])
    online.known = [MAIN]
    online.saved.clear()
    _sync(online, memory, [_task(1, "Macro")])
    assert online.created == ["Iris", "Iris"] and set(online.saved) == {"e-u1"}


def test_the_calendar_of_a_previous_installation_is_used_again(memory: SyncMemory) -> None:
    before = OnlineCalendar("avant", "Iris", "", False, False, True)
    online = FakeOnline(MAIN, before)
    online.shown["avant"] = [("vieux", _event("Vieux devoir"))]
    result = _sync(online, memory, [_task(1, "Macro")])
    assert online.created == [] and memory.calendar_id == "avant"
    assert [agenda.name for agenda in result.agendas] == ["Iris"]


def test_a_huge_account_is_refused(memory: SyncMemory, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync_agenda, "_MAX_EVENTS", 1)
    online = FakeOnline(COURSES)
    online.shown["cours"] = [("1", _event("a")), ("2", _event("b"))]
    with pytest.raises(UnavailableError):
        _sync(online, memory, [])


def test_two_accounts_do_not_share_their_memory(tmp_path: Path, memory: SyncMemory) -> None:
    other = SyncMemory(PlannerDb(tmp_path / "planner.db"), "outlook")
    _sync(FakeOnline(MAIN), memory, [_task(1, "Macro")])
    assert other.calendar_id is None and other.sent() == {}
    other.forget_calendar()
    assert set(memory.sent()) == {"u1"}


def test_the_memory_follows_the_account_not_its_place(tmp_path: Path) -> None:
    db = PlannerDb(tmp_path / "planner.db")
    asked: list[str] = []

    def _memory_of(account_id: str) -> SyncMemory:
        asked.append(account_id)
        return SyncMemory(db, account_id)

    result = sync(FakeOnline(MAIN), _memory_of, [], TODAY)
    assert asked == [result.account_id] == ["moi@example.com"]
    assert "example" not in repr(result)


def test_an_account_connected_twice_is_left_alone(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN)
    _sync(online, memory, [_task(1, "Macro")])
    with pytest.raises(AlreadyConnectedError):
        _sync(online, memory, [], others={MAIN.id})
    assert online.deleted == [] and set(memory.sent()) == {"u1"}
