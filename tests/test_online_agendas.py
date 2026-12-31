"""Tests des échanges avec Google Agenda et Outlook, contre de faux serveurs."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest

from modules.planner.adapters.google_agenda import GOOGLE_API_URL, GoogleAgenda
from modules.planner.adapters.outlook_agenda import OUTLOOK_API_URL, OutlookAgenda
from modules.planner.adapters.web_api import WebApi
from modules.planner.use_cases.sync_agenda import (
    NotFoundError,
    SignedOutError,
    UnavailableError,
)
from shared.agenda import MAX_TITLE_CHARS, Event, EventKey
from shared.clean_text import clean_line
from tests._fake_agendas import FakeServer

G, M = "/calendar/v3", "/v1.0/me"
FIRST, LAST = date(2025, 12, 25), date(2028, 12, 24)
UID = "0f8fad5b-d9cb-469f-a165-70867728950e@iris-agent"
DAY = date(2027, 1, 31)
KEY = EventKey("cours#1@group.calendar.google.com", "seance_20270118T080000Z")
COURSE = Event(
    "Macro", "Amphi B", datetime(2027, 1, 18, 9), datetime(2027, 1, 18, 10, 30), False, KEY
)
MEETING = replace(COURSE, title="Projet de groupe", tells_guests=True)


@pytest.fixture
def server() -> FakeServer:
    return FakeServer()


@pytest.fixture
def google(server: FakeServer) -> GoogleAgenda:
    return GoogleAgenda(WebApi(GOOGLE_API_URL, server.client, lambda _: "acces"))


@pytest.fixture
def outlook(server: FakeServer) -> OutlookAgenda:
    return OutlookAgenda(WebApi(OUTLOOK_API_URL, server.client, lambda _: "acces"), "Europe/Paris")


def _utc(moment: datetime) -> datetime:
    """Instant d'une heure de l'ordinateur : les tests passent dans tous les fuseaux."""
    return moment.astimezone(UTC).replace(tzinfo=None)


# ─── Google ───


def test_google_calendars(server: FakeServer, google: GoogleAgenda) -> None:
    mine = {"id": "moi@example.com", "summary": "moi@example.com", "primary": True}
    description = "Créé par Iris Agent. Created by Iris Agent."
    server.answer(
        f"GET {G}/users/me/calendarList",
        body={
            "items": [
                {**mine, "summaryOverride": "Perso", "selected": True, "accessRole": "owner"}
            ],
            "nextPageToken": "suite",
        },
    )
    server.answer(
        f"GET {G}/users/me/calendarList",
        body={
            "items": [
                {"id": "a", "summary": "Iris", "description": description},
                {"id": "b", "summary": "Iris"},
                {"id": "c", "summary": "Prof", "selected": True, "accessRole": "freeBusyReader"},
                {"summary": "sans identifiant"},
                "n'importe quoi",
            ]
        },
    )
    found = google.calendars()
    assert [(c.id, c.name, c.is_shown, c.is_iris) for c in found] == [
        ("moi@example.com", "Perso", True, False),
        ("a", "Iris", False, True),
        ("b", "Iris", False, False),
        ("c", "Prof", False, False),
    ]
    assert found[0].is_main and found[0].owner == "moi@example.com"
    assert server.asked[1].url.params["pageToken"] == "suite"
    assert server.asked[0].headers["Authorization"] == "Bearer acces"


def test_google_events(server: FakeServer, google: GoogleAgenda) -> None:
    when = {
        "start": {"dateTime": "2027-01-18T09:00:00+01:00"},
        "end": {"dateTime": "2027-01-18T10:30:00+01:00"},
    }
    days = {"start": {"date": "2026-12-19"}, "end": {"date": "2027-01-04"}}
    refused = [{"self": True, "responseStatus": "declined"}]
    server.answer(
        f"GET {G}/calendars/cours#1@group.calendar.google.com/events",
        body={
            "items": [
                {"id": "1", "summary": "Macro\n<b>TD</b>", "location": "Amphi B", **when},
                {"id": "2", "summary": "Vacances", **days},
                {"id": "3", "status": "cancelled", **when},
                {"id": "4", "attendees": refused, **when},
                {"id": "5", "eventType": "workingLocation", **days},
                {"id": "6", "start": {"dateTime": "bientôt"}, "end": {}},
                {"id": "7", "summary": "Déjà connu", **when},
                {"id": "8", **when},
            ]
        },
    )
    events = google.events("cours#1@group.calendar.google.com", FIRST, LAST, {"7"})
    assert [event.title for event in events] == ["Macro <b>TD</b>", "Vacances", ""]
    course, holidays, _ = events
    assert (_utc(course.starts), _utc(course.ends)) == (
        datetime(2027, 1, 18, 8),
        datetime(2027, 1, 18, 9, 30),
    )
    assert course.place == "Amphi B" and not course.is_all_day
    assert (holidays.starts, holidays.ends) == (datetime(2026, 12, 19), datetime(2027, 1, 4))
    asked = server.asked[0].url.params
    assert asked["singleEvents"] == "true" and asked["timeMin"] == "2025-12-25T00:00:00+00:00"
    assert "description" not in asked["fields"]


MINE: dict[str, Any] = {"organizer": {"self": True}}
NOW: dict[str, Any] = {"id": KEY.event_id, "status": "confirmed", **MINE}
OTHERS = [{"self": True}, {"responseStatus": "accepted"}]
PATH = f"{G}/calendars/{KEY.calendar_id}/events/{KEY.event_id}"


@pytest.mark.parametrize(
    ("details", "can_change", "tells_guests"),
    [
        (MINE, True, False),
        ({**MINE, "attendees": [{"self": True, "responseStatus": "accepted"}]}, True, False),
        ({**MINE, "eventType": "default"}, True, False),
        # Importé, copié, invitation, ou vol lu dans un mail : c'est la copie de l'utilisateur.
        ({"organizer": {}}, True, False),
        ({}, True, False),
        ({"attendees": OTHERS}, True, False),
        ({"eventType": "fromGmail"}, True, False),
        # Sa réunion : les invités sont prévenus.
        ({**MINE, "attendees": OTHERS}, True, True),
        ({**MINE, "attendees": OTHERS, "guestsCanModify": True}, True, True),
        # La réunion d'un autre, qui changerait pour tout le monde.
        ({"guestsCanModify": True, "attendees": OTHERS}, False, False),
        # Sa copie n'aurait plus d'invités.
        ({**MINE, "attendees": OTHERS, "eventType": "fromGmail"}, False, True),
        # Google le refuse.
        ({**MINE, "eventType": "birthday"}, False, False),
        ({**MINE, "locked": True}, False, False),
    ],
)
def test_google_events_that_can_be_changed(
    server: FakeServer,
    google: GoogleAgenda,
    details: dict[str, Any],
    can_change: bool,
    tells_guests: bool,
) -> None:
    days = {"start": {"date": "2026-12-19"}, "end": {"date": "2026-12-20"}}
    server.answer(f"GET {G}/calendars/a/events", body={"items": [{"id": "1", **days, **details}]})
    (event,) = google.events("a", FIRST, LAST, ())
    assert event.key == (EventKey("a", "1") if can_change else None)
    assert event.tells_guests is tells_guests
    fields = server.asked[0].url.params["fields"]
    assert "organizer(self)" in fields and "email" not in fields


@pytest.mark.parametrize(
    ("role", "can_edit"), [("owner", True), ("writer", True), ("reader", False), (None, False)]
)
def test_google_calendars_that_can_be_edited(
    server: FakeServer, google: GoogleAgenda, role: str | None, can_edit: bool
) -> None:
    server.answer(
        f"GET {G}/users/me/calendarList", body={"items": [{"id": "a", "accessRole": role}]}
    )
    assert google.calendars()[0].can_edit is can_edit


def test_google_changes_only_what_differs(server: FakeServer, google: GoogleAgenda) -> None:
    server.answer(f"GET {PATH}", body=NOW)
    server.answer(f"PATCH {PATH}")
    later = {"starts": datetime(2027, 1, 19, 14), "ends": datetime(2027, 1, 19, 15, 30)}
    all_day = {
        "starts": datetime(2027, 1, 18),
        "ends": datetime(2027, 1, 19),
        "is_all_day": True,
    }
    for changes in ({"title": "Micro"}, {"place": ""}, later, all_day):
        after = replace(COURSE, **changes)  # type: ignore[arg-type]
        assert google.change(KEY, COURSE, after) == KEY.event_id
    title, place, moved, whole = server.bodies("PATCH")
    assert title == {"summary": "Micro"} and place == {"location": ""}
    assert set(moved) == {"start", "end"} and moved["start"]["date"] is None
    sent = datetime.fromisoformat(moved["start"]["dateTime"])
    assert sent.tzinfo is not None and _utc(sent) == _utc(later["starts"])
    # Les deux formes ensemble seraient refusées.
    assert whole["start"] == {"date": "2027-01-18", "dateTime": None, "timeZone": None}
    assert whole["end"]["date"] == "2027-01-19"


@pytest.mark.parametrize(
    ("event", "guests", "mail"),
    [
        (COURSE, [], "none"),
        # Une invitation reçue : l'organisateur ne reçoit rien.
        (COURSE, None, "none"),
        (MEETING, OTHERS, "all"),
        # Plus d'invités depuis la dernière lecture.
        (MEETING, [], "none"),
    ],
)
def test_google_writes_to_guests_of_the_users_own_meetings_only(
    server: FakeServer,
    google: GoogleAgenda,
    event: Event,
    guests: list[dict[str, Any]] | None,
    mail: str,
) -> None:
    received = {"id": KEY.event_id, "attendees": OTHERS}
    now = received if guests is None else {**NOW, "attendees": guests}
    server.answer(f"GET {PATH}", body=now)
    server.answer(f"PATCH {PATH}")
    google.change(KEY, event, replace(event, title="Micro"))
    assert server.asked[-1].url.params["sendUpdates"] == mail
    # Les invités restent invités : Google garde ce qui n'est pas envoyé.
    assert server.bodies("PATCH") == [{"summary": "Micro"}]


@pytest.mark.parametrize(("tells_guests", "mail"), [(True, "all"), (False, "none")])
def test_google_tells_guests_when_a_meeting_is_deleted(
    server: FakeServer, google: GoogleAgenda, tells_guests: bool, mail: str
) -> None:
    server.answer(f"DELETE {PATH}", 204)
    google.delete(KEY.calendar_id, KEY.event_id, tells_guests=tells_guests)
    assert server.asked[0].url.params["sendUpdates"] == mail


@pytest.mark.parametrize(
    ("now", "problem"),
    [
        ({**NOW, "status": "cancelled"}, NotFoundError),
        ({**NOW, "attendees": OTHERS}, UnavailableError),
    ],
)
def test_google_looks_again_before_changing(
    server: FakeServer, google: GoogleAgenda, now: dict[str, Any], problem: type[Exception]
) -> None:
    """Effacé depuis, il reviendrait. Partagé depuis, l'utilisateur ne sait pas qui il prévient."""
    server.answer(f"GET {PATH}", body=now)
    with pytest.raises(problem):
        google.change(KEY, COURSE, replace(COURSE, title="Micro"))
    assert [request.method for request in server.asked] == ["GET"]


