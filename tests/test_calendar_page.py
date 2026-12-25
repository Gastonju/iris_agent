"""Tests de la page « Calendrier »."""

from __future__ import annotations

import ast
import inspect
import sqlite3
import time
from collections.abc import Callable, Iterator, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QWidget,
)

from shared.agenda import Agenda, Event
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import calendar_page
from shared.launcher.calendar_page import CalendarPage, hours_text, is_on
from shared.launcher.home_window import SCREEN_CALENDAR, SCREEN_HOME, SCREEN_TODO, HomeWindow
from shared.launcher.todo_page import TodoPage
from shared.task_kind import TaskKind
from shared.ui_theme.theme import THEMES, theme_manager
from tests.test_todo_page import FakeTodo, Item

TODAY = date(2026, 12, 25)
YES, NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No


class FakeCalendar:
    """Agendas en mémoire, qui peuvent tomber en panne."""

    def __init__(self, *agendas: Agenda) -> None:
        self.kept = {agenda.name: agenda.events for agenda in agendas}
        self.in_file: Sequence[Agenda] | Exception = ()
        self.exported: list[Path] = []
        self.count = 2
        self.is_broken = False

    def events(self, first: date, last: date) -> list[Event]:
        self._check()
        found = [event for events in self.kept.values() for event in events]
        return [e for e in found if e.starts.date() <= last and e.ends.date() >= first]

    def agendas(self) -> list[tuple[str, int]]:
        self._check()
        return [(name, len(events)) for name, events in self.kept.items()]

    def read_file(self, path: Path) -> Sequence[Agenda]:
        if isinstance(self.in_file, Exception):
            raise self.in_file
        return self.in_file

    def keep(self, agenda: Agenda) -> None:
        self._check()
        self.kept[agenda.name] = agenda.events

    def remove(self, name: str) -> None:
        self._check()
        del self.kept[name]

    def export(self, path: Path) -> int:
        if path.name == "refuse.ics":
            raise PermissionError
        self.exported.append(path)
        return self.count

    def _check(self) -> None:
        if self.is_broken:
            raise sqlite3.OperationalError("database or disk is full")


_windows: list[QScrollArea] = []


@pytest.fixture(autouse=True)
def _clean(qt_app: QApplication) -> Iterator[None]:
    yield
    translator.set_language(DEFAULT_LANGUAGE)
    for window in _windows:
        window.deleteLater()
    _windows.clear()


def _event(start: datetime, hours: float = 1.5, title: str = "Macro", place: str = "") -> Event:
    return Event(title, place, start, start + timedelta(hours=hours), False)


def _days(first: date, count: int, title: str) -> Event:
    start = datetime(first.year, first.month, first.day)
    return Event(title, "", start, start + timedelta(days=count), True)


def _page(
    calendar: FakeCalendar, todo: FakeTodo | None = None, on_add: Callable[[date], None] = print
) -> CalendarPage:
    page = CalendarPage(
        theme_manager.current, calendar, todo or FakeTodo(), on_add, today=lambda: TODAY
    )
    window = QScrollArea()
    window.setWidget(page)
    _windows.append(window)
    return page


def _click(root: QWidget, text: str) -> None:
    # Les anciennes lignes attendent leur suppression : elles sont masquées.
    buttons = root.findChildren(QPushButton)
    next(b for b in buttons if b.text() == text and b.isVisibleTo(root)).click()


def _texts(root: QWidget) -> list[str]:
    return [label.text() for label in root.findChildren(QLabel) if label.isVisibleTo(root)]


def _lines(page: CalendarPage, day: date) -> list[str]:
    cell = next(cell for cell in page._cells if cell._day == day)
    return [line.text for line in cell._lines]


def _import(page: CalendarPage, monkeypatch: pytest.MonkeyPatch, name: str = "a.ics") -> None:
    """Choisit un fichier, et attend la fin de sa lecture."""
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (name, ""))
    _click(page, "Importer un agenda")
    limit = time.monotonic() + 5
    while not page._import_button.isEnabled() and time.monotonic() < limit:
        QApplication.processEvents()
    assert page._import_button.isEnabled()


def _answer(monkeypatch: pytest.MonkeyPatch, answer: QMessageBox.StandardButton) -> list[str]:
    asked: list[str] = []

    def _question(_parent: object, _title: str, text: str) -> QMessageBox.StandardButton:
        asked.append(text)
        return answer

    monkeypatch.setattr(QMessageBox, "question", _question)
    return asked


# ─── Jours et heures ───


def test_an_event_is_shown_on_each_of_its_days() -> None:
    holidays = _days(date(2026, 12, 24), 2, "Vacances")
    assert [is_on(holidays, date(2026, 12, day)) for day in (23, 24, 25, 26)] == [
        False,
        True,
        True,
        False,
    ]
    night = _event(datetime(2026, 12, 25, 22), hours=2)
    assert is_on(night, TODAY) and not is_on(night, TODAY + timedelta(days=1))
    reminder = _event(datetime(2026, 12, 25), hours=0)
    assert is_on(reminder, TODAY) and not is_on(reminder, TODAY - timedelta(days=1))


