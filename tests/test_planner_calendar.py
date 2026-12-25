"""Tests de la mémoire des agendas importés (module Planner)."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from modules.planner.planner_calendar import PlannerCalendar
from modules.planner.planner_db import PlannerDb
from modules.planner.task_list import TaskList
from shared.agenda import Agenda, Event
from shared.task_kind import TaskKind


def _event(day: int, hour: int = 9, title: str = "Macro", hours: float = 1.5) -> Event:
    start = datetime(2027, 1, day, hour)
    return Event(title, "Amphi B", start, start + timedelta(hours=hours), False)


@pytest.fixture
def db(tmp_path: Path) -> PlannerDb:
    return PlannerDb(tmp_path / "planner.db")


@pytest.fixture
def calendar(db: PlannerDb) -> PlannerCalendar:
    return PlannerCalendar(db, TaskList(db))


def test_events_of_a_period_come_back_in_order(calendar: PlannerCalendar) -> None:
    night = _event(4, 23, "Nuit", hours=3)
    late, early, after = _event(7, 14), _event(7, 8), _event(8, 0)
    calendar.keep(Agenda("Cours", (late, after, night, early)))
    assert calendar.events(date(2027, 1, 5), date(2027, 1, 7)) == (night, early, late)


def test_importing_again_replaces_only_the_same_agenda(calendar: PlannerCalendar) -> None:
    calendar.keep(Agenda("Cours", (_event(4), _event(5))))
    calendar.keep(Agenda("Perso", (_event(6),)))
    calendar.keep(Agenda("Cours", (_event(7),)))
    assert calendar.agendas() == (("Cours", 1), ("Perso", 1))
    calendar.remove("Cours")
    assert calendar.agendas() == (("Perso", 1),)


def test_reading_an_empty_calendar_creates_no_file(tmp_path: Path) -> None:
    db = PlannerDb(tmp_path / "planner.db")
    calendar = PlannerCalendar(db, TaskList(db))
    assert calendar.events(date.min, date.max - timedelta(days=1)) == ()
    assert calendar.agendas() == ()
    assert not db.exists


def test_a_damaged_file_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "planner.db"
    path.write_bytes(b"pas une base de donnees" * 100)
    db = PlannerDb(path)
    with pytest.raises(sqlite3.Error):
        PlannerCalendar(db, TaskList(db)).agendas()


def test_exported_tasks_are_recognised_when_they_come_back(
    db: PlannerDb, calendar: PlannerCalendar, tmp_path: Path
) -> None:
    tasks, path = TaskList(db), tmp_path / "iris.ics"
    tasks.add("Partiel", TaskKind.EXAM, date.today() + timedelta(days=9))
    tasks.add("Dossier", TaskKind.TASK, date.today() + timedelta(days=5))
    assert len({task.uid for task in tasks.all()}) == 2
    assert calendar.export(path) == 2
    assert calendar.read_file(path) == ()
    tasks.remove(1)
    (agenda,) = calendar.read_file(path)
    assert (agenda.name, [event.title for event in agenda.events]) == ("Iris", ["Examen : Partiel"])


def test_starting_iris_does_not_load_the_agenda_library() -> None:
    code = "import sys, modules.planner.planner_calendar; sys.exit('icalendar' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], timeout=60, check=False).returncode == 0


def test_an_agenda_never_reaches_a_log() -> None:
    event = Event(
        "Rendez-vous médical", "Hôpital", datetime(2027, 1, 1), datetime(2027, 1, 2), True
    )
    shown = repr(Agenda("moi@example.com", (event,))) + repr(event)
    assert not any(word in shown for word in ("médical", "Hôpital", "example"))