def _flight(server: FakeServer) -> None:
    server.answer(f"GET {PATH}", body={"id": KEY.event_id, "eventType": "fromGmail"})
    details = {
        "summary": "Vol pour Tallinn",
        "description": "Référence du billet",
        "start": {"dateTime": "2027-01-18T09:00:00+01:00", "timeZone": "Europe/Paris"},
        "end": {"dateTime": "2027-01-18T10:30:00+01:00", "timeZone": "Europe/Paris"},
    }
    server.answer(f"GET {PATH}", body=details)


def test_a_flight_read_in_a_mail_becomes_an_ordinary_event(
    server: FakeServer, google: GoogleAgenda
) -> None:
    """Google refuse d'en changer le titre et les dates."""
    _flight(server)
    server.answer(f"POST {G}/calendars/{KEY.calendar_id}/events", body={"id": "copie"})
    server.answer(f"DELETE {PATH}", 204)
    day = {"starts": datetime(2027, 1, 18), "ends": datetime(2027, 1, 19), "is_all_day": True}
    after = replace(COURSE, title="Vol annulé", **day)  # type: ignore[arg-type]
    assert google.change(KEY, COURSE, after) == "copie"
    assert [request.method for request in server.asked] == ["GET", "GET", "POST", "DELETE"]
    assert server.bodies("POST") == [
        {
            "summary": "Vol annulé",
            "description": "Référence du billet",
            "start": {"date": "2027-01-18"},
            "end": {"date": "2027-01-19"},
        }
    ]


