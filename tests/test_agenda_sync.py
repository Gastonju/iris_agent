"""Tests du suivi des comptes en ligne, en arrière-plan."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from modules.planner import agenda_sync
from modules.planner.adapters import provider as provider_file
from modules.planner.adapters.account_access import Grant
from modules.planner.adapters.provider import GOOGLE
from modules.planner.adapters.sign_in import MissingAccessError, SignInRefusedError
from modules.planner.agenda_sync import AgendaSync, Link, create_agenda_sync
from modules.planner.planner_calendar import PlannerCalendar
from modules.planner.planner_db import PlannerDb
from modules.planner.sync_memory import SyncMemory
from modules.planner.task_list import TaskList
from modules.planner.use_cases.sync_agenda import (
    AgendaError,
    OnlineCalendar,
    SignedOutError,
    UnavailableError,
)
from shared.agenda import AccountStatus, Agenda, Event
from shared.task_kind import TaskKind
from tests._fake_agendas import FakeOnline

NOW = datetime(2027, 1, 4, 9)
COURSE = Event("Macro", "", NOW, NOW.replace(hour=10), False)
MAIN = OnlineCalendar("a", "Perso", "moi@example.com", True, True, False)


class FakeAccess:
    """Accès en mémoire."""

    def __init__(self) -> None:
        self.kept: str | None = None
        self.given_back: list[str] = []

    @property
    def is_signed_in(self) -> bool:
        return self.kept is not None

    def accept(self, grant: Grant) -> None:
        self.kept = grant.refresh_token

    def token(self) -> str:
        return "acces"

    def forget(self) -> str | None:
        kept, self.kept = self.kept, None
        return kept

    def give_back(self, token: str) -> None:
        self.given_back.append(token)


@dataclass
class Scene:
    """Tout ce qu'il faut pour suivre un compte Google."""

    calendar: PlannerCalendar
    tasks: TaskList
    online: FakeOnline
    access: FakeAccess
    waiting: list[Callable[[], None]]
    answer: Grant | Exception
    sync: AgendaSync

    @property
    def status(self) -> AccountStatus:
        return self.sync.accounts()[0].status

    @property
    def titles(self) -> list[str]:
        return [event.title for event in self.calendar.events(date(2027, 1, 1), date(2027, 1, 31))]

    def work(self) -> None:
        """Fait tout ce qui attend, comme le feraient les autres fils."""
        while self.waiting:
            self.waiting.pop(0)()


@pytest.fixture
def scene(qt_app: QApplication, tmp_path: Path) -> Scene:
    db = PlannerDb(tmp_path / "planner.db")
    tasks = TaskList(db)
    calendar = PlannerCalendar(db, tasks)
    online, access, waiting = FakeOnline(MAIN), FakeAccess(), list[Callable[[], None]]()
    online.shown["a"] = [("1", COURSE)]

    def _sign_in(_is_cancelled: Callable[[], bool]) -> Grant:
        if isinstance(made.answer, Exception):
            raise made.answer
        return made.answer

    link = Link(GOOGLE, access, online, SyncMemory(db, "google"), _sign_in)  # type: ignore[arg-type]
    sync = AgendaSync(calendar, tasks, [link], run=waiting.append)
    grant = Grant("acces", "durable", "", 3600)
    made = Scene(calendar, tasks, online, access, waiting, grant, sync)
    return made


def _connect(scene: Scene) -> None:
    scene.sync.connect_account("google")
    scene.work()


def test_connecting_brings_the_events(scene: Scene) -> None:
    assert scene.status is AccountStatus.SIGNED_OUT
    scene.sync.connect_account("google")
    assert scene.status is AccountStatus.SIGNING_IN
    scene.work()
    (account,) = scene.sync.accounts()
    assert account.status is AccountStatus.READY and account.is_connected
    assert account.owner == "moi@example.com" and account.synced_at is not None
    assert "example" not in repr(account)
    assert scene.titles == ["Macro"] and scene.access.kept == "durable"


@pytest.mark.parametrize(
    ("problem", "status"),
    [
        (SignInRefusedError(), AccountStatus.REFUSED),
        (MissingAccessError(), AccountStatus.INCOMPLETE),
        (UnavailableError(), AccountStatus.FAILED),
        (OSError(), AccountStatus.FAILED),
    ],
)
def test_a_connection_that_fails_says_why(
    scene: Scene, problem: Exception, status: AccountStatus
) -> None:
    scene.answer = problem
    _connect(scene)
    assert scene.status is status and not scene.access.is_signed_in


def test_a_cancelled_connection_is_dropped(scene: Scene) -> None:
    scene.sync.connect_account("google")
    scene.sync.cancel("google")
    scene.work()
    assert scene.status is AccountStatus.SIGNED_OUT and not scene.access.is_signed_in


