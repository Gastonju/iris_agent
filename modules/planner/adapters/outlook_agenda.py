"""Agenda Outlook et Microsoft 365 (API Microsoft Graph v1.0)."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import UTC, date, datetime, timedelta
from datetime import time as day_time
from typing import Any
from urllib.parse import quote
from uuid import uuid4

from modules.planner.use_cases.sync_agenda import IRIS_CALENDAR, OnlineCalendar
from shared.accounts.errors import NotFoundError
from shared.accounts.web_api import WebApi, identifier, items
from shared.agenda import MAX_NAME_CHARS, MAX_TITLE_CHARS, Event, EventKey
from shared.clean_text import clean_line

OUTLOOK_API_URL = "https://graph.microsoft.com/v1.0/"
_PAGE_SIZE = 500
# Seulement ce qui est montré : jamais le texte. Les invités disent s'il y en a, et sont oubliés.
_FIELDS = "id,subject,start,end,isAllDay,location,isCancelled,responseStatus,isOrganizer,attendees"
_CALENDAR_FIELDS = "id,name,isDefaultCalendar,owner,canEdit"
_ONE_DAY = timedelta(days=1)
_HALF_DAY = timedelta(hours=12)


class OutlookAgenda:
    """Un compte Microsoft, personnel ou d'une école."""

    def __init__(self, api: WebApi, time_zone: str) -> None:
        """Prépare le compte.

        Args:
            api: Appels à `OUTLOOK_API_URL`.
            time_zone: Fuseau de l'ordinateur, comme « Europe/Paris ». Une journée créée dans un
                autre fuseau s'étale sur deux jours dans certaines versions d'Outlook.
        """
        self._api, self._time_zone = api, time_zone

    def calendars(self) -> list[OnlineCalendar]:
        """Tous les agendas du compte."""
        params: dict[str, str | int] = {"$select": _CALENDAR_FIELDS, "$top": 100}
        pages = self._api.pages("me/calendars", params, _next)
        return [
            _calendar(item) for page in pages for item in items(page, "value") if item.get("id")
        ]

    def events(
        self, calendar_id: str, first: date, last: date, without: Collection[str]
    ) -> list[Event]:
        """Évènements de la période, chaque séance à part."""
        params: dict[str, str | int] = {
            "startDateTime": f"{first.isoformat()}T00:00:00Z",
            "endDateTime": f"{last.isoformat()}T00:00:00Z",
            "$select": _FIELDS,
            "$top": _PAGE_SIZE,
        }
        path = f"me/calendars/{quote(calendar_id, safe='')}/calendarView"
        found = []
        for page in self._api.pages(path, params, _next):
            for item in items(page, "value"):
                if item.get("id") not in without and _is_wanted(item):
                    event = _event(calendar_id, item)
                    if event is not None:
                        found.append(event)
        return found

    def create_calendar(self, name: str) -> str:
        """Crée un agenda et rend son identifiant."""
        return identifier(self._api.call("POST", "me/calendars", body={"name": name}))

    def save(self, calendar_id: str, event_id: str | None, uid: str, title: str, day: date) -> str:
        """Crée ou remplace un évènement d'une journée."""
        body: dict[str, object] = {
            "subject": title,
            "isAllDay": True,
            "start": self._midnight(day),
            "end": self._midnight(day + _ONE_DAY),
            "showAs": "free",
            "isReminderOn": False,
        }
        transaction = uid
        if event_id is not None:
            try:
                self._api.call("PATCH", f"me/events/{quote(event_id, safe='')}", body=body)
                return event_id
            except NotFoundError:
                # Effacé dans Outlook, puis changé dans Iris : un nouvel envoi, pas une répétition.
                transaction = str(uuid4())
        # Un envoi coupé puis refait avec le même numéro ne crée pas de doublon.
        body["transactionId"] = transaction
        path = f"me/calendars/{quote(calendar_id, safe='')}/events"
        return identifier(self._api.call("POST", path, body=body))

    def create(self, calendar_id: str, event: Event) -> str:
        """Crée un évènement."""
        body: dict[str, object] = {
            "subject": event.title,
            "isAllDay": event.is_all_day,
            "start": self._side(event.starts),
            "end": self._side(event.ends),
        }
        if event.place:
            body["location"] = {"displayName": event.place}
        path = f"me/calendars/{quote(calendar_id, safe='')}/events"
        return identifier(self._api.call("POST", path, body=body))

    def change(self, key: EventKey, before: Event, after: Event) -> str:
        """Change ce qui diffère entre `before` et `after`. Outlook prévient seul les invités."""
        body: dict[str, object] = {}
        if after.title != before.title:
            body["subject"] = after.title
        if after.place != before.place:
            body["location"] = {"displayName": after.place}
        if after.span != before.span:
            body["isAllDay"] = after.is_all_day
            body["start"], body["end"] = self._side(after.starts), self._side(after.ends)
        self._api.call("PATCH", f"me/events/{quote(key.event_id, safe='')}", body=body)
        return key.event_id

    def delete(self, calendar_id: str, event_id: str, *, tells_guests: bool = False) -> None:
        """Efface un évènement, s'il existe encore. Outlook prévient seul les invités."""
        try:
            self._api.call("DELETE", f"me/events/{quote(event_id, safe='')}")
        except NotFoundError:
            return

    def _midnight(self, day: date) -> dict[str, str]:
        return self._side(datetime.combine(day, day_time.min))

    def _side(self, moment: datetime) -> dict[str, str]:
        return {"dateTime": moment.isoformat(), "timeZone": self._time_zone}