def test_a_flight_is_never_lost_by_a_breakdown(server: FakeServer, google: GoogleAgenda) -> None:
    _flight(server)
    server.answer(f"POST {G}/calendars/{KEY.calendar_id}/events", 503)
    with pytest.raises(UnavailableError):
        google.change(KEY, COURSE, replace(COURSE, title="Micro"))
    assert [request.method for request in server.asked] == ["GET", "GET", "POST"]


def test_google_saves_without_ever_making_a_double(
    server: FakeServer, google: GoogleAgenda
) -> None:
    number = UID.partition("@")[0].replace("-", "")
    assert number.isalnum() and len(number) == 32
    server.answer(f"POST {G}/calendars/iris/events")
    assert google.save("iris", None, UID, "Examen : Stats", DAY) == number
    assert [request.method for request in server.asked] == ["PUT", "POST"]
    sent = server.bodies("POST")[0]
    assert sent["id"] == number and sent["summary"] == "Examen : Stats"
    assert (sent["start"], sent["end"]) == ({"date": "2027-01-31"}, {"date": "2027-02-01"})
    server.answer(f"PUT {G}/calendars/iris/events/{number}")
    assert google.save("iris", number, UID, "Examen : Stats", DAY) == number
    assert [request.method for request in server.asked] == ["PUT", "POST", "PUT"]