def test_disconnecting_removes_only_this_account(scene: Scene) -> None:
    scene.calendar.keep(Agenda("Fichier", (COURSE,)))
    _connect(scene)
    assert scene.titles == ["Macro", "Macro"]
    scene.sync.disconnect_account("google")
    scene.work()
    assert scene.titles == ["Macro"] and scene.calendar.agendas() == (("Fichier", 1),)
    assert scene.access.given_back == ["durable"] and scene.status is AccountStatus.SIGNED_OUT


def test_an_answer_that_comes_after_disconnecting_is_dropped(scene: Scene) -> None:
    _connect(scene)
    scene.sync._sync_all()
    scene.sync.disconnect_account("google")
    scene.work()
    assert scene.titles == [] and scene.status is AccountStatus.SIGNED_OUT


@pytest.mark.parametrize(
    ("problem", "status"),
    [
        (UnavailableError("réponse 503"), AccountStatus.LATE),
        (SignedOutError(), AccountStatus.EXPIRED),
    ],
)
def test_a_breakdown_keeps_the_last_events(
    scene: Scene, problem: AgendaError, status: AccountStatus
) -> None:
    _connect(scene)
    scene.online.problem = problem
    scene.sync._sync_all()
    scene.work()
    assert scene.status is status and scene.titles == ["Macro"]
    scene.online.problem = None
    scene.sync._sync_all()
    scene.work()
    assert scene.status is AccountStatus.READY


def test_an_access_removed_elsewhere_removes_the_events(scene: Scene) -> None:
    _connect(scene)
    scene.access.kept, scene.online.problem = None, SignedOutError()
    link = scene.sync._links["google"]
    scene.sync._synced(link, link.turn, None, True)
    assert scene.status is AccountStatus.EXPIRED and scene.titles == []


def test_a_restart_without_the_access_removes_the_events(scene: Scene) -> None:
    _connect(scene)
    scene.access.kept = None
    scene.sync.start()
    scene.sync._timer.stop()
    scene.sync._soon.stop()
    assert scene.titles == []


def test_an_unknown_error_never_reaches_a_log(
    scene: Scene, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def _broken() -> None:
        raise RuntimeError("Rendez-vous médical")

    monkeypatch.setattr(scene.online, "calendars", _broken)
    _connect(scene)
    assert scene.status is AccountStatus.LATE
    assert "RuntimeError" in caplog.text and "médical" not in caplog.text


def test_a_full_disk_is_not_shown_as_up_to_date(
    scene: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _full(*_: object) -> None:
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(scene.calendar, "keep_account", _full)
    _connect(scene)
    assert scene.status is AccountStatus.LATE


def test_a_new_task_leaves_soon(scene: Scene) -> None:
    _connect(scene)
    assert not scene.sync._soon.isActive()
    scene.tasks.add("Partiel", TaskKind.EXAM, date(2027, 1, 18))
    assert scene.sync._soon.isActive()
    scene.sync._soon.timeout.emit()
    scene.work()
    assert list(scene.online.saved.values()) == [("Examen : Partiel", date(2027, 1, 18))]


def test_one_question_at_a_time(scene: Scene) -> None:
    _connect(scene)
    scene.sync._sync_all()
    scene.sync._sync_all()
    scene.sync._sync_all()
    assert len(scene.waiting) == 1
    scene.waiting.pop()()
    # Une seule fois de plus, pour ce qui a changé entre-temps.
    assert len(scene.waiting) == 1
    scene.waiting.pop()()
    assert scene.waiting == []


def test_opening_the_page_does_not_ask_again_right_away(scene: Scene) -> None:
    scene.sync.refresh()
    assert scene.waiting == []
    _connect(scene)
    scene.sync.refresh()
    assert scene.waiting == []


def test_the_account_is_found_again_after_a_restart(scene: Scene) -> None:
    _connect(scene)
    link = scene.sync._links["google"]
    link.status = AccountStatus.SIGNED_OUT
    again = AgendaSync(scene.calendar, scene.tasks, [link], run=scene.waiting.append)
    assert again.accounts()[0].status is AccountStatus.READY
    again.start()
    assert again._timer.isActive() and again._soon.isActive()
    again._timer.stop()
    again._soon.stop()


def test_only_registered_services_are_offered(
    scene: Scene, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "identity.json"
    monkeypatch.setattr(provider_file, "_IDENTITY_FILE", file)
    monkeypatch.setattr(agenda_sync, "AccountAccess", lambda *_: FakeAccess())
    db = PlannerDb(tmp_path / "autre.db")
    nowhere = create_agenda_sync(db, scene.calendar, scene.tasks)
    nowhere.start()
    assert nowhere.accounts() == () and not nowhere._timer.isActive()
    file.write_text('{"google": {"client_id": "a"}, "outlook": {"client_id": "b"}}')
    accounts = create_agenda_sync(db, scene.calendar, scene.tasks).accounts()
    assert [account.name for account in accounts] == ["Google Agenda", "Outlook"]
