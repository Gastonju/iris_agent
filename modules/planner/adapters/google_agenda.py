"""Google Agenda (API Calendar v3)."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import UTC, date, datetime, timedelta
from datetime import time as day_time
from typing import Any
from urllib.parse import quote

from modules.planner.adapters.web_api import WebApi, identifier, items, text
from modules.planner.use_cases.sync_agenda import (
    IRIS_CALENDAR,
    NotFoundError,
    OnlineCalendar,
    UnavailableError,
)
from shared.agenda import MAX_NAME_CHARS, MAX_TITLE_CHARS, Event, EventKey

GOOGLE_API_URL = "https://www.googleapis.com/calendar/v3/"
_CREATED_BY_IRIS = "Créé par Iris Agent. Created by Iris Agent."
_PAGE_SIZE = 2500
# Seulement ce qui est montré : ni les invités, ni les descriptions ne quittent Google.
_RIGHTS_FIELDS = (
    "id,status,eventType,locked,guestsCanModify,organizer(self),attendees(self,responseStatus)"
)
_FIELDS = f"nextPageToken,items({_RIGHTS_FIELDS},summary,location,start,end)"
# Un vol ou une réservation que Google a lu dans un mail.
_FROM_GMAIL = "fromGmail"
# Ce que garde la copie d'un tel évènement.
_COPIED_FIELDS = "summary,description,location,start,end,colorId,reminders,transparency,visibility"
# Sans quoi Google écrit à certains invités.
_NO_MAIL = {"sendUpdates": "none"}
_CAN_EDIT_ROLES = ("owner", "writer")
_ONE_DAY = timedelta(days=1)


class GoogleAgenda:
    """Un compte Google."""

    def __init__(self, api: WebApi) -> None:
        """Prépare le compte.

        Args:
            api: Appels à `GOOGLE_API_URL`.
        """
        self._api = api

    def calendars(self) -> list[OnlineCalendar]:
        """Tous les agendas du compte."""
        pages = self._api.pages("users/me/calendarList", {}, _next("users/me/calendarList", {}))
        return [
            _calendar(item) for page in pages for item in items(page, "items") if item.get("id")
        ]

    def events(
        self, calendar_id: str, first: date, last: date, without: Collection[str]
    ) -> list[Event]:
        """Évènements de la période, chaque séance à part."""
        path = f"calendars/{quote(calendar_id, safe='')}/events"
        params: dict[str, str | int] = {
            "singleEvents": "true",
            "timeMin": _moment(first),
            "timeMax": _moment(last),
            "maxResults": _PAGE_SIZE,
            "fields": _FIELDS,
        }
        found = []
        for page in self._api.pages(path, params, _next(path, params)):
            for item in items(page, "items"):
                if item.get("id") not in without and _is_wanted(item):
                    event = _event(item, _key(calendar_id, item))
                    if event is not None:
                        found.append(event)
        return found

    def create_calendar(self, name: str) -> str:
        """Crée un agenda et rend son identifiant."""
        body = {"summary": name, "description": _CREATED_BY_IRIS}
        return identifier(self._api.call("POST", "calendars", body=body))

    def save(self, calendar_id: str, event_id: str | None, uid: str, title: str, day: date) -> str:
        """Crée ou remplace un évènement d'une journée."""
        # Google accepte un identifiant choisi, fait de chiffres et des lettres « a » à « v » :
        # celui de la tâche. Un envoi coupé puis refait retombe sur le même évènement.
        event_id = event_id or uid.partition("@")[0].replace("-", "")
        path = f"calendars/{quote(calendar_id, safe='')}/events"
        body = {
            "summary": title,
            "start": {"date": day.isoformat()},
            "end": {"date": (day + _ONE_DAY).isoformat()},
            "transparency": "transparent",
            "status": "confirmed",
        }
        try:
            self._api.call("PUT", f"{path}/{quote(event_id, safe='')}", body=body)
        except NotFoundError:
            self._api.call("POST", path, body={**body, "id": event_id})
        return event_id

    def change(self, key: EventKey, before: Event, after: Event) -> str:
        """Change ce qui diffère entre `before` et `after`."""
        path = _event_path(key.calendar_id, key.event_id)
        # Google sait rendre un évènement effacé, et le ferait revenir si on le changeait.
        now = self._api.call("GET", path, params={"fields": _RIGHTS_FIELDS})
        if now.get("status") == "cancelled":
            raise NotFoundError("évènement effacé")
        if _key(key.calendar_id, now) is None:
            raise UnavailableError("évènement partagé entre-temps")
        body: dict[str, object] = {}
        if after.title != before.title:
            body["summary"] = after.title
        if after.place != before.place:
            body["location"] = after.place
        if after.span != before.span:
            body["start"] = _side(after.starts, is_all_day=after.is_all_day)
            body["end"] = _side(after.ends, is_all_day=after.is_all_day)
        if now.get("eventType") == _FROM_GMAIL:
            return self._replace_by_copy(key, body)
        self._api.call("PATCH", path, params=_NO_MAIL, body=body)
        return key.event_id

    def _replace_by_copy(self, key: EventKey, changes: Mapping[str, Any]) -> str:
        """Met un évènement ordinaire à la place : Google refuse de changer ceux de Gmail."""
        path = _event_path(key.calendar_id, key.event_id)
        original = self._api.call("GET", path, params={"fields": _COPIED_FIELDS})
        body = {**original, **changes}
        for side in ("start", "end"):
            # Un vide efface dans un changement, mais n'a pas de sens dans un nouvel évènement.
            body[side] = {name: value for name, value in body[side].items() if value is not None}
        # La copie d'abord : une panne entre les deux laisse un double, jamais un trou.
        made = self._api.call(
            "POST",
            f"calendars/{quote(key.calendar_id, safe='')}/events",
            params=_NO_MAIL,
            body=body,
        )
        self.delete(key.calendar_id, key.event_id)
        return identifier(made)

    def delete(self, calendar_id: str, event_id: str) -> None:
        """Efface un évènement, s'il existe encore."""
        try:
            self._api.call("DELETE", _event_path(calendar_id, event_id), params=_NO_MAIL)
        except NotFoundError:
            return