DINNER = Event("Table", "Lyon", datetime(2027, 1, 8, 20), datetime(2027, 1, 8, 22), False)
HOLIDAY = Event("Congé", "", datetime(2027, 1, 8), datetime(2027, 1, 9), True)


def test_google_creates_an_event(server: FakeServer, google: GoogleAgenda) -> None:
    server.answer("POST /calendar/v3/calendars/iris@x/events", body={"id": "n1"})
    assert google.create("iris@x", DINNER) == "n1"
    assert google.create("iris@x", HOLIDAY) == "n1"
    timed, whole_day = server.bodies("POST")
    assert (timed["summary"], timed["location"]) == ("Table", "Lyon")
    assert set(timed["start"]) == {"dateTime"}
    assert datetime.fromisoformat(timed["start"]["dateTime"]) == DINNER.starts.astimezone()
    assert datetime.fromisoformat(timed["end"]["dateTime"]) == DINNER.ends.astimezone()
    assert whole_day == {
        "summary": "Congé",
        "start": {"date": "2027-01-08"},
        "end": {"date": "2027-01-09"},
    }
    assert all(request.url.params["sendUpdates"] == "none" for request in server.asked)


def test_outlook_creates_an_event(server: FakeServer, outlook: OutlookAgenda) -> None:
    server.answer("POST /v1.0/me/calendars/iris/events", body={"id": "n1"})
    assert outlook.create("iris", DINNER) == "n1"
    assert outlook.create("iris", HOLIDAY) == "n1"
    timed, whole_day = server.bodies("POST")
    assert timed == {
        "subject": "Table",
        "location": {"displayName": "Lyon"},
        "isAllDay": False,
        "start": {"dateTime": "2027-01-08T20:00:00", "timeZone": "Europe/Paris"},
        "end": {"dateTime": "2027-01-08T22:00:00", "timeZone": "Europe/Paris"},
    }
    assert whole_day["isAllDay"] is True and "location" not in whole_day


