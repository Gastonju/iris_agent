"""Tests de ce qu'un autre module peut ajouter à l'agenda et aux tâches."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest

from modules.planner.agenda_sync import AgendaSync
from modules.planner.diary import PlannerDiary
from modules.planner.planner_calendar import PlannerCalendar
from modules.planner.planner_db import PlannerDb
from modules.planner.task_list import TaskList
from shared.agenda import OWN_AGENDA, Event, Saved
from shared.task_kind import TaskKind

pytestmark = pytest.mark.usefixtures("qt_app")

DINNER = Event("Dîner", "Lyon", datetime(2027, 1, 8, 20), datetime(2027, 1, 8, 22), False)


@pytest.fixture
def db(tmp_path: Path) -> PlannerDb:
    return PlannerDb(tmp_path / "planner.db")


def test_an_event_and_a_task_are_added(db: PlannerDb) -> None:
    tasks = TaskList(db)
    calendar = PlannerCalendar(db, tasks)
    diary = PlannerDiary(AgendaSync(calendar, tasks, []), tasks)
    saved: list[Saved] = []
    diary.add_event(DINNER, saved.append)
    assert saved == [Saved.EVERYWHERE]
    assert calendar.agendas() == ((OWN_AGENDA, 1),)
    assert diary.add_task("Exercices", TaskKind.HOMEWORK, date(2027, 1, 8))
    (task,) = tasks.all()
    assert (task.title, task.kind, task.due) == (
        "Exercices",
        TaskKind.HOMEWORK,
        date(2027, 1, 8),
    )


def test_a_task_that_no_disk_keeps_is_said(
    db: PlannerDb, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def _full(*_: object) -> None:
        raise sqlite3.OperationalError("disk full: Exercices")

    tasks = TaskList(db)
    monkeypatch.setattr(tasks, "add", _full)
    diary = PlannerDiary(AgendaSync(PlannerCalendar(db, tasks), tasks, []), tasks)
    assert not diary.add_task("Exercices", TaskKind.TASK, None)
    assert "Exercices" not in caplog.text
