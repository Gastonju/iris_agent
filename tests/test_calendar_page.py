"""Tests de la page « Calendrier »."""

from __future__ import annotations

import ast
import inspect
import sqlite3
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QPushButton,
    QScrollArea,
    QWidget,
)

from shared.agenda import (
    FILE_ACCOUNT,
    OWN_AGENDA,
    Account,
    AccountStatus,
    Agenda,
    Event,
    EventKey,
    EventProblem,
)
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import calendar_page, todo_page
from shared.launcher.calendar_page import CalendarPage, hours_text, is_on
from shared.launcher.home_window import SCREEN_CALENDAR, SCREEN_HOME, SCREEN_TODO, HomeWindow
from shared.launcher.todo_page import TodoItem, TodoPage
from shared.task_kind import TaskKind
from shared.ui_theme.theme import THEMES, theme_manager
from tests.test_todo_page import FakeTodo, Item

TODAY = date(2026, 12, 25)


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

    def replace_event(self, before: Event, after: Event | None) -> None:
        self._check()
        for name, events in self.kept.items():
            changed = [after if event == before else event for event in events]
            self.kept[name] = tuple(event for event in changed if event is not None)

    def export(self, path: Path) -> int:
        if path.name == "refuse.ics":
            raise PermissionError
        self.exported.append(path)
        return self.count

    def _check(self) -> None:
        if self.is_broken:
            raise sqlite3.OperationalError("database or disk is full")


class FakeAccounts(QObject):
    """Comptes en ligne, sans Internet."""

    changed = Signal()
    event_changed = Signal(object)

    def __init__(self, *accounts: Account) -> None:
        super().__init__()
        self.sent: list[tuple[Event, Event | None]] = []
        self.known = {account.key: account for account in accounts}
        self.asked: list[str] = []
        self.is_broken = False

    def accounts(self) -> list[Account]:
        return list(self.known.values())

    def refresh(self) -> None:
        self.asked.append("refresh")

    def connect_account(self, key: str) -> None:
        self.asked.append(f"connect {key}")
        self.become(key, AccountStatus.SIGNING_IN)

    def cancel(self, key: str) -> None:
        self.asked.append(f"cancel {key}")
        self.become(key, AccountStatus.SIGNED_OUT)

    def disconnect_account(self, key: str) -> None:
        if self.is_broken:
            raise sqlite3.OperationalError("database or disk is full")
        self.asked.append(f"disconnect {key}")
        self.become(key, AccountStatus.SIGNED_OUT)

    def change_event(self, before: Event, after: Event | None) -> None:
        self.sent.append((before, after))

    def become(self, key: str, status: AccountStatus) -> None:
        """Change l'état d'un compte, et prévient la page."""
        self.known[key] = Account(key, self.known[key].name, status)
        self.changed.emit()


GOOGLE = Account("google", "Google Agenda", AccountStatus.SIGNED_OUT)
OUTLOOK = Account("outlook", "Outlook", AccountStatus.SIGNED_OUT)
CONNECTED = Account(
    "google",
    "Google Agenda",
    AccountStatus.READY,
    "lea@example.com",
    datetime(2026, 12, 25, 14, 5),
)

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
    calendar: FakeCalendar,
    todo: FakeTodo | None = None,
    on_form: Callable[[date | TodoItem], None] = print,
    accounts: FakeAccounts | None = None,
) -> CalendarPage:
    theme, tasks = theme_manager.current, todo or FakeTodo()
    page = CalendarPage(theme, calendar, tasks, on_form, today=lambda: TODAY, accounts=accounts)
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


def _answer(monkeypatch: pytest.MonkeyPatch, agreed: bool) -> list[str]:
    asked: list[str] = []

    def _confirm(_parent: object, _title: str, question: str, *_: str, **__: bool) -> bool:
        asked.append(question)
        return agreed

    for page in (calendar_page, todo_page):
        monkeypatch.setattr(page, "confirm", _confirm)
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


@pytest.mark.parametrize("is_synced", [False, True])
def test_an_open_page_follows_midnight(is_synced: bool) -> None:
    page = _page(FakeCalendar())
    page._today = lambda: date(2027, 1, 1)
    if is_synced:
        # Un compte vient de se synchroniser : la page s'est déjà remise à jour.
        page._show()
    page.follow_day()
    assert "Vendredi 1 janvier 2027" in _texts(page)
    assert [c._day for c in page._cells if c.is_today or c.isChecked()] == [date(2027, 1, 1)]