def test_hours_say_what_happens_on_the_day() -> None:
    tomorrow = TODAY + timedelta(days=1)
    party = _event(datetime(2026, 12, 25, 20), hours=6)
    camp = _event(datetime(2026, 12, 24, 20), hours=48)
    assert hours_text(_event(datetime(2026, 12, 25, 9)), TODAY) == "09:00 – 10:30"
    assert hours_text(_event(datetime(2026, 12, 25, 9), hours=0), TODAY) == "09:00"
    assert hours_text(party, TODAY) == "à partir de 20:00"
    assert hours_text(party, tomorrow) == "jusqu'à 02:00"
    assert hours_text(camp, TODAY) == "Toute la journée"
    assert hours_text(_days(TODAY, 1, "Noël"), TODAY) == "Toute la journée"


# ─── Mois ───


def test_the_month_shows_tasks_and_events() -> None:
    todo = FakeTodo(
        Item(1, "Partiel", TaskKind.EXAM, TODAY),
        Item(2, "Sans date"),
        Item(3, "Loin", due=date.max),
    )
    course = _event(datetime(2026, 12, 25, 9), title="", place="Amphi B")
    page = _page(FakeCalendar(Agenda("Cours", (course, _days(TODAY, 1, "Noël")))), todo)
    assert _lines(page, TODAY) == ["Partiel", "Noël", "09:00 Sans titre"]
    assert _lines(page, date(2026, 12, 24)) == []
    shown = _texts(page)
    assert {"Décembre 2026", "Vendredi 25 décembre 2026", "Examen", "Amphi B"} <= set(shown)
    assert page._cells[0]._day == date(2026, 11, 30)
    assert [cell._day for cell in page._cells if cell.is_today or cell.isChecked()] == [TODAY]


def test_moving_between_months_and_days() -> None:
    page = _page(FakeCalendar(Agenda("Cours", (_event(datetime(2027, 1, 12, 9)),))))
    _click(page, "›")
    assert "Janvier 2027" in _texts(page) and "Vendredi 1 janvier 2027" in _texts(page)
    next(cell for cell in page._cells if cell._day == date(2027, 1, 12)).click()
    assert "Mardi 12 janvier 2027" in _texts(page) and "Macro" in _texts(page)
    _click(page, "Aujourd'hui")
    assert "Vendredi 25 décembre 2026" in _texts(page)
    _click(page, "‹")
    assert "Novembre 2026" in _texts(page) and "Rien ce jour-là." in _texts(page)
    for _ in range(14):
        _click(page, "›")
    assert "Janvier 2028" in _texts(page)


def test_adding_on_the_chosen_day() -> None:
    chosen: list[date] = []
    page = _page(FakeCalendar(), on_add=chosen.append)
    next(cell for cell in page._cells if cell._day == date(2026, 12, 30)).click()
    _click(page, "Ajouter ce jour-là")
    assert chosen == [date(2026, 12, 30)]


def test_a_full_day_is_drawn_and_read_aloud() -> None:
    todo = FakeTodo(*(Item(n, f"Tâche {n}", due=TODAY) for n in range(9)))
    page = _page(FakeCalendar(), todo)
    page.resize(700, 1_000)
    assert not page.grab().isNull()
    cell = next(cell for cell in page._cells if cell.is_today)
    assert cell.accessibleName().startswith("vendredi 25 décembre, Tâche 0, Tâche 1")


# ─── Fichiers ───


def test_importing_an_agenda(monkeypatch: pytest.MonkeyPatch) -> None:
    calendar = FakeCalendar()
    calendar.in_file = [Agenda("Cours", (_event(datetime(2026, 12, 25, 9)),))]
    asked = _answer(monkeypatch, NO)
    page = _page(calendar)
    _import(page, monkeypatch)
    assert _lines(page, TODAY) == ["09:00 Macro"]
    assert {"Évènements importés : 1.", "Cours", "Évènements : 1"} <= set(_texts(page))
    assert asked == []


@pytest.mark.parametrize("answer", [YES, NO])
def test_replacing_an_agenda_asks_first(
    monkeypatch: pytest.MonkeyPatch, answer: QMessageBox.StandardButton
) -> None:
    calendar = FakeCalendar(Agenda("Cours", (_event(datetime(2026, 12, 25, 9)),)))
    calendar.in_file = [Agenda("Cours", ()), Agenda("Perso", ())]
    asked = _answer(monkeypatch, answer)
    _import(_page(calendar), monkeypatch)
    assert asked == ["Déjà importé : « Cours ». Remplacer par ce fichier ?"]
    assert (calendar.kept["Cours"] == ()) is ("Perso" in calendar.kept) is (answer is YES)


def test_a_file_without_a_useful_event_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    calendar = FakeCalendar()
    page = _page(calendar)
    _import(page, monkeypatch)
    assert calendar_page._NOTHING_IN_FILE in _texts(page)


