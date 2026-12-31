"""Tests du suivi des comptes en ligne, en arrière-plan."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from modules.planner import agenda_sync
from modules.planner.adapters.provider import GOOGLE
from modules.planner.agenda_sync import AgendaSync, Link, create_agenda_sync
from modules.planner.planner_calendar import PlannerCalendar
from modules.planner.planner_db import PlannerDb
from modules.planner.sync_memory import SyncMemory
from modules.planner.task_list import TaskList
from modules.planner.use_cases.sync_agenda import OnlineCalendar
from shared.accounts import provider as provider_file
from shared.accounts.account_access import Grant
from shared.accounts.errors import (
    AccountError,
    MissingAccessError,
    NotFoundError,
    SignedOutError,
    SignInRefusedError,
    UnavailableError,
)
from shared.actions import MAX_DAYS_AHEAD
from shared.agenda import (
    FILE_ACCOUNT,
    MAX_TITLE_CHARS,
    OWN_AGENDA,
    AccountStatus,
    Agenda,
    Event,
    EventKey,
    EventProblem,
    Saved,
)
from shared.task_kind import TaskKind
from tests._fake_agendas import FakeOnline

NOW = datetime(2027, 1, 4, 9)
COURSE = Event("Macro", "", NOW, NOW.replace(hour=10), False, EventKey("a", "1"))
MAIN = OnlineCalendar("a", "Perso", "moi@example.com", True, True, False, can_edit=True)
SCHOOL = OnlineCalendar("b", "École", "moi@ecole.example", True, True, False)
LAB = Event("Labo", "", NOW.replace(hour=14), NOW.replace(hour=16), False)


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
    """Tout ce qu'il faut pour suivre deux comptes Google."""

    calendar: PlannerCalendar
    tasks: TaskList
    online: FakeOnline
    access: FakeAccess
    school: FakeOnline
    school_access: FakeAccess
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
    school, school_access = FakeOnline(SCHOOL), FakeAccess()
    school.shown["b"] = [("1", LAB)]

    def _sign_in(_is_cancelled: Callable[[], bool]) -> Grant:
        if isinstance(made.answer, Exception):
            raise made.answer
        return made.answer

    def _memory_of(account_id: str) -> SyncMemory:
        return SyncMemory(db, account_id)

    links = [
        Link(key, GOOGLE, an_access, an_online, _memory_of, _sign_in)  # type: ignore[arg-type]
        for key, an_access, an_online in (
            ("google", access, online),
            ("google-2", school_access, school),
        )
    ]
    sync = AgendaSync(calendar, tasks, links, run=waiting.append)
    grant = Grant("acces", "durable", "", 3600)
    made = Scene(calendar, tasks, online, access, school, school_access, waiting, grant, sync)
    return made


def _connect(scene: Scene, key: str = "google") -> None:
    scene.sync.connect_account(key)
    scene.work()