def test_midnight_does_not_leave_the_chosen_day() -> None:
    page, chosen = _page(FakeCalendar()), date(2026, 12, 30)
    next(cell for cell in page._cells if cell._day == chosen).click()
    page._today = lambda: date(2026, 12, 26)
    page.follow_day()
    assert [cell._day for cell in page._cells if cell.isChecked()] == [chosen]
    assert [cell._day for cell in page._cells if cell.is_today] == [date(2026, 12, 26)]


def test_adding_or_changing_a_task_opens_the_form() -> None:
    asked: list[date | TodoItem] = []
    day = date(2026, 12, 30)
    task = Item(1, "Rendre le TD", TaskKind.HOMEWORK, day)
    page = _page(FakeCalendar(), FakeTodo(task), asked.append)
    next(cell for cell in page._cells if cell._day == day).click()
    _click(page, "Ajouter une tâche")
    _click(page, "Modifier")
    assert asked == [day, task]


def test_a_task_is_ticked_from_its_day() -> None:
    todo = FakeTodo(Item(1, "Lire", due=TODAY))
    page = _page(FakeCalendar(), todo)
    _click(page, "")
    assert todo.items[0].is_done
    _click(page, "✓")
    assert not todo.items[0].is_done


def test_a_task_is_deleted_from_its_day(monkeypatch: pytest.MonkeyPatch) -> None:
    todo = FakeTodo(Item(1, "Lire", due=TODAY), Item(2, "Écrire", due=TODAY))
    page = _page(FakeCalendar(), todo)
    asked = _answer(monkeypatch, False)
    _click(page, "Supprimer")
    assert asked == ["Supprimer « Lire » ? Tu ne pourras pas la retrouver."]
    assert _lines(page, TODAY) == ["Lire", "Écrire"]
    _answer(monkeypatch, True)
    _click(page, "Supprimer")
    assert _lines(page, TODAY) == ["Écrire"] and "Lire" not in _texts(page)
    todo.is_broken = True
    _click(page, "Supprimer")
    assert calendar_page._NOT_SAVED in _texts(page)


COURSE = replace(_event(datetime(2026, 12, 25, 9)), key=EventKey("a", "1", "google"))


def _buttons(page: CalendarPage) -> set[str]:
    return {b.text() for b in page.findChildren(QPushButton) if b.isVisibleTo(page)}


@pytest.mark.parametrize(
    ("event", "account"),
    [
        # Agenda en lecture seule.
        (replace(COURSE, key=None), CONNECTED),
        # Accès perdu : il ne passerait pas.
        (COURSE, replace(CONNECTED, status=AccountStatus.EXPIRED)),
        (COURSE, None),
    ],
)
def test_an_event_that_cannot_be_changed_has_no_button(
    event: Event, account: Account | None
) -> None:
    accounts = None if account is None else FakeAccounts(account)
    page = _page(FakeCalendar(Agenda("Cours", (event,))), accounts=accounts)
    assert "Macro" in _texts(page) and not _buttons(page) & {"Modifier", "Supprimer"}


def test_an_online_event_is_deleted_from_its_day(monkeypatch: pytest.MonkeyPatch) -> None:
    accounts, calendar = FakeAccounts(CONNECTED), FakeCalendar(Agenda("Cours", (COURSE,)))
    page = _page(calendar, accounts=accounts)
    asked = _answer(monkeypatch, False)
    _click(page, "Supprimer")
    assert "« Macro »" in asked[0] and "Google Agenda" in asked[0] and "{" not in asked[0]
    assert accounts.sent == []
    _answer(monkeypatch, True)
    _click(page, "Supprimer")
    assert accounts.sent == [(COURSE, None)]
    # Il reste là tant que Google n'a pas répondu.
    assert {"Macro", "Envoi à Google Agenda…"} <= set(_texts(page))
    calendar.kept["Cours"] = ()
    accounts.event_changed.emit(None)
    assert "Rien ce jour-là." in _texts(page) and "Envoi à Google Agenda…" not in _texts(page)


def test_an_online_event_is_changed_from_its_day(monkeypatch: pytest.MonkeyPatch) -> None:
    accounts = FakeAccounts(CONNECTED)
    page = _page(FakeCalendar(Agenda("Cours", (COURSE,))), accounts=accounts)
    for wanted in (None, COURSE):
        monkeypatch.setattr(calendar_page, "ask_event", lambda *_, wanted=wanted: wanted)
        _click(page, "Modifier")
    # Annulé, puis enregistré sans rien changer.
    assert accounts.sent == []
    wanted = replace(COURSE, title="Micro")
    monkeypatch.setattr(calendar_page, "ask_event", lambda *_: wanted)
    _click(page, "Modifier")
    assert accounts.sent == [(COURSE, wanted)]


