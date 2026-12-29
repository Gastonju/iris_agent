"""Tests de la lecture et de l'écriture des fichiers d'agenda (module Planner)."""

from __future__ import annotations

import time
import zipfile
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from datetime import time as day_time
from pathlib import Path

import pytest
from icalendar import Calendar
from icalendar import Event as FileEvent

from modules.planner import calendar_file
from modules.planner.calendar_file import read_agendas, uid_of, write_dates
from modules.planner.task_list import Task
from shared.actions import MAX_DAYS_AHEAD
from shared.agenda import OWN_AGENDA, Event
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.task_kind import TaskKind

TODAY = date(2026, 12, 25)
PARIS = "TZID=Europe/Paris"


@pytest.fixture(autouse=True)
def _french() -> Iterator[None]:
    yield
    translator.set_language(DEFAULT_LANGUAGE)


def _vevent(*lines: str, uid: str = "1@google.com") -> str:
    return "\r\n".join(["BEGIN:VEVENT", f"UID:{uid}", *lines, "END:VEVENT", ""])


def _calendar(*events: str, name: str | None = "Cours") -> str:
    title = "" if name is None else f"X-WR-CALNAME:{name}\r\n"
    head = f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Google Inc//Test\r\n{title}"
    return head + "".join(events) + "END:VCALENDAR\r\n"


def _file(tmp_path: Path, text: str, name: str = "agenda.ics") -> Path:
    path = tmp_path / name
    path.write_bytes(text.encode())
    return path


def _events(tmp_path: Path, *events: str) -> tuple[Event, ...]:
    agendas = read_agendas(_file(tmp_path, _calendar(*events)), TODAY)
    return agendas[0].events if agendas else ()


def _written(path: Path) -> list[FileEvent]:
    return Calendar.from_ical(path.read_bytes()).events


def _utc(moment: datetime) -> datetime:
    """Instant d'une heure de l'ordinateur : les tests passent dans tous les fuseaux."""
    return moment.astimezone(UTC).replace(tzinfo=None)


def test_a_single_event_is_read(tmp_path: Path) -> None:
    (event,) = _events(
        tmp_path,
        _vevent(
            "DTSTART:20270118T080000Z",
            "DTEND:20270118T093000Z",
            "SUMMARY:Partiel de macro\\, amphi B\\nsujet long",
            "LOCATION:Amphi B",
        ),
    )
    assert event.title == "Partiel de macro, amphi B sujet long"
    assert event.place == "Amphi B"
    assert _utc(event.starts) == datetime(2027, 1, 18, 8)
    assert _utc(event.ends) == datetime(2027, 1, 18, 9, 30)
    assert not event.is_all_day


def test_a_whole_day_has_no_time_zone(tmp_path: Path) -> None:
    holidays, birthday = _events(
        tmp_path,
        _vevent("DTSTART;VALUE=DATE:20261219", "DTEND;VALUE=DATE:20270104", "SUMMARY:Vacances"),
        _vevent("DTSTART;VALUE=DATE:20270110", "SUMMARY:Anniversaire", uid="2"),
    )
    assert (holidays.starts, holidays.ends) == (datetime(2026, 12, 19), datetime(2027, 1, 4))
    assert (birthday.starts, birthday.ends) == (datetime(2027, 1, 10), datetime(2027, 1, 11))
    assert birthday.is_all_day


def test_a_weekly_class_keeps_its_hour_when_the_clocks_change(tmp_path: Path) -> None:
    events = _events(
        tmp_path,
        _vevent(
            f"DTSTART;{PARIS}:20270322T090000",
            f"DTEND;{PARIS}:20270322T103000",
            "RRULE:FREQ=WEEKLY;UNTIL=20270405T070000Z",
            "SUMMARY:Macro",
        ),
    )
    # Passage à l'heure d'été le 28 mars : 9 h à Paris, une heure plus tôt en UTC.
    # La dernière séance commence pile à la fin annoncée : elle compte.
    assert [_utc(event.starts) for event in events] == [
        datetime(2027, 3, 22, 8),
        datetime(2027, 3, 29, 7),
        datetime(2027, 4, 5, 7),
    ]


