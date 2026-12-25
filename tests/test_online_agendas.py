"""Tests des échanges avec Google Agenda et Outlook, contre de faux serveurs."""

from __future__ import annotations

from datetime import UTC, date, datetime

import httpx
import pytest

from modules.planner.adapters.google_agenda import GOOGLE_API_URL, GoogleAgenda
from modules.planner.adapters.outlook_agenda import OUTLOOK_API_URL, OutlookAgenda
from modules.planner.adapters.web_api import WebApi
from modules.planner.use_cases.sync_agenda import SignedOutError, UnavailableError
from tests._fake_agendas import FakeServer

G, M = "/calendar/v3", "/v1.0/me"
FIRST, LAST = date(2025, 12, 25), date(2028, 12, 24)
UID = "0f8fad5b-d9cb-469f-a165-70867728950e@iris-agent"
DAY = date(2027, 1, 31)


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
                {"id": "a", "name": "Calendrier", "isDefaultCalendar": True, "owner": owner},
                {"id": "b", "name": "Iris"},
            ]
        },
    )
    main, iris = outlook.calendars()
    assert main.is_main and main.owner == "moi@example.com" and not main.is_iris
    assert iris.is_iris and iris.is_shown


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