def test_the_user_knows_that_guests_will_get_a_mail(monkeypatch: pytest.MonkeyPatch) -> None:
    meeting = replace(COURSE, title="Projet", tells_guests=True)
    accounts = FakeAccounts(CONNECTED)
    page = _page(FakeCalendar(Agenda("Perso", (meeting,))), accounts=accounts)
    said: list[str] = []
    monkeypatch.setattr(
        calendar_page, "ask_event", lambda _page, _event, consequence: said.append(consequence)
    )
    _click(page, "Modifier")
    asked = _answer(monkeypatch, False)
    _click(page, "Supprimer")
    for text in said + asked:
        assert "invités" in text and "un mail de Google Agenda" in text and "{" not in text
    assert len(said + asked) == 2 and "« Projet »" in asked[0]
    # Rien ne part sans son accord.
    assert accounts.sent == []


def test_an_event_of_a_file_changes_only_in_iris(monkeypatch: pytest.MonkeyPatch) -> None:
    course = replace(COURSE, key=EventKey("Cours", "", FILE_ACCOUNT))
    accounts, calendar = FakeAccounts(CONNECTED), FakeCalendar(Agenda("Cours", (course,)))
    page = _page(calendar, accounts=accounts)
    said: list[str] = []

    def _ask(_page: object, event: Event, consequence: str) -> Event:
        said.append(consequence)
        return replace(event, title="Micro")

    monkeypatch.setattr(calendar_page, "ask_event", _ask)
    _click(page, "Modifier")
    assert said == [calendar_page._ONLY_IN_IRIS] and _lines(page, TODAY) == ["09:00 Micro"]
    asked = _answer(monkeypatch, True)
    _click(page, "Supprimer")
    assert "seulement d'Iris" in asked[0]
    assert _lines(page, TODAY) == [] and accounts.sent == []


def test_a_full_disk_while_changing_an_event_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    course = replace(COURSE, key=EventKey("Cours", "", FILE_ACCOUNT))
    calendar = FakeCalendar(Agenda("Cours", (course,)))
    page = _page(calendar)
    _answer(monkeypatch, True)
    monkeypatch.setattr(calendar, "replace_event", _full_disk)
    _click(page, "Supprimer")
    assert calendar_page._NOT_SAVED in _texts(page) and "Macro" in _texts(page)


@pytest.mark.parametrize("problem", EventProblem)
def test_a_change_that_fails_is_said_until_another_day(problem: EventProblem) -> None:
    accounts = FakeAccounts(CONNECTED)
    page = _page(FakeCalendar(Agenda("Cours", (COURSE,))), accounts=accounts)
    accounts.event_changed.emit(problem)
    text = calendar_page._PROBLEM_TEXTS[problem]
    assert text in _texts(page)
    page._cells[0].click()
    assert text not in _texts(page)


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
    asked = _answer(monkeypatch, False)
    page = _page(calendar)
    _import(page, monkeypatch)
    assert _lines(page, TODAY) == ["09:00 Macro"]
    assert {"Évènements importés : 1.", "Cours", "Évènements : 1"} <= set(_texts(page))
    assert asked == []


@pytest.mark.parametrize("agreed", [True, False])
def test_replacing_an_agenda_asks_first(monkeypatch: pytest.MonkeyPatch, agreed: bool) -> None:
    calendar = FakeCalendar(Agenda("Cours", (_event(datetime(2026, 12, 25, 9)),)))
    calendar.in_file = [Agenda("Cours", ()), Agenda("Perso", ())]
    asked = _answer(monkeypatch, agreed)
    _import(_page(calendar), monkeypatch)
    assert asked == ["Déjà importé : « Cours ». Remplacer par ce fichier ?"]
    assert (calendar.kept["Cours"] == ()) is ("Perso" in calendar.kept) is agreed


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
    _answer(monkeypatch, False)
    _click(page, "Retirer")
    assert "Cours" in calendar.kept
    _answer(monkeypatch, True)
    _click(page, "Retirer")
    assert calendar.kept == {} and _lines(page, TODAY) == []