def test_an_unreadable_file_never_reaches_a_log(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    calendar = FakeCalendar()
    calendar.in_file = ValueError("Rendez-vous médical")
    page = _page(calendar)
    _import(page, monkeypatch, "secret.ics")
    assert calendar_page._UNREADABLE_FILE in _texts(page)
    assert "médical" not in caplog.text and "secret" not in caplog.text


def test_closing_the_window_of_choice_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    calendar = FakeCalendar()
    page = _page(calendar)
    _import(page, monkeypatch, "")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: ("", ""))
    _click(page, "Exporter mes dates")
    assert calendar.exported == [] and not page._message.isVisibleTo(page)


def test_removing_an_agenda_asks_first(monkeypatch: pytest.MonkeyPatch) -> None:
    calendar = FakeCalendar(Agenda("Cours", (_event(datetime(2026, 12, 25, 9)),)))
    page = _page(calendar)
    _answer(monkeypatch, NO)
    _click(page, "Retirer")
    assert "Cours" in calendar.kept
    _answer(monkeypatch, YES)
    _click(page, "Retirer")
    assert calendar.kept == {} and _lines(page, TODAY) == []


def test_exporting_says_what_to_do_next(monkeypatch: pytest.MonkeyPatch) -> None:
    calendar = FakeCalendar()
    page = _page(calendar)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: ("Iris.ics", ""))
    _click(page, "Exporter mes dates")
    assert calendar.exported == [Path("Iris.ics")]
    assert any(text.startswith("Dates exportées : 2.") for text in _texts(page))
    calendar.count = 0
    _click(page, "Exporter mes dates")
    assert any(text.startswith("Aucune date à exporter") for text in _texts(page))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: ("refuse.ics", ""))
    _click(page, "Exporter mes dates")
    assert calendar_page._NOT_EXPORTED in _texts(page)


# ─── Pannes ───


def test_a_full_disk_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    calendar = FakeCalendar(Agenda("Cours", (_event(datetime(2026, 12, 25, 9)),)))
    page = _page(calendar)
    _answer(monkeypatch, YES)
    monkeypatch.setattr(calendar, "remove", _full_disk)
    _click(page, "Retirer")
    assert calendar_page._NOT_SAVED in _texts(page) and "Cours" in _texts(page)


def _full_disk(_name: str) -> None:
    raise sqlite3.OperationalError("database or disk is full")


def test_a_damaged_calendar_still_opens() -> None:
    calendar = FakeCalendar()
    calendar.is_broken = True
    page = _page(calendar)
    assert any(text.startswith("Iris n'arrive pas à lire ton calendrier") for text in _texts(page))


# ─── Dans la fenêtre d'Iris ───


def test_the_window_keeps_the_month_and_fills_the_task_form() -> None:
    window = HomeWindow(todo=FakeTodo(), calendar=FakeCalendar())
    window._navigate(SCREEN_CALENDAR)
    page = window.findChildren(CalendarPage)[-1]
    _click(page, "›")
    window._refresh_live_data()
    assert window.findChildren(CalendarPage)[-1] is page
    _click(page, "Ajouter ce jour-là")
    assert window._active_screen == SCREEN_TODO
    assert window.findChildren(TodoPage)[-1]._chosen_date() == page._day
    window._navigate(SCREEN_HOME)
    window._navigate(SCREEN_TODO)
    assert window.findChildren(TodoPage)[-1]._chosen_date() is None


def test_without_a_calendar_the_window_has_no_such_page() -> None:
    window = HomeWindow(todo=FakeTodo())
    window._navigate(SCREEN_CALENDAR)
    assert window.findChildren(CalendarPage) == []


@pytest.mark.parametrize("theme", list(THEMES.values()), ids=list(THEMES))
def test_the_page_opens_in_every_theme(theme: object) -> None:
    calendar = FakeCalendar(Agenda("Cours", (_event(datetime(2026, 12, 25, 9)),)))
    todo = FakeTodo(Item(1, "Devoir", TaskKind.HOMEWORK, TODAY))
    page = CalendarPage(theme, calendar, todo, print, today=lambda: TODAY)  # type: ignore[arg-type]
    assert not page.grab().isNull()


def test_every_text_of_the_page_is_translated() -> None:
    calls = [node for node in ast.walk(ast.parse(inspect.getsource(calendar_page)))]
    texts = {
        call.args[0].value
        for call in calls
        if isinstance(call, ast.Call)
        and (getattr(call.func, "id", "") == "tr" or getattr(call.func, "attr", "") == "_say")
        and isinstance(call.args[0], ast.Constant)
    }
    texts |= {
        value
        for name, value in vars(calendar_page).items()
        if name.isupper() and isinstance(value, str) and name != "_EXPORT_NAME"
    }
    texts |= {"Mois précédent", "Mois suivant", "Aujourd'hui"}
    texts |= {"Aucune date à exporter : note d'abord un devoir."}
    assert len(texts) > 20
    assert texts <= set(_EN_TRANSLATIONS), texts - set(_EN_TRANSLATIONS)