def _event_path(calendar_id: str, event_id: str) -> str:
    return f"calendars/{quote(calendar_id, safe='')}/events/{quote(event_id, safe='')}"


def _next(path: str, params: Mapping[str, str | int]) -> Any:
    def _page_after(page: Mapping[str, Any]) -> tuple[str, dict[str, str | int]] | None:
        token = page.get("nextPageToken")
        return (path, {**params, "pageToken": token}) if isinstance(token, str) else None

    return _page_after


def _calendar(item: Mapping[str, Any]) -> OnlineCalendar:
    calendar_id, is_main = str(item["id"]), item.get("primary") is True
    name = text(item.get("summaryOverride") or item.get("summary"), MAX_NAME_CHARS)
    return OnlineCalendar(
        id=calendar_id,
        name=name or "Google Agenda",
        # L'agenda principal porte l'adresse du compte.
        owner=text(calendar_id, MAX_NAME_CHARS) if is_main else "",
        is_main=is_main,
        # « freeBusyReader » : seulement les heures prises de quelqu'un d'autre, sans titre.
        is_shown=item.get("selected") is True and item.get("accessRole") != "freeBusyReader",
        is_iris=item.get("summary") == IRIS_CALENDAR
        and item.get("description") == _CREATED_BY_IRIS,
        can_edit=item.get("accessRole") in _CAN_EDIT_ROLES,
    )


def _is_wanted(item: Mapping[str, Any]) -> bool:
    if item.get("status") == "cancelled" or item.get("eventType") == "workingLocation":
        return False
    return not any(
        guest.get("self") is True and guest.get("responseStatus") == "declined"
        for guest in items(item, "attendees")
    )


def _key(calendar_id: str, item: Mapping[str, Any]) -> EventKey | None:
    """`None` si le changer toucherait quelqu'un d'autre, ou si Google le refuse.

    Un évènement importé, ou reçu de quelqu'un, est une copie : elle ne change que chez
    l'utilisateur.
    """
    organizer = item.get("organizer")
    is_mine = isinstance(organizer, dict) and organizer.get("self") is True
    is_shared = is_mine or item.get("guestsCanModify") is True
    has_guests = any(guest.get("self") is not True for guest in items(item, "attendees"))
    is_usual = item.get("eventType", "default") in ("default", _FROM_GMAIL)
    if (is_shared and has_guests) or not is_usual or item.get("locked") is True:
        return None
    if not item.get("id"):
        return None
    return EventKey(calendar_id, str(item["id"]))


def _event(item: Mapping[str, Any], key: EventKey | None) -> Event | None:
    """L'évènement, `None` si ses dates sont illisibles."""
    try:
        start, end = item["start"], item["end"]
        is_all_day = "date" in start
        if is_all_day:
            starts = datetime.combine(date.fromisoformat(start["date"]), day_time.min)
            ends = datetime.combine(date.fromisoformat(end["date"]), day_time.min)
        else:
            starts, ends = _local(start["dateTime"]), _local(end["dateTime"])
    except (KeyError, TypeError, ValueError, OSError, OverflowError):
        return None
    title, place = (
        text(item.get("summary"), MAX_TITLE_CHARS),
        text(item.get("location"), MAX_TITLE_CHARS),
    )
    return Event(title, place, starts, max(starts, ends), is_all_day, key)


def _side(moment: datetime, *, is_all_day: bool) -> dict[str, str | None]:
    """Début ou fin. Ce qui est vide efface l'autre forme : Google refuse les deux ensemble."""
    if is_all_day:
        return {"date": moment.date().isoformat(), "dateTime": None, "timeZone": None}
    return {"date": None, "dateTime": moment.astimezone().isoformat()}


def _local(moment: str) -> datetime:
    """Heure de l'ordinateur, sans fuseau."""
    return datetime.fromisoformat(moment).astimezone().replace(tzinfo=None, microsecond=0)


def _moment(day: date) -> str:
    return datetime.combine(day, day_time.min, tzinfo=UTC).isoformat()