def test_the_events_added_by_iris_are_gone_for_good(monkeypatch: pytest.MonkeyPatch) -> None:
    events = (_event(datetime(2026, 12, 25, 9)),)
    calendar = FakeCalendar(Agenda(OWN_AGENDA, events), Agenda("Perso", events))
    translator.set_language("en")
    page = _page(calendar)
    asked: list[tuple[str, str, bool]] = []

    def _confirm(*said: object, is_final: bool = False) -> bool:
        asked.append((str(said[2]), str(said[3]), is_final))
        return True

    monkeypatch.setattr(calendar_page, "confirm", _confirm)
    # Aucun fichier ne les rendrait : la question le dit, et son bouton est rouge.
    _click(page, "Erase")
    question = "Erase the events added by Iris? They only exist on this PC."
    assert asked == [(question, "Erase", True)] and list(calendar.kept) == ["Perso"]
    _click(page, "Remove")
    question = "Remove “Perso” from the calendar? You can import it again."
    assert asked[1:] == [(question, "Remove", False)] and calendar.kept == {}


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


# ─── Comptes en ligne ───


def _height_of(page: CalendarPage, text: str) -> int:
    page.resize(900, 1_400)
    layout = page.layout()
    assert layout is not None
    layout.activate()
    label = next(x for x in page.findChildren(QLabel) if x.text() == text and x.isVisibleTo(page))
    return label.mapTo(page, label.rect().topLeft()).y()


def test_connecting_an_account(monkeypatch: pytest.MonkeyPatch) -> None:
    accounts, calendar = FakeAccounts(GOOGLE, OUTLOOK), FakeCalendar()
    page = _page(calendar, accounts=accounts)
    # Rien à lire encore : la proposition passe avant le mois.
    assert _height_of(page, "MES COMPTES") < _height_of(page, "Décembre 2026")
    assert accounts.asked == ["refresh"]
    _click(page, "Se connecter")
    assert accounts.asked[-1] == "connect google"
    assert "Termine la connexion dans ton navigateur." in _texts(page)
    _click(page, "Annuler")
    assert accounts.asked[-1] == "cancel google"
    calendar.kept["En ligne"] = (_event(datetime(2026, 12, 25, 9)),)
    accounts.known["google"] = CONNECTED
    accounts.changed.emit()
    assert _lines(page, TODAY) == ["09:00 Macro"]
    assert "lea@example.com · À jour à 14:05" in _texts(page)
    assert _height_of(page, "MES COMPTES") > _height_of(page, "Décembre 2026")
    # Outlook reste proposé.
    _click(page, "Se connecter")
    assert accounts.asked[-1] == "connect outlook"


@pytest.mark.parametrize("agreed", [True, False])
def test_disconnecting_asks_first(monkeypatch: pytest.MonkeyPatch, agreed: bool) -> None:
    accounts = FakeAccounts(CONNECTED)
    page = _page(FakeCalendar(), accounts=accounts)
    asked = _answer(monkeypatch, agreed)
    _click(page, "Se déconnecter")
    assert len(asked) == 1 and "Google Agenda" in asked[0] and "{" not in asked[0]
    assert ("disconnect google" in accounts.asked) is agreed
    assert ("Pas connecté" in _texts(page)) is agreed


def test_a_second_account_can_be_added(monkeypatch: pytest.MonkeyPatch) -> None:
    free = Account("google-2", "Google Agenda", AccountStatus.SIGNED_OUT)
    accounts = FakeAccounts(CONNECTED, free, OUTLOOK)
    page = _page(FakeCalendar(), accounts=accounts)
    assert calendar_page._ONE_GETS_TASKS not in _texts(page)
    _click(page, "Ajouter un compte")
    assert accounts.asked[-1] == "connect google-2"
    accounts.known["google-2"] = replace(CONNECTED, key="google-2", owner="lea@ecole.example")
    accounts.changed.emit()
    assert calendar_page._ONE_GETS_TASKS in _texts(page)
    assert "lea@ecole.example · À jour à 14:05" in _texts(page)
    # La question dit de quel compte il s'agit.
    asked = _answer(monkeypatch, False)
    _click(page, "Se déconnecter")
    assert "lea@example.com" in asked[0]


def test_a_full_disk_while_disconnecting_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    accounts = FakeAccounts(CONNECTED)
    accounts.is_broken = True
    page = _page(FakeCalendar(), accounts=accounts)
    _answer(monkeypatch, True)
    _click(page, "Se déconnecter")
    assert calendar_page._NOT_SAVED in _texts(page)


