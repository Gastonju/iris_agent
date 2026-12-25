"""Tests de la mémoire des tâches (module Planner)."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from modules.planner.planner_db import PlannerDb
from modules.planner.task_list import Task, TaskList
from shared.task_kind import TaskKind


def test_tasks_come_back_the_most_urgent_first(tmp_path: Path) -> None:
    path = tmp_path / "planner.db"
    TaskList(PlannerDb(path)).add("Sans date", TaskKind.TASK, None)
    TaskList(PlannerDb(path)).add(
        "Partiel d'été ; DROP TABLE tasks", TaskKind.EXAM, date(2027, 1, 18)
    )
    TaskList(PlannerDb(path)).add("Devoir", TaskKind.HOMEWORK, date(2026, 12, 28))
    assert TaskList(PlannerDb(path)).all() == (
        Task(3, "Devoir", TaskKind.HOMEWORK, date(2026, 12, 28), False),
        Task(2, "Partiel d'été ; DROP TABLE tasks", TaskKind.EXAM, date(2027, 1, 18), False),
        Task(1, "Sans date", TaskKind.TASK, None, False),
    )


def test_a_task_is_changed_ticked_and_removed(tmp_path: Path) -> None:
    tasks = TaskList(PlannerDb(tmp_path / "planner.db"))
    tasks.add("Partiel", TaskKind.TASK, date(2027, 1, 18))
    tasks.add("Autre", TaskKind.TASK, None)
    tasks.change(1, "Partiel de stats", TaskKind.EXAM, None)
    tasks.set_done(1, True)
    assert tasks.all()[0] == Task(1, "Partiel de stats", TaskKind.EXAM, None, True)
    tasks.set_done(1, False)
    assert not tasks.all()[0].is_done
    tasks.remove(1)
    assert [task.title for task in tasks.all()] == ["Autre"]


def test_reading_an_empty_list_creates_no_file(tmp_path: Path) -> None:
    path = tmp_path / "planner.db"
    assert TaskList(PlannerDb(path)).all() == ()
    assert not path.exists()


def test_a_damaged_file_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "planner.db"
    path.write_bytes(b"pas une base de donnees" * 100)
    with pytest.raises(sqlite3.Error):
        TaskList(PlannerDb(path)).all()


def test_a_title_never_reaches_a_log() -> None:
    assert "Rendez-vous" not in repr(Task(1, "Rendez-vous médical", TaskKind.TASK, None, False))