@pytest.mark.parametrize("event", [DINNER, HOLIDAY])
def test_an_event_comes_back_from_google_as_it_was_sent(
    server: FakeServer, google: GoogleAgenda, event: Event
) -> None:
    """Sinon Iris n'y reconnaîtrait pas sa propre copie, et montrerait les deux."""
    path = f"{G}/calendars/iris/events"
    server.answer(f"POST {path}", body={"id": "n1"})
    google.create("iris", event)
    (sent,) = server.bodies("POST")
    server.answer(f"GET {path}", body={"items": [{"id": "n1", **sent}]})
    assert google.events("iris", FIRST, LAST, ()) == [replace(event, key=EventKey("iris", "n1"))]


@pytest.mark.parametrize("event", [DINNER, HOLIDAY])
def test_an_event_comes_back_from_outlook_as_it_was_sent(
    server: FakeServer, outlook: OutlookAgenda, event: Event
) -> None:
    server.answer(f"POST {M}/calendars/iris/events", body={"id": "n1"})
    outlook.create("iris", event)
    (sent,) = server.bodies("POST")
    for side in ("start", "end"):
        # Envoyé à l'heure de l'ordinateur, rendu en temps universel.
        moment = datetime.fromisoformat(sent[side]["dateTime"]).astimezone(UTC)
        sent[side] = {"dateTime": f"{moment:%Y-%m-%dT%H:%M:%S}.0000000", "timeZone": "UTC"}
    server.answer(f"GET {M}/calendars/iris/calendarView", body={"value": [{"id": "n1", **sent}]})
    assert outlook.events("iris", FIRST, LAST, ()) == [replace(event, key=EventKey("iris", "n1"))]


@pytest.mark.parametrize(
    ("typed", "clean"),
    [
        (" Dentiste\n 9 h\t", "Dentiste 9 h"),
        # Un signe invisible seul entre deux espaces, comme en laissent les pages web.
        ("Chez \u200b Lina", "Chez Lina"),
        ("a" * (MAX_TITLE_CHARS - 1) + " b", "a" * (MAX_TITLE_CHARS - 1)),
        ("\u200b", ""),
    ],
)
def test_a_title_cleaned_twice_stays_the_same(typed: str, clean: str) -> None:
    assert clean_line(typed, MAX_TITLE_CHARS) == clean_line(clean, MAX_TITLE_CHARS) == clean


def test_google_creates_a_calendar_it_can_recognise(
    server: FakeServer, google: GoogleAgenda
) -> None:
    server.answer(f"POST {G}/calendars", body={"id": "nouveau"})
    assert google.create_calendar("Iris") == "nouveau"
    made = server.bodies("POST")[0]
    server.answer(f"GET {G}/users/me/calendarList", body={"items": [{"id": "nouveau", **made}]})
    assert google.calendars()[0].is_iris


# ─── Outlook ───


def test_outlook_calendars(server: FakeServer, outlook: OutlookAgenda) -> None:
    owner = {"name": "Moi", "address": "moi@example.com"}
    server.answer(
        f"GET {M}/calendars",
        body={
            "value": [
                {
                    "id": "a",
                    "name": "Calendrier",
                    "isDefaultCalendar": True,
                    "owner": owner,
                    "canEdit": True,
                },
                {"id": "b", "name": "Iris"},
            ]
        },
    )
    main, iris = outlook.calendars()
    assert main.is_main and main.owner == "moi@example.com" and not main.is_iris
    assert iris.is_iris and iris.is_shown
    assert main.can_edit and not iris.can_edit