def test_connecting_brings_the_events(scene: Scene) -> None:
    assert scene.status is AccountStatus.SIGNED_OUT
    scene.sync.connect_account("google")
    assert scene.status is AccountStatus.SIGNING_IN
    scene.work()
    account, _free_place = scene.sync.accounts()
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
    scene.calendar.keep(Agenda("Fichier", (LAB,)))
    _connect(scene)
    assert scene.titles == ["Macro", "Labo"]
    scene.sync.disconnect_account("google")
    scene.work()
    assert scene.titles == ["Labo"] and scene.calendar.agendas() == (("Fichier", 1),)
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
        (MissingAccessError(), AccountStatus.INCOMPLETE),
    ],
)
def test_a_breakdown_keeps_the_last_events(
    scene: Scene, problem: AccountError, status: AccountStatus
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
    scene.sync._synced(link, link.turn, AccountStatus.EXPIRED)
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


def _places(scene: Scene) -> list[tuple[str, AccountStatus]]:
    return [(account.key, account.status) for account in scene.sync.accounts()]


def test_a_second_account_is_offered_once_the_first_is_connected(scene: Scene) -> None:
    assert _places(scene) == [("google", AccountStatus.SIGNED_OUT)]
    scene.sync.connect_account("google")
    assert _places(scene) == [("google", AccountStatus.SIGNING_IN)]
    scene.work()
    assert _places(scene)[1:] == [("google-2", AccountStatus.SIGNED_OUT)]
    _connect(scene, "google-2")
    # Toutes les places sont prises.
    assert _places(scene) == [("google", AccountStatus.READY), ("google-2", AccountStatus.READY)]
    assert scene.titles == ["Macro", "Labo"]
    assert [account.owner for account in scene.sync.accounts()] == [MAIN.owner, SCHOOL.owner]


def test_disconnecting_one_account_keeps_the_other(scene: Scene) -> None:
    _connect(scene)
    _connect(scene, "google-2")
    scene.sync.disconnect_account("google")
    scene.work()
    assert scene.titles == ["Labo"] and scene.school_access.is_signed_in
    # La place libre vient après les comptes connectés.
    assert [key for key, _status in _places(scene)] == ["google-2", "google"]


def test_tasks_go_to_one_account_only(scene: Scene) -> None:
    scene.tasks.add("Partiel", TaskKind.EXAM, date(2027, 1, 18))
    _connect(scene, "google-2")
    assert len(scene.school.saved) == 1
    _connect(scene)
    # Elles passent dans le premier compte, et quittent l'autre.
    assert len(scene.online.saved) == 1 and scene.school.saved == {}
    scene.sync.disconnect_account("google")
    scene.work()
    assert len(scene.school.saved) == 1


def test_the_same_account_twice_is_refused(scene: Scene) -> None:
    scene.tasks.add("Partiel", TaskKind.EXAM, date(2027, 1, 18))
    _connect(scene)
    scene.school.known = [MAIN]
    _connect(scene, "google-2")
    assert _places(scene) == [
        ("google", AccountStatus.READY),
        ("google-2", AccountStatus.DUPLICATE),
    ]
    assert scene.titles == ["Macro"] and not scene.school_access.is_signed_in
    # Rendre l'accès à Google couperait aussi le premier compte.
    assert scene.school_access.given_back == []
    assert len(scene.online.saved) == 1 and scene.school.deleted == []


def test_a_calendar_shared_by_two_accounts_is_shown_once(scene: Scene) -> None:
    scene.school.shown["b"].append(("1", COURSE))
    _connect(scene)
    _connect(scene, "google-2")
    assert scene.titles == ["Macro", "Labo"]


def _shown(scene: Scene) -> Event:
    return scene.calendar.events(NOW.date(), NOW.date())[0]


def _change(scene: Scene, before: Event, after: Event | None) -> list[EventProblem | None]:
    """Demande un changement, et rend ce que la page en apprend."""
    told: list[EventProblem | None] = []
    scene.sync.event_changed.connect(told.append)
    scene.sync.change_event(before, after)
    assert told == []
    scene.work()
    scene.sync.event_changed.disconnect()
    # Les autres comptes sont relus un peu après.
    assert scene.sync._soon.isActive()
    return told


def test_the_user_changes_an_event_of_the_account(scene: Scene) -> None:
    _connect(scene)
    before = _shown(scene)
    assert before.key == EventKey("a", "1", "google")
    after = replace(before, title="Micro")
    assert _change(scene, before, after) == [None]
    assert scene.online.changed == [(before.key, before, after)] and scene.titles == ["Micro"]


def test_a_changed_event_may_get_another_number(scene: Scene) -> None:
    _connect(scene)
    before = _shown(scene)
    scene.online.new_id = "copie"
    _change(scene, before, replace(before, title="Micro"))
    assert _shown(scene).key == EventKey("a", "copie", "google") and scene.titles == ["Micro"]


def test_the_user_deletes_an_event_of_the_account(scene: Scene) -> None:
    _connect(scene)
    assert _change(scene, _shown(scene), None) == [None]
    assert scene.online.deleted == ["1"] and scene.titles == []
    assert scene.online.told == []


def test_guests_are_told_when_the_user_changes_a_meeting(scene: Scene) -> None:
    number, course = scene.online.shown["a"][0]
    scene.online.shown["a"][0] = (number, replace(course, tells_guests=True))
    _connect(scene)
    before = _shown(scene)
    _change(scene, before, replace(before, title="Micro"))
    assert scene.online.changed[0][1].tells_guests and _shown(scene).tells_guests
    _change(scene, _shown(scene), None)
    assert scene.online.deleted == scene.online.told == ["1"]


def test_a_change_goes_to_the_account_of_the_event(scene: Scene) -> None:
    scene.school.known = [replace(SCHOOL, can_edit=True)]
    scene.school.shown["b"] = [("1", replace(LAB, key=EventKey("b", "1")))]
    _connect(scene)
    _connect(scene, "google-2")
    _course, lab = scene.calendar.events(NOW.date(), NOW.date())
    _change(scene, lab, None)
    assert scene.school.deleted == ["1"] and scene.online.deleted == []
    assert scene.titles == ["Macro"]


@pytest.mark.parametrize("is_deletion", [True, False])
def test_a_change_that_fails_is_said_and_keeps_the_event(
    scene: Scene, caplog: pytest.LogCaptureFixture, is_deletion: bool
) -> None:
    _connect(scene)
    before = _shown(scene)
    scene.online.problem = UnavailableError("réponse 403")
    after = None if is_deletion else replace(before, title="Rendez-vous médical")
    assert _change(scene, before, after) == [EventProblem.FAILED]
    assert scene.titles == ["Macro"]
    assert "403" in caplog.text and "médical" not in caplog.text


def test_an_event_deleted_elsewhere_leaves_the_calendar(scene: Scene) -> None:
    _connect(scene)
    before = _shown(scene)
    scene.online.problem = NotFoundError()
    assert _change(scene, before, replace(before, title="Micro")) == [EventProblem.GONE]
    assert scene.titles == []


def test_a_change_that_ends_after_disconnecting_brings_nothing_back(scene: Scene) -> None:
    _connect(scene)
    before = _shown(scene)
    scene.sync.change_event(before, replace(before, title="Micro"))
    scene.sync.disconnect_account("google")
    scene.work()
    assert scene.titles == []


def test_an_event_that_is_read_only_is_never_changed(scene: Scene) -> None:
    with pytest.raises(ValueError, match="lecture seule"):
        scene.sync.change_event(LAB, None)
    assert scene.waiting == []


DINNER = Event("Table : Chez Lina", "Lyon", NOW.replace(hour=20), NOW.replace(hour=22), False)


def _add(scene: Scene, event: Event = DINNER) -> list[Saved]:
    answers: list[Saved] = []
    scene.sync.add_event(event, answers.append)
    return answers


def _dinners(scene: Scene) -> list[Event]:
    found = scene.calendar.events(date(2027, 1, 1), date(2027, 1, 31))
    return [event for event in found if event.title == DINNER.title]


def test_without_an_account_an_event_is_added_to_iris(scene: Scene) -> None:
    assert _add(scene) == [Saved.EVERYWHERE]
    assert not scene.waiting
    assert _dinners(scene) == [replace(DINNER, key=EventKey(OWN_AGENDA, "", FILE_ACCOUNT))]


def test_an_event_goes_to_the_iris_agenda_of_the_first_account(scene: Scene) -> None:
    _connect(scene)
    _connect(scene, "google-2")
    answers = _add(scene)
    assert answers == []
    scene.work()
    assert answers == [Saved.EVERYWHERE]
    assert scene.online.created == ["Iris"]
    assert scene.online.added == [("iris1", DINNER)]
    assert not scene.school.added
    # Montré tout de suite, et modifiable comme un autre.
    assert _dinners(scene) == [replace(DINNER, key=EventKey("iris1", "n1", "google"))]
    assert not scene.calendar.agendas()


def test_an_event_goes_to_the_iris_agenda_the_person_renamed(scene: Scene) -> None:
    """Un compte donne ses agendas dans l'ordre qu'il veut : le principal n'est pas le premier."""
    scene.online.known.insert(0, OnlineCalendar("z", "Famille", "", False, True, False))
    scene.tasks.add("Fiche", TaskKind.TASK, date(2027, 1, 5))
    _connect(scene)
    assert scene.online.created == ["Iris"]
    scene.online.known[-1] = replace(scene.online.known[-1], name="Soirées", is_iris=False)
    _add(scene)
    scene.work()
    assert scene.online.added == [("iris1", DINNER)]
    assert scene.online.created == ["Iris"]


def test_an_added_event_is_in_iris_before_the_account_answers(scene: Scene) -> None:
    """Iris peut se fermer pendant l'envoi : l'évènement ne serait nulle part."""
    _connect(scene)
    answers = _add(scene)
    assert answers == [] and scene.waiting
    assert _dinners(scene) == [replace(DINNER, key=EventKey(OWN_AGENDA, "", FILE_ACCOUNT))]


def test_an_event_whose_answer_was_lost_is_only_in_the_account(
    scene: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    create = scene.online.create

    def _cut(calendar_id: str, event: Event) -> str:
        create(calendar_id, event)
        raise UnavailableError("coupé")

    monkeypatch.setattr(scene.online, "create", _cut)
    _connect(scene)
    # Un titre collé depuis une page web, que le compte rend nettoyé.
    answers = _add(scene, replace(DINNER, title=" Table :  Chez \u200b Lina\n"))
    scene.work()
    assert answers == [Saved.ONLY_HERE]
    assert [event.key for event in _dinners(scene)] == [EventKey(OWN_AGENDA, "", FILE_ACCOUNT)]
    scene.sync._soon.timeout.emit()
    scene.work()
    assert [event.key for event in _dinners(scene)] == [EventKey("iris1", "n1", "google")]
    # Supprimé depuis un téléphone, il ne revient pas par la copie d'Iris.
    scene.online.shown["iris1"].clear()
    scene.sync._sync_all()
    scene.work()
    assert _dinners(scene) == []


def test_the_farthest_day_allowed_stays_after_the_next_reading(
    scene: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = scene.online.events

    def _until(calendar_id: str, first: date, last: date, without: Collection[str]) -> list[Event]:
        # Les services s'arrêtent à minuit en temps universel : au plus tôt, midi la veille.
        end = datetime.combine(last, time()) - timedelta(hours=12)
        return [e for e in read(calendar_id, first, last, without) if e.starts < end]

    monkeypatch.setattr(scene.online, "events", _until)
    _connect(scene)
    day = date.today() + timedelta(days=MAX_DAYS_AHEAD)
    starts = datetime.combine(day, time(23, 59))
    _add(scene, replace(DINNER, starts=starts, ends=starts + timedelta(hours=2)))
    scene.work()
    scene.sync._sync_all()
    scene.work()
    assert [event.title for event in scene.calendar.events(day, day)] == [DINNER.title]


def test_the_next_reading_shows_an_added_event_once(scene: Scene) -> None:
    _connect(scene)
    _add(scene)
    scene.work()
    scene.sync._sync_all()
    scene.work()
    assert len(_dinners(scene)) == 1
    _add(scene, replace(DINNER, title="Autre"))
    scene.work()
    assert scene.online.created == ["Iris"]


@pytest.mark.parametrize("problem", [UnavailableError("panne"), SignedOutError("refus")])
def test_a_breakdown_keeps_an_added_event_in_iris(
    scene: Scene, caplog: pytest.LogCaptureFixture, problem: AccountError
) -> None:
    _connect(scene)
    scene.online.problem = problem
    answers = _add(scene)
    scene.work()
    assert answers == [Saved.ONLY_HERE]
    assert [event.key for event in _dinners(scene)] == [EventKey(OWN_AGENDA, "", FILE_ACCOUNT)]
    assert "Lina" not in caplog.text


def test_an_event_added_while_disconnecting_stays_in_iris(scene: Scene) -> None:
    _connect(scene)
    answers = _add(scene)
    scene.sync.disconnect_account("google")
    scene.work()
    assert answers == [Saved.ONLY_HERE]
    assert [event.key for event in _dinners(scene)] == [EventKey(OWN_AGENDA, "", FILE_ACCOUNT)]


def test_an_event_that_no_disk_keeps_is_said(
    scene: Scene, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def _full(*_: object) -> None:
        raise sqlite3.OperationalError("disk full: Chez Lina")

    monkeypatch.setattr(scene.calendar, "add", _full)
    assert _add(scene) == [Saved.NOWHERE]
    _connect(scene)
    answers = _add(scene)
    scene.work()
    # Il est dans le compte : la prochaine lecture le montrera.
    assert answers == [Saved.EVERYWHERE]
    scene.online.problem = UnavailableError("panne")
    answers = _add(scene)
    scene.work()
    assert answers == [Saved.NOWHERE]
    assert "Lina" not in caplog.text


def test_an_added_event_is_cleaned_and_has_no_guests(scene: Scene) -> None:
    _connect(scene)
    long = " Chez\n\u200b Lina " + "a" * MAX_TITLE_CHARS
    _add(scene, replace(DINNER, title=long, place=long, key=COURSE.key, tells_guests=True))
    scene.work()
    clean = ("Chez Lina " + "a" * MAX_TITLE_CHARS)[:MAX_TITLE_CHARS]
    assert scene.online.added == [("iris1", replace(DINNER, title=clean, place=clean))]


def test_an_event_waits_for_the_end_of_a_reading(scene: Scene) -> None:
    _connect(scene)
    link = scene.sync._links["google"]
    seen: list[bool] = []
    create, events = scene.online.create, scene.online.events
    scene.online.create = lambda *a: (seen.append(link.lock.locked()), create(*a))[1]  # type: ignore[method-assign]
    scene.online.events = lambda *a: (seen.append(link.lock.locked()), events(*a))[1]  # type: ignore[method-assign]
    _add(scene)
    scene.sync._sync_all()
    scene.work()
    assert seen and all(seen)
    assert not link.lock.locked()


def test_only_registered_services_are_offered(
    scene: Scene, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "identity.json"
    monkeypatch.setattr(provider_file, "_IDENTITY_FILE", file)
    asked: list[str] = []

    def _access(*given: object) -> FakeAccess:
        asked.append(str(given[-1]))
        return FakeAccess()

    monkeypatch.setattr(agenda_sync, "AccountAccess", _access)
    db = PlannerDb(tmp_path / "autre.db")
    nowhere = create_agenda_sync(db, scene.calendar, scene.tasks)
    nowhere.start()
    assert nowhere.accounts() == () and not nowhere._timer.isActive()
    file.write_text('{"google": {"client_id": "a"}, "outlook": {"client_id": "b"}}')
    accounts = create_agenda_sync(db, scene.calendar, scene.tasks).accounts()
    assert [account.name for account in accounts] == ["Google Agenda", "Outlook"]
    # Les noms du trousseau : en changer déconnecterait ceux qui sont déjà connectés.
    assert asked[:2] == ["agenda_google", "agenda_google-2"] and "agenda_outlook" in asked