def test_classes_moved_cancelled_or_added_are_followed(tmp_path: Path) -> None:
    events = _events(
        tmp_path,
        _vevent(
            f"DTSTART;{PARIS}:20270104T090000",
            f"DTEND;{PARIS}:20270104T100000",
            "RRULE:FREQ=WEEKLY;COUNT=5",
            f"EXDATE;{PARIS}:20270111T090000",
            f"RDATE;{PARIS}:20270106T090000",
            "SUMMARY:Macro",
        ),
        _vevent(
            f"DTSTART;{PARIS}:20270119T140000",
            f"DTEND;{PARIS}:20270119T150000",
            "RECURRENCE-ID:20270118T080000Z",
            "SUMMARY:Macro (déplacé)",
        ),
        _vevent(
            f"DTSTART;{PARIS}:20270125T090000",
            f"RECURRENCE-ID;{PARIS}:20270125T090000",
            "STATUS:CANCELLED",
            "SUMMARY:Macro",
        ),
    )
    assert sorted((_utc(event.starts).day, event.title) for event in events) == [
        (1, "Macro"),
        (4, "Macro"),
        (6, "Macro"),
        (19, "Macro (déplacé)"),
    ]


def test_an_endless_class_stops_after_two_years(tmp_path: Path) -> None:
    line = "RRULE:FREQ=YEARLY"
    events = _events(tmp_path, _vevent("DTSTART;VALUE=DATE:19650301", line, "SUMMARY:Papi"))
    assert [event.starts.year for event in events] == [2026, 2027, 2028]


def test_a_last_day_without_an_hour_counts(tmp_path: Path) -> None:
    line = "RRULE:FREQ=DAILY;UNTIL=20270103"
    events = _events(tmp_path, _vevent("DTSTART:20270101T090000", line))
    assert [event.starts.day for event in events] == [1, 2, 3]


def test_old_and_faraway_events_are_left_out(tmp_path: Path) -> None:
    assert not _events(
        tmp_path, _vevent("DTSTART:20240101T090000Z"), _vevent("DTSTART:20400101T090000Z", uid="2")
    )


def test_a_damaged_event_does_not_lose_the_others(tmp_path: Path) -> None:
    events = _events(
        tmp_path,
        _vevent("SUMMARY:Sans date", uid="1"),
        _vevent("DTSTART:demain", uid="2"),
        _vevent("DTSTART:20270101T090000", "RRULE:FREQ=TRUC", uid="3"),
        _vevent("DTSTART:20270101T090000", "EXDATE:truc", uid="4"),
        _vevent("DTSTART:20270101T090000", "RRULE:FREQ=DAILY;INTERVAL=0;BYMONTH=2", uid="5"),
        _vevent("DTSTART:20270101T090000", "RRULE:FREQ=SECONDLY;BYMONTH=2", uid="6"),
        _vevent("DTSTART;TZID=Lune/Mer:20270101T090000", "SUMMARY:Reste", uid="7"),
        _vevent("DTSTART:20270102T090000", "DTEND:20270101T090000", "SUMMARY:Envers", uid="8"),
    )
    assert [event.title for event in events] == ["Reste", "Envers"]
    assert events[1].ends == events[1].starts


def test_tasks_of_iris_coming_back_are_not_shown_twice(tmp_path: Path) -> None:
    mine = _vevent("DTSTART;VALUE=DATE:20270118", uid="abc@iris-agent")
    friend = _vevent("DTSTART;VALUE=DATE:20270119", uid="def@iris-agent")
    (agenda,) = read_agendas(_file(tmp_path, _calendar(mine, friend)), TODAY, {"abc@iris-agent"})
    assert [event.starts.day for event in agenda.events] == [19]


@pytest.mark.parametrize("name", ["Cours S1.ics", "Cours S1 (2).ics"])
def test_an_agenda_without_a_name_takes_the_one_of_its_file(tmp_path: Path, name: str) -> None:
    text = "\ufeff" + _calendar(_vevent("DTSTART:20270101T090000"), name=None)
    (agenda,) = read_agendas(_file(tmp_path, text, name), TODAY)
    assert agenda.name == "Cours S1"