@pytest.mark.parametrize("status", AccountStatus)
def test_every_state_is_said_with_a_way_out(status: AccountStatus) -> None:
    accounts = FakeAccounts(GOOGLE)
    page = _page(FakeCalendar(), accounts=accounts)
    accounts.become("google", status)
    assert calendar_page._STATUS_TEXTS[status] in _texts(page)
    buttons = {b.text() for b in page.findChildren(QPushButton) if b.isVisibleTo(page)}
    assert len(buttons & {"Se connecter", "Annuler", "Se déconnecter"}) == 1


def test_without_any_service_nothing_is_offered() -> None:
    page = _page(FakeCalendar(), accounts=FakeAccounts())
    assert "MES COMPTES" not in _texts(page) and "Mes comptes" not in _texts(_page(FakeCalendar()))


def test_an_account_can_change_after_leaving_the_page() -> None:
    accounts = FakeAccounts(GOOGLE)
    window = HomeWindow(todo=FakeTodo(), calendar=FakeCalendar(), agenda_accounts=accounts)
    window._navigate(SCREEN_CALENDAR)
    assert "MES COMPTES" in _texts(window.findChildren(CalendarPage)[-1])
    window._navigate(SCREEN_HOME)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert window.findChildren(CalendarPage) == []
    accounts.become("google", AccountStatus.LATE)
    assert accounts.asked == ["refresh"]


# ─── Pannes ───


def test_a_full_disk_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    calendar = FakeCalendar(Agenda("Cours", (_event(datetime(2026, 12, 25, 9)),)))
    page = _page(calendar)
    _answer(monkeypatch, True)
    monkeypatch.setattr(calendar, "remove", _full_disk)
    _click(page, "Retirer")
    assert calendar_page._NOT_SAVED in _texts(page) and "Cours" in _texts(page)


def _full_disk(*_: object) -> None:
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
    _click(page, "Ajouter une tâche")
    assert window._active_screen == SCREEN_TODO
    assert window.findChildren(TodoPage)[-1]._chosen_date() == page._day
    window._navigate(SCREEN_HOME)
    window._navigate(SCREEN_TODO)
    assert window.findChildren(TodoPage)[-1]._chosen_date() is None


def test_a_task_of_the_calendar_is_changed_in_the_form() -> None:
    task = Item(1, "Partiel", TaskKind.EXAM, date.today())
    todo = FakeTodo(task)
    window = HomeWindow(todo=todo, calendar=FakeCalendar())
    window._navigate(SCREEN_CALENDAR)
    _click(window.findChildren(CalendarPage)[-1], "Modifier")
    page = window.findChildren(TodoPage)[-1]
    assert page._title.text() == "Partiel"
    page._title.setText("Partiel de stats")
    _click(page, "Enregistrer")
    assert todo.items == [replace(task, title="Partiel de stats")]


def test_without_a_calendar_the_window_has_no_such_page() -> None:
    window = HomeWindow(todo=FakeTodo())
    window._navigate(SCREEN_CALENDAR)
    assert window.findChildren(CalendarPage) == []


@pytest.mark.parametrize("theme", list(THEMES.values()), ids=list(THEMES))
def test_the_page_opens_in_every_theme(theme: object) -> None:
    calendar = FakeCalendar(Agenda("Cours", (_event(datetime(2026, 12, 25, 9)),)))
    todo = FakeTodo(Item(1, "Devoir", TaskKind.HOMEWORK, TODAY))
    for accounts in (FakeAccounts(GOOGLE), FakeAccounts(CONNECTED, OUTLOOK)):
        page = CalendarPage(
            theme,  # type: ignore[arg-type]
            calendar,
            todo,
            print,
            today=lambda: TODAY,
            accounts=accounts,
        )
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
    texts |= {"Supprimer et prévenir"}
    texts |= {
        value
        for name, value in vars(calendar_page).items()
        if name.isupper()
        and isinstance(value, str)
        and name not in ("_EXPORT_NAME", "FILE_ACCOUNT")
    }
    texts |= set(calendar_page._STATUS_TEXTS.values())
    texts |= set(calendar_page._PROBLEM_TEXTS.values())
    texts |= {"Mois précédent", "Mois suivant", "Aujourd'hui"}
    texts |= {"Aucune date à exporter : note d'abord un devoir."}
    assert len(texts) > 20
    assert texts <= set(_EN_TRANSLATIONS), texts - set(_EN_TRANSLATIONS)
