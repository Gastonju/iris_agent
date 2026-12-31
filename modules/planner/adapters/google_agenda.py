"""Google Agenda (API Calendar v3)."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import UTC, date, datetime, timedelta
from datetime import time as day_time
from typing import Any
from urllib.parse import quote

from modules.planner.use_cases.sync_agenda import IRIS_CALENDAR, OnlineCalendar
from shared.accounts.errors import NotFoundError, UnavailableError
from shared.accounts.web_api import WebApi, identifier, items
from shared.agenda import MAX_NAME_CHARS, MAX_TITLE_CHARS, Event, EventKey
from shared.clean_text import clean_line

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
# Toujours dit à Google : seul, il écrirait à certains invités et pas à d'autres.
_NO_MAIL, _MAIL_TO_GUESTS = {"sendUpdates": "none"}, {"sendUpdates": "all"}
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
                    event = _event(calendar_id, item)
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

    def create(self, calendar_id: str, event: Event) -> str:
        """Crée un évènement."""
        body: dict[str, object] = {"summary": event.title}
        if event.place:
            body["location"] = event.place
        for side, moment in (("start", event.starts), ("end", event.ends)):
            body[side] = _without_empty(_side(moment, is_all_day=event.is_all_day))
        path = f"calendars/{quote(calendar_id, safe='')}/events"
        return identifier(self._api.call("POST", path, params=_NO_MAIL, body=body))

    def change(self, key: EventKey, before: Event, after: Event) -> str:
        """Change ce qui diffère entre `before` et `after`."""
        path = _event_path(key.calendar_id, key.event_id)
        # Google sait rendre un évènement effacé, et le ferait revenir si on le changeait.
        now = self._api.call("GET", path, params={"fields": _RIGHTS_FIELDS})
        if now.get("status") == "cancelled":
            raise NotFoundError("évènement effacé")
        tells_guests = _tells_guests(now)
        if _key(key.calendar_id, now) is None or (tells_guests and not before.tells_guests):
            # L'utilisateur n'a pas été prévenu que d'autres le verraient.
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
        params = _MAIL_TO_GUESTS if tells_guests else _NO_MAIL
        self._api.call("PATCH", path, params=params, body=body)
        return key.event_id

    def _replace_by_copy(self, key: EventKey, changes: Mapping[str, Any]) -> str:
        """Met un évènement ordinaire à la place : Google refuse de changer ceux de Gmail."""
        path = _event_path(key.calendar_id, key.event_id)
        original = self._api.call("GET", path, params={"fields": _COPIED_FIELDS})
        body = {**original, **changes}
        for side in ("start", "end"):
            body[side] = _without_empty(body[side])
        # La copie d'abord : une panne entre les deux laisse un double, jamais un trou.
        made = self._api.call(
            "POST",
            f"calendars/{quote(key.calendar_id, safe='')}/events",
            params=_NO_MAIL,
            body=body,
        )
        self.delete(key.calendar_id, key.event_id)
        return identifier(made)

    def delete(self, calendar_id: str, event_id: str, *, tells_guests: bool = False) -> None:
        """Efface un évènement, s'il existe encore."""
        params = _MAIL_TO_GUESTS if tells_guests else _NO_MAIL
        try:
            self._api.call("DELETE", _event_path(calendar_id, event_id), params=params)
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
    name = clean_line(item.get("summaryOverride") or item.get("summary"), MAX_NAME_CHARS)
    return OnlineCalendar(
        id=calendar_id,
        name=name or "Google Agenda",
        # L'agenda principal porte l'adresse du compte.
        owner=clean_line(calendar_id, MAX_NAME_CHARS) if is_main else "",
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


def _has_guests(item: Mapping[str, Any]) -> bool:
    return any(guest.get("self") is not True for guest in items(item, "attendees"))


def _tells_guests(item: Mapping[str, Any]) -> bool:
    """Une réunion de l'utilisateur : ses changements arrivent chez les invités."""
    organizer = item.get("organizer")
    is_mine = isinstance(organizer, dict) and organizer.get("self") is True
    return is_mine and _has_guests(item)


def _key(calendar_id: str, item: Mapping[str, Any]) -> EventKey | None:
    """`None` si l'utilisateur n'a pas à le changer, ou si Google le refuse.

    Un évènement importé, ou reçu de quelqu'un, est une copie : elle ne change que chez
    l'utilisateur.
    """
    kind = item.get("eventType", "default")
    if not item.get("id") or item.get("locked") is True or kind not in ("default", _FROM_GMAIL):
        return None
    if _tells_guests(item):
        # La copie qui remplace un évènement de Gmail n'aurait plus d'invités.
        is_changeable = kind != _FROM_GMAIL
    else:
        # La réunion d'un autre, que ses invités peuvent changer pour tout le monde.
        is_changeable = not (item.get("guestsCanModify") is True and _has_guests(item))
    return EventKey(calendar_id, str(item["id"])) if is_changeable else None


def _event(calendar_id: str, item: Mapping[str, Any]) -> Event | None:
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
        clean_line(item.get("summary"), MAX_TITLE_CHARS),
        clean_line(item.get("location"), MAX_TITLE_CHARS),
    )
    key = _key(calendar_id, item)
    return Event(title, place, starts, max(starts, ends), is_all_day, key, _tells_guests(item))


def _side(moment: datetime, *, is_all_day: bool) -> dict[str, str | None]:
    """Début ou fin. Ce qui est vide efface l'autre forme : Google refuse les deux ensemble."""
    if is_all_day:
        return {"date": moment.date().isoformat(), "dateTime": None, "timeZone": None}
    return {"date": None, "dateTime": moment.astimezone().isoformat()}


def _without_empty(side: Mapping[str, Any]) -> dict[str, Any]:
    """Un vide efface dans un changement, mais n'a pas de sens dans un nouvel évènement."""
    return {name: value for name, value in side.items() if value is not None}


def _local(moment: str) -> datetime:
    """Heure de l'ordinateur, sans fuseau."""
    return datetime.fromisoformat(moment).astimezone().replace(tzinfo=None, microsecond=0)


def _moment(day: date) -> str:
    return datetime.combine(day, day_time.min, tzinfo=UTC).isoformat()
