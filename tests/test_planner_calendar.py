"""Tests de la mémoire des agendas importés (module Planner)."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from modules.planner.planner_calendar import PlannerCalendar
from modules.planner.planner_db import PlannerDb
from modules.planner.task_list import TaskList
from shared.agenda import FILE_ACCOUNT, OWN_AGENDA, Agenda, Event, EventKey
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
    shown = calendar.events(date(2027, 1, 5), date(2027, 1, 7))
    assert [replace(event, key=None) for event in shown] == [night, early, late]


def test_importing_again_replaces_only_the_same_agenda(calendar: PlannerCalendar) -> None:
    calendar.keep(Agenda("Cours", (_event(4), _event(5))))
    calendar.keep(Agenda("Perso", (_event(6),)))
    calendar.keep(Agenda("Cours", (_event(7),)))
    assert calendar.agendas() == (("Cours", 1), ("Perso", 1))
    calendar.remove("Cours")
    assert calendar.agendas() == (("Perso", 1),)


def _online(event: Event, number: str, calendar_id: str = "a") -> Event:
    return replace(event, key=EventKey(calendar_id, number))


def _all(calendar: PlannerCalendar) -> tuple[Event, ...]:
    return calendar.events(date(2027, 1, 1), date(2027, 1, 31))


def test_an_online_event_remembers_where_it_comes_from(calendar: PlannerCalendar) -> None:
    calendar.keep(Agenda("Fichier", (_event(4),)))
    calendar.keep_account("google", [Agenda("Cours", (_online(_event(5), "e5"), _event(6)))])
    from_file, mine, read_only = _all(calendar)
    assert from_file.key == EventKey("Fichier", "", FILE_ACCOUNT) and read_only.key is None
    assert mine.key == EventKey("a", "e5", "google")
    assert calendar.agendas() == (("Fichier", 1),)


def test_a_shared_event_is_shown_once_and_can_still_be_changed(calendar: PlannerCalendar) -> None:
    calendar.keep(Agenda("Fichier", (_event(5),)))
    calendar.keep_account("google", [Agenda("Cours", (_event(5),))])
    calendar.keep_account("google-2", [Agenda("Cours", (_online(_event(5), "e5"),))])
    (shown,) = _all(calendar)
    assert shown.key == EventKey("a", "e5", "google-2")


def test_a_meeting_remembers_that_its_guests_are_told(
    db: PlannerDb, calendar: PlannerCalendar
) -> None:
    meeting = replace(_online(_event(5), "e5"), tells_guests=True)
    course, read_only = _online(_event(6), "e6"), replace(_event(7), tells_guests=True)
    calendar.keep_account("google", [Agenda("Perso", (meeting, course, read_only))])
    assert [event.tells_guests for event in _all(calendar)] == [True, False, False]
    # Le changer n'enlève pas ses invités.
    before = _all(calendar)[0]
    calendar.replace_event(before, replace(before, title="Projet"))
    assert _all(calendar)[0].title == "Projet" and _all(calendar)[0].tells_guests
    # Ses invités partis, la lecture suivante l'oublie.
    calendar.keep_account("google", [Agenda("Perso", (_online(_event(5), "e5"),))])
    assert [event.tells_guests for event in _all(calendar)] == [False]


@pytest.mark.parametrize("organizer", ["google", "google-2"])
def test_a_meeting_is_changed_from_the_account_that_organises_it(
    calendar: PlannerCalendar, organizer: str
) -> None:
    """L'utilisateur s'est invité avec son adresse de l'école : une copie ne changerait qu'elle."""
    for account in ("google", "google-2"):
        event = replace(_online(_event(5), "e5"), tells_guests=account == organizer)
        calendar.keep_account(account, [Agenda("Perso", (event,))])
    (shown,) = _all(calendar)
    assert shown.tells_guests and shown.key == EventKey("a", "e5", organizer)


def test_changing_one_online_event_leaves_the_others(calendar: PlannerCalendar) -> None:
    same_number = _online(_event(6, title="Stats"), "e5", "b")
    calendar.keep_account("google", [Agenda("Cours", (_online(_event(5), "e5"), same_number))])
    before = _all(calendar)[0]
    calendar.replace_event(before, replace(before, title="Micro"))
    assert [event.title for event in _all(calendar)] == ["Micro", "Stats"]
    assert _all(calendar)[0].key == before.key
    calendar.replace_event(_all(calendar)[0], None)
    assert [event.title for event in _all(calendar)] == ["Stats"]


def test_an_event_of_a_file_is_changed_in_iris(calendar: PlannerCalendar) -> None:
    calendar.keep(Agenda("Cours", (_event(4), _event(4), _event(5))))
    calendar.keep(Agenda("Copie", (_event(4),)))
    # Trois fois le même, montré une seule fois : il part en une seule fois.
    first, second = _all(calendar)
    calendar.replace_event(first, None)
    assert _all(calendar) == (second,)
    moved = _event(20, title="Micro")
    calendar.replace_event(second, replace(moved, key=second.key))
    assert _all(calendar) == (replace(moved, key=second.key),)
    # Il reste dans son agenda, et part avec lui.
    assert calendar.agendas() == (("Cours", 1),)
    calendar.remove("Cours")
    assert _all(calendar) == ()


def test_an_event_added_in_iris_can_be_changed_and_removed(calendar: PlannerCalendar) -> None:
    calendar.keep(Agenda("Cours", (_event(5),)))
    calendar.add(_event(6, title="Dîner"))
    calendar.add(_event(7, title="Cinéma"))
    assert calendar.agendas() == ((OWN_AGENDA, 2), ("Cours", 1))
    dinner = _all(calendar)[1]
    assert dinner.key == EventKey(OWN_AGENDA, "", FILE_ACCOUNT)
    calendar.replace_event(dinner, replace(dinner, title="Dîner à deux"))
    assert [event.title for event in _all(calendar)] == ["Macro", "Dîner à deux", "Cinéma"]
    calendar.remove(OWN_AGENDA)
    assert [event.title for event in _all(calendar)] == ["Macro"]


def test_a_read_only_event_stays(calendar: PlannerCalendar) -> None:
    calendar.keep_account("google", [Agenda("Fériés", (_event(5),))])
    with pytest.raises(ValueError, match="lecture seule"):
        calendar.replace_event(_all(calendar)[0], None)
    assert len(_all(calendar)) == 1


def test_events_kept_by_an_older_iris_are_replaced(
    db: PlannerDb, calendar: PlannerCalendar
) -> None:
    with db.connection() as connection:
        connection.execute(
            "INSERT INTO events VALUES ('google', 'Cours', 'Vieux', '',"
            " '2027-01-05T09:00:00', '2027-01-05T10:00:00', 0)"
        )
    assert _all(calendar) == ()
    calendar.keep_account("google", ())
    with db.connection() as connection:
        assert connection.execute("SELECT COUNT(*) FROM events").fetchone() == (0,)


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