@pytest.mark.parametrize(
    ("file_name", "inside", "name"),
    [
        ("agenda.ics", OWN_AGENDA, "Ajoutés par Iris (2)"),
        ("agenda.ics", " AJOUTÉS  par iris\u200b ", "AJOUTÉS par iris (2)"),
        (f"{OWN_AGENDA}.ics", None, "Ajoutés par Iris (2)"),
        (f"{OWN_AGENDA} (1).ics", None, "Ajoutés par Iris (2)"),
        (" ajoutés par iris .ics", None, "ajoutés par iris (2)"),
        # Seul ce nom est pris : réimporté, un autre doit retrouver le sien.
        (" Cours .ics", None, " Cours "),
        (f"{OWN_AGENDA}.ics", "Cours", "Cours"),
        ("agenda.ics", f"{OWN_AGENDA} et moi", "Ajoutés par Iris et moi"),
        ("agenda.ics", "Iris", "Iris"),
    ],
)
def test_an_imported_agenda_never_takes_the_place_of_the_one_of_iris(
    tmp_path: Path, file_name: str, inside: str | None, name: str
) -> None:
    """Sous le même nom, il effacerait les évènements ajoutés par Iris, qui ne sont que là."""
    text = _calendar(_vevent("DTSTART:20270101T090000"), name=inside)
    (agenda,) = read_agendas(_file(tmp_path, text, file_name), TODAY)
    assert agenda.name == name


def test_the_zip_of_google_holds_several_agendas(tmp_path: Path) -> None:
    path = tmp_path / "moi@gmail.com.ical.zip"
    event = _vevent("DTSTART:20270101T090000")
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("moi@gmail.com.ics", _calendar(event, name="Perso"))
        archive.writestr("cours.ics", _calendar(event, event, name="Cours"))
        archive.writestr("vide.ics", _calendar(name="Vide"))
        archive.writestr("lisez-moi.txt", "rien")
    agendas = read_agendas(path, TODAY)
    assert [(agenda.name, len(agenda.events)) for agenda in agendas] == [("Perso", 1), ("Cours", 2)]


def test_a_file_that_is_not_an_agenda_is_refused(tmp_path: Path) -> None:
    for text in ("", "Bonjour", "%PDF-1.7", "BEGIN:VCALENDAR\r\npas une ligne\r\n"):
        with pytest.raises(ValueError):
            read_agendas(_file(tmp_path, text), TODAY)
    with pytest.raises(OSError):
        read_agendas(tmp_path / "absent.ics", TODAY)


def test_a_file_too_big_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(calendar_file, "_MAX_BYTES", 5_000)
    text = _calendar(_vevent("DTSTART:20270101T090000", f"DESCRIPTION:{'a' * 6_000}"))
    with pytest.raises(ValueError):
        read_agendas(_file(tmp_path, text), TODAY)
    path = tmp_path / "bombe.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("a.ics", text)
    assert path.stat().st_size < 5_000
    with pytest.raises(ValueError):
        read_agendas(path, TODAY)


def test_too_many_events_or_too_much_time_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    daily = _file(tmp_path, _calendar(_vevent("DTSTART:20270101T090000", "RRULE:FREQ=DAILY")))
    monkeypatch.setattr(calendar_file, "_MAX_EVENTS", 100)
    with pytest.raises(ValueError):
        read_agendas(daily, TODAY)
    monkeypatch.undo()
    assert read_agendas(daily, TODAY)
    monkeypatch.setattr(calendar_file, "_TIME_LIMIT_S", -1)
    with pytest.raises(ValueError):
        read_agendas(daily, TODAY)


def test_tasks_are_written_as_whole_days_for_google(tmp_path: Path) -> None:
    path = tmp_path / "iris.ics"
    now = datetime(2026, 12, 25, 12, tzinfo=UTC)
    tasks = [
        Task(1, "Macro, chapitre 4 ; exercices", TaskKind.HOMEWORK, date(2027, 1, 4), False, "a"),
        Task(2, "Examen de stats", TaskKind.EXAM, date(2027, 1, 31), False, "b"),
        Task(3, "Racheter de l'encre", TaskKind.TASK, date(2027, 1, 5), False, "c"),
        Task(4, "Sans date", TaskKind.TASK, None, False, "d"),
        Task(5, "Fini", TaskKind.TASK, date(2027, 1, 5), True, "e"),
    ]
    assert write_dates(path, tasks, [], now) == 3
    events = _written(path)
    assert [(e.uid, e.summary, e.start, e.end) for e in events] == [
        ("a", "Devoir : Macro, chapitre 4 ; exercices", date(2027, 1, 4), date(2027, 1, 5)),
        ("b", "Examen de stats", date(2027, 1, 31), date(2027, 2, 1)),
        ("c", "Racheter de l'encre", date(2027, 1, 5), date(2027, 1, 6)),
    ]
    # La journée reste libre pour qui veut inviter la personne.
    assert {event["TRANSP"] for event in events} == {"TRANSPARENT"}
    first_version = events[0].sequence
    write_dates(path, tasks, [], datetime(2026, 12, 25, 13, tzinfo=UTC))
    again = _written(path)
    assert first_version < again[0].sequence < 2**31