def test_outlook_events(server: FakeServer, outlook: OutlookAgenda) -> None:
    def _side(moment: str) -> dict[str, str]:
        return {"dateTime": f"{moment}.0000000", "timeZone": "UTC"}

    when = {"start": _side("2027-01-18T08:00:00"), "end": _side("2027-01-18T09:30:00")}
    paris_day = {"start": _side("2026-12-24T23:00:00"), "end": _side("2026-12-25T23:00:00")}
    plain_day = {"start": _side("2026-12-25T00:00:00"), "end": _side("2026-12-26T00:00:00")}
    server.answer(
        f"GET {M}/calendars/a/calendarView",
        body={
            "value": [{"id": "1", "subject": "Macro", "location": {"displayName": "B"}, **when}],
            "@odata.nextLink": f"{OUTLOOK_API_URL}me/calendars/a/calendarView?$skip=1",
        },
    )
    server.answer(
        f"GET {M}/calendars/a/calendarView",
        body={
            "value": [
                {"id": "2", "subject": "Noël à Paris", "isAllDay": True, **paris_day},
                {"id": "3", "subject": "Noël", "isAllDay": True, **plain_day},
                {"id": "4", "isCancelled": True, **when},
                {"id": "5", "responseStatus": {"response": "declined"}, **when},
                {"id": "6", "subject": "Sans date"},
            ]
        },
    )
    course, *days = outlook.events("a", FIRST, LAST, ())
    assert (course.title, course.place) == ("Macro", "B")
    assert _utc(course.starts) == datetime(2027, 1, 18, 8)
    assert [(day.starts, day.ends) for day in days] == [
        (datetime(2026, 12, 25), datetime(2026, 12, 26))
    ] * 2


@pytest.mark.parametrize(
    ("details", "tells_guests"),
    [
        ({"isOrganizer": True, "attendees": []}, False),
        ({"isOrganizer": True, "attendees": [{"type": "required"}]}, True),
        ({"isOrganizer": False, "attendees": []}, False),
        ({"isOrganizer": False, "attendees": [{"type": "required"}]}, False),
        # Dans le doute, l'utilisateur est averti.
        ({"attendees": [{"type": "required"}]}, True),
    ],
)
def test_outlook_events_whose_guests_are_told(
    server: FakeServer, outlook: OutlookAgenda, details: dict[str, object], tells_guests: bool
) -> None:
    when = {side: {"dateTime": "2027-01-18T08:00:00.0000000"} for side in ("start", "end")}
    server.answer(
        f"GET {M}/calendars/a/calendarView", body={"value": [{"id": "1", **when, **details}]}
    )
    (event,) = outlook.events("a", FIRST, LAST, ())
    assert event.key == EventKey("a", "1") and event.tells_guests is tells_guests


def test_outlook_changes_only_what_differs(server: FakeServer, outlook: OutlookAgenda) -> None:
    server.answer(f"PATCH {M}/events/{KEY.event_id}")
    moved = replace(COURSE, starts=datetime(2027, 1, 18, 8))
    for after in (replace(COURSE, title="Micro"), replace(COURSE, place="Salle 3"), moved):
        assert outlook.change(KEY, COURSE, after) == KEY.event_id
    title, place, dates = server.bodies("PATCH")
    assert title == {"subject": "Micro"}
    assert place == {"location": {"displayName": "Salle 3"}}
    assert dates == {
        "isAllDay": False,
        "start": {"dateTime": "2027-01-18T08:00:00", "timeZone": "Europe/Paris"},
        "end": {"dateTime": "2027-01-18T10:30:00", "timeZone": "Europe/Paris"},
    }


