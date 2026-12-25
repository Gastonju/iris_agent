"""Tests des règles de synchronisation avec un compte en ligne (module Planner)."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest

from modules.planner.planner_db import PlannerDb
from modules.planner.sync_memory import SyncMemory
from modules.planner.task_list import Task
from modules.planner.use_cases import sync_agenda
from modules.planner.use_cases.sync_agenda import OnlineCalendar, UnavailableError, sync
from shared.agenda import Event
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


def _event(title: str) -> Event:
    return Event(title, "", datetime(2026, 12, 28, 9), datetime(2026, 12, 28, 10), False)


def test_events_of_every_shown_calendar_are_read(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN, COURSES, HIDDEN)
    online.shown = {number: [("1", _event(number))] for number in ("cours", "sport")}
    result = sync(online, memory, [], TODAY)
    assert [(agenda.name, len(agenda.events)) for agenda in result.agendas] == [("Cours", 1)]
    assert result.owner == "moi@example.com"
    # Rien à envoyer : aucun agenda n'est créé chez l'utilisateur.
    assert online.created == []


def test_a_calendar_that_disappeared_does_not_block_the_others(memory: SyncMemory) -> None:
    online = FakeOnline(COURSES, MAIN)
    online.gone = {"cours"}
    online.shown = {MAIN.id: [("1", _event("Dentiste"))]}
    assert [agenda.name for agenda in sync(online, memory, [], TODAY).agendas] == ["Perso"]


def test_dated_tasks_go_to_a_calendar_of_their_own(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN)
    sync(online, memory, [_task(1, "Macro"), _task(2, "Un jour", None)], TODAY)
    assert online.created == ["Iris"]
    assert online.saved == {"e-u1": ("Devoir : Macro", date(2026, 12, 28))}


def test_only_changes_are_sent(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN)
    sync(online, memory, [_task(1, "Macro"), _task(2, "Stats"), _task(3, "Droit")], TODAY)
    online.saved.clear()
    changed = [_task(1, "Macro"), _task(2, "Stats", is_done=True), _task(3, "Droit", None)]
    sync(online, memory, changed, TODAY)
    assert online.saved == {"e-u2": ("✓ Devoir : Stats", date(2026, 12, 28))}
    assert online.deleted == ["e-u3"]
    assert online.created == ["Iris"]


def test_nothing_the_user_wrote_is_ever_touched(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN, COURSES)
    sync(online, memory, [_task(1, "Macro")], TODAY)
    # L'utilisateur, ou Iris sur son autre ordinateur, ajoute un évènement dans l'agenda « Iris ».
    online.shown["iris1"] = [("e-u1", _event("Macro")), ("autre", _event("À lui"))]
    result = sync(online, memory, [], TODAY)
    assert online.deleted == ["e-u1"]
    result = sync(online, memory, [_task(1, "Macro")], TODAY)
    assert [event.title for agenda in result.agendas for event in agenda.events] == ["À lui"]


def test_a_cut_connection_loses_and_repeats_nothing(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN)
    online.problem, online.saves_before_problem = UnavailableError("coupé"), 2
    tasks = [_task(1, "Macro"), _task(2, "Stats"), _task(3, "Droit")]
    with pytest.raises(UnavailableError):
        sync(online, memory, tasks, TODAY)
    assert set(memory.sent()) == {"u1", "u2"}
    online.problem = None
    online.saved.clear()
    sync(online, memory, tasks, TODAY)
    assert set(online.saved) == {"e-u3"}


def test_a_deleted_iris_calendar_is_made_again(memory: SyncMemory) -> None:
    online = FakeOnline(MAIN)
    sync(online, memory, [_task(1, "Macro")], TODAY)
    online.known = [MAIN]
    online.saved.clear()
    sync(online, memory, [_task(1, "Macro")], TODAY)
    assert online.created == ["Iris", "Iris"] and set(online.saved) == {"e-u1"}


def test_the_calendar_of_a_previous_installation_is_used_again(memory: SyncMemory) -> None:
    before = OnlineCalendar("avant", "Iris", "", False, False, True)
    online = FakeOnline(MAIN, before)
    online.shown["avant"] = [("vieux", _event("Vieux devoir"))]
    result = sync(online, memory, [_task(1, "Macro")], TODAY)
    assert online.created == [] and memory.calendar_id == "avant"
    assert [agenda.name for agenda in result.agendas] == ["Iris"]


def test_a_huge_account_is_refused(memory: SyncMemory, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync_agenda, "_MAX_EVENTS", 1)
    online = FakeOnline(COURSES)
    online.shown["cours"] = [("1", _event("a")), ("2", _event("b"))]
    with pytest.raises(UnavailableError):
        sync(online, memory, [], TODAY)


def test_two_accounts_do_not_share_their_memory(tmp_path: Path, memory: SyncMemory) -> None:
    other = SyncMemory(PlannerDb(tmp_path / "planner.db"), "outlook")
    sync(FakeOnline(MAIN), memory, [_task(1, "Macro")], TODAY)
    assert other.calendar_id is None and other.sent() == {}
    other.forget_calendar()
    assert set(memory.sent()) == {"u1"}