def _next(page: Mapping[str, Any]) -> tuple[str, None] | None:
    link = page.get("@odata.nextLink")
    return (link, None) if isinstance(link, str) else None


def _calendar(item: Mapping[str, Any]) -> OnlineCalendar:
    owner = item.get("owner")
    name = clean_line(item.get("name"), MAX_NAME_CHARS)
    return OnlineCalendar(
        id=str(item["id"]),
        name=name or "Outlook",
        owner=clean_line(owner.get("address"), MAX_NAME_CHARS) if isinstance(owner, dict) else "",
        is_main=item.get("isDefaultCalendar") is True,
        is_shown=True,
        # Outlook refuse deux agendas du même nom, et n'a pas de place pour une marque.
        is_iris=item.get("name") == IRIS_CALENDAR,
        can_edit=item.get("canEdit") is True,
    )


def _is_wanted(item: Mapping[str, Any]) -> bool:
    answer = item.get("responseStatus")
    is_declined = isinstance(answer, dict) and answer.get("response") == "declined"
    return item.get("isCancelled") is not True and not is_declined


def _tells_guests(item: Mapping[str, Any]) -> bool:
    """Une réunion de l'utilisateur. Une invitation reçue, elle, ne change que chez lui."""
    return item.get("isOrganizer") is not False and bool(item.get("attendees"))


def _event(calendar_id: str, item: Mapping[str, Any]) -> Event | None:
    """L'évènement, `None` si ses dates sont illisibles."""
    is_all_day = item.get("isAllDay") is True
    try:
        # Sans demande contraire, Outlook donne toutes les heures en temps universel.
        starts, ends = (
            datetime.fromisoformat(item[side]["dateTime"]).replace(tzinfo=UTC, microsecond=0)
            for side in ("start", "end")
        )
        if is_all_day:
            starts, ends = _nearest_midnight(starts), _nearest_midnight(ends)
        else:
            starts, ends = (day.astimezone().replace(tzinfo=None) for day in (starts, ends))
    except (KeyError, TypeError, ValueError, OSError, OverflowError):
        return None
    place = item.get("location")
    return Event(
        clean_line(item.get("subject"), MAX_TITLE_CHARS),
        clean_line(place.get("displayName"), MAX_TITLE_CHARS) if isinstance(place, dict) else "",
        starts,
        max(starts, ends),
        is_all_day,
        EventKey(calendar_id, str(item["id"])) if item.get("id") else None,
        _tells_guests(item),
    )


def _nearest_midnight(moment: datetime) -> datetime:
    """Une journée commence à minuit quelque part : 23 h la veille en temps universel, à Paris."""
    return datetime.combine((moment + _HALF_DAY).date(), day_time.min)