def test_outlook_saves_in_the_time_zone_of_the_computer(
    server: FakeServer, outlook: OutlookAgenda
) -> None:
    server.answer(f"POST {M}/calendars/iris/events", 201, {"id": "neuf"})
    assert outlook.save("iris", None, UID, "Examen : Stats", DAY) == "neuf"
    sent = server.bodies("POST")[0]
    assert sent["start"] == {"dateTime": "2027-01-31T00:00:00", "timeZone": "Europe/Paris"}
    assert sent["end"] == {"dateTime": "2027-02-01T00:00:00", "timeZone": "Europe/Paris"}
    assert sent["isAllDay"] is True and sent["transactionId"] == UID
    # Effacé dans Outlook puis changé dans Iris : recréé, sous un autre numéro d'envoi.
    assert outlook.save("iris", "efface", UID, "Examen : Stats", DAY) == "neuf"
    assert server.bodies("POST")[1]["transactionId"] != UID
    server.answer(f"PATCH {M}/events/neuf")
    assert outlook.save("iris", "neuf", UID, "Examen : Stats", DAY) == "neuf"


# ─── Les deux ───


def test_deleting_what_is_already_gone_is_fine(
    google: GoogleAgenda, outlook: OutlookAgenda
) -> None:
    google.delete("iris", "absent")
    outlook.delete("iris", "absent")


def test_changing_what_is_already_gone_is_said(
    google: GoogleAgenda, outlook: OutlookAgenda
) -> None:
    for online in (google, outlook):
        with pytest.raises(NotFoundError):
            online.change(KEY, COURSE, replace(COURSE, title="Micro"))


def test_the_access_is_never_sent_to_another_site(
    server: FakeServer, outlook: OutlookAgenda
) -> None:
    server.answer(
        f"GET {M}/calendars",
        body={"value": [], "@odata.nextLink": "https://ailleurs.example/v1.0/"},
    )
    with pytest.raises(UnavailableError):
        outlook.calendars()
    assert {request.url.host for request in server.asked} == {"graph.microsoft.com"}


def test_a_list_without_an_end_is_dropped(server: FakeServer, google: GoogleAgenda) -> None:
    server.answer(f"GET {G}/users/me/calendarList", body={"nextPageToken": "encore"})
    with pytest.raises(UnavailableError):
        google.calendars()
    assert len(server.asked) == 100


@pytest.mark.parametrize("status", [400, 403, 429, 500, 302])
def test_a_refusal_is_not_tried_again(
    server: FakeServer, google: GoogleAgenda, status: int
) -> None:
    server.answer(f"GET {G}/users/me/calendarList", status)
    with pytest.raises(UnavailableError):
        google.calendars()
    assert len(server.asked) == 1


def test_a_removed_access_is_recognised(server: FakeServer, google: GoogleAgenda) -> None:
    server.answer(f"GET {G}/users/me/calendarList", 401)
    with pytest.raises(SignedOutError):
        google.calendars()
    assert len(server.asked) == 2


def test_an_access_refused_too_soon_is_renewed_once(server: FakeServer) -> None:
    """Après une mise en veille, l'ordinateur peut croire valable un accès qui ne l'est plus."""
    api = WebApi(GOOGLE_API_URL, server.client, lambda refused: "neuf" if refused else "vieux")
    server.answer(f"GET {G}/users/me/calendarList", 401)
    server.answer(f"GET {G}/users/me/calendarList", body={"items": []})
    assert GoogleAgenda(api).calendars() == []
    assert [r.headers["Authorization"] for r in server.asked] == ["Bearer vieux", "Bearer neuf"]


def test_an_answer_that_is_not_json_is_refused() -> None:
    page = httpx.MockTransport(lambda _: httpx.Response(200, text="<html>Wi-Fi de l'hôtel</html>"))
    api = WebApi(GOOGLE_API_URL, lambda: httpx.Client(transport=page), lambda _: "acces")
    with pytest.raises(UnavailableError, match="illisible"):
        GoogleAgenda(api).calendars()


def test_no_network_is_an_ordinary_problem() -> None:
    def _cut(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("moi@example.com introuvable", request=request)

    api = WebApi(
        GOOGLE_API_URL, lambda: httpx.Client(transport=httpx.MockTransport(_cut)), lambda _: "x"
    )
    with pytest.raises(UnavailableError) as caught:
        GoogleAgenda(api).calendars()
    assert "example" not in str(caught.value)