DINNER = Event(
    "Table : Chez Lina",
    "Lyon ; centre",
    datetime(2027, 1, 8, 20),
    datetime(2027, 1, 8, 22),
    False,
)


def test_events_are_written_in_universal_time(tmp_path: Path) -> None:
    path = tmp_path / "iris.ics"
    day_off = Event("Congé", "", datetime(2027, 1, 8), datetime(2027, 1, 9), True)
    over = replace(DINNER, title="Fini", ends=datetime(2027, 1, 8, 21))
    # Le dîner et le congé sont en cours.
    now = datetime(2027, 1, 8, 21).astimezone()
    assert write_dates(path, [], [DINNER, over, day_off], now) == 2
    dinner, holiday = _written(path)
    assert (dinner.summary, dinner["LOCATION"]) == (DINNER.title, DINNER.place)
    assert (dinner.start, dinner.end) == (DINNER.starts.astimezone(), DINNER.ends.astimezone())
    assert f"DTSTART:{DINNER.starts.astimezone(UTC):%Y%m%dT%H%M%SZ}" in path.read_text("utf-8")
    assert (holiday.start, holiday.end) == (date(2027, 1, 8), date(2027, 1, 9))
    assert "LOCATION" not in holiday
    assert "TRANSP" not in dinner and "TRANSP" not in holiday


def test_an_event_keeps_its_name_from_one_export_to_the_next(tmp_path: Path) -> None:
    path = tmp_path / "iris.ics"
    versions = []
    for hour in (12, 13):
        write_dates(path, [], [DINNER], datetime(2026, 12, 25, hour, tzinfo=UTC))
        (event,) = _written(path)
        # Écrit en toutes lettres : des agendas l'ont déjà importé sous ce nom.
        assert event.uid == "a11ad8bc-33f2-5949-9829-a3885bf5791f@iris-agent"
        versions.append(event.sequence)
    # De même : plus petit que celui déjà importé, un export serait ignoré.
    assert versions == [3_672_720, 3_672_780]
    others = [
        replace(DINNER, title="Table"),
        replace(DINNER, place=""),
        replace(DINNER, starts=datetime(2027, 1, 8, 19)),
        replace(DINNER, ends=datetime(2027, 1, 8, 23)),
        replace(DINNER, is_all_day=True),
    ]
    assert len({uid_of(event) for event in (DINNER, *others)}) == 6


def test_a_year_typed_wrong_does_not_block_the_export(tmp_path: Path) -> None:
    """Windows ne connaît pas l'heure universelle d'un jour de l'an 3027."""
    path = tmp_path / "iris.ics"
    wrong = replace(DINNER, starts=datetime(3027, 1, 8, 20), ends=datetime(3027, 1, 8, 22))
    assert write_dates(path, [], [wrong, DINNER], datetime(2026, 12, 25, tzinfo=UTC))
    assert DINNER.starts.astimezone() in [event.start for event in _written(path)]


def test_the_farthest_day_allowed_is_read_again(tmp_path: Path) -> None:
    path = tmp_path / "iris.ics"
    starts = datetime.combine(TODAY + timedelta(days=MAX_DAYS_AHEAD), day_time(23, 59))
    late = replace(DINNER, starts=starts, ends=starts + timedelta(hours=2))
    write_dates(path, [], [late], datetime(2026, 12, 25, 12, tzinfo=UTC))
    (agenda,) = read_agendas(path, TODAY)
    assert agenda.events == (late,)


def test_nothing_to_write_creates_no_file(tmp_path: Path) -> None:
    path = tmp_path / "iris.ics"
    undated = Task(1, "Un jour", TaskKind.TASK, None, False)
    assert write_dates(path, [undated], [DINNER], datetime(2027, 2, 1, tzinfo=UTC)) == 0
    assert not path.exists()


def test_a_big_agenda_is_read_quickly_enough(tmp_path: Path) -> None:
    events = [_vevent(f"DTSTART:202701{1 + n % 28:02}T090000", uid=str(n)) for n in range(1_000)]
    start = time.monotonic()
    assert len(_events(tmp_path, *events)) == 1_000
    assert time.monotonic() - start < 10
