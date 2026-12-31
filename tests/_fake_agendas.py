"""Faux serveurs Google et Outlook, en mémoire : aucun test ne sort sur Internet."""

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Any
from urllib.parse import parse_qs

import httpx

from modules.planner.use_cases.sync_agenda import OnlineCalendar
from shared.accounts.errors import AccountError, NotFoundError
from shared.agenda import MAX_TITLE_CHARS, Event, EventKey
from shared.clean_text import clean_line


@dataclass
class FakeServer:
    """Répond ce qu'on lui a préparé, et retient ce qu'on lui a demandé.

    `answers` associe « MÉTHODE /chemin » à une ou plusieurs réponses ; la dernière se répète.
    """

    answers: dict[str, list[httpx.Response]] = field(default_factory=dict)
    asked: list[httpx.Request] = field(default_factory=list)

    def answer(self, question: str, status: int = 200, body: object = None) -> None:
        """Prépare une réponse."""
        response = httpx.Response(status, json={} if body is None else body)
        self.answers.setdefault(question, []).append(response)

    def client(self) -> httpx.Client:
        """Client branché sur ce serveur."""
        return httpx.Client(transport=httpx.MockTransport(self._handle))

    def bodies(self, method: str) -> list[dict[str, Any]]:
        """Contenus JSON envoyés avec cette méthode."""
        return [json.loads(r.content) for r in self.asked if r.method == method and r.content]

    def forms(self) -> list[dict[str, str]]:
        """Formulaires envoyés (demandes d'accès)."""
        return [{k: v[0] for k, v in parse_qs(r.content.decode()).items()} for r in self.asked]

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        prepared = self.answers.get(f"{request.method} {request.url.path}")
        if not prepared:
            return httpx.Response(404, json={})
        response = prepared.pop(0) if len(prepared) > 1 else prepared[0]
        return httpx.Response(response.status_code, content=response.content)


class FakeOnline:
    """Compte en mémoire, qui peut tomber en panne après quelques appels."""

    def __init__(self, *calendars: OnlineCalendar) -> None:
        self.known = list(calendars)
        self.shown: dict[str, list[tuple[str, Event]]] = {}
        self.saved: dict[str, tuple[str, date]] = {}
        self.deleted: list[str] = []
        self.told: list[str] = []
        self.added: list[tuple[str, Event]] = []
        self.changed: list[tuple[EventKey, Event, Event]] = []
        self.new_id = ""
        self.gone: set[str] = set()
        self.created: list[str] = []
        self.problem: AccountError | None = None
        self.saves_before_problem = 1_000

    def calendars(self) -> Sequence[OnlineCalendar]:
        """Voir `OnlineAgenda`."""
        if self.problem is not None and self.saves_before_problem == 1_000:
            raise self.problem
        return self.known

    def events(
        self, calendar_id: str, first: date, last: date, without: Collection[str]
    ) -> Sequence[Event]:
        """Voir `OnlineAgenda`."""
        if calendar_id in self.gone:
            raise NotFoundError
        return [event for number, event in self.shown.get(calendar_id, []) if number not in without]

    def create_calendar(self, name: str) -> str:
        """Voir `OnlineAgenda`."""
        self.created.append(name)
        number = f"iris{len(self.created)}"
        self.known.append(OnlineCalendar(number, name, "", False, True, True, can_edit=True))
        return number

    def save(self, calendar_id: str, event_id: str | None, uid: str, title: str, day: date) -> str:
        """Voir `OnlineAgenda`."""
        if calendar_id not in {calendar.id for calendar in self.known}:
            raise NotFoundError
        if self.saves_before_problem == 0 and self.problem is not None:
            raise self.problem
        self.saves_before_problem -= self.saves_before_problem != 1_000
        event_id = event_id or f"e-{uid}"
        self.saved[event_id] = (title, day)
        return event_id

    def create(self, calendar_id: str, event: Event) -> str:
        """Voir `OnlineAgenda`."""
        if self.problem is not None:
            raise self.problem
        self.added.append((calendar_id, event))
        number = f"n{len(self.added)}"
        # Relu plus tard comme le font Google et Outlook.
        read = replace(
            event,
            title=clean_line(event.title, MAX_TITLE_CHARS),
            place=clean_line(event.place, MAX_TITLE_CHARS),
            key=EventKey(calendar_id, number),
        )
        self.shown.setdefault(calendar_id, []).append((number, read))
        return number

    def change(self, key: EventKey, before: Event, after: Event) -> str:
        """Voir `OnlineAgenda`."""
        if self.problem is not None:
            raise self.problem
        self.changed.append((key, before, after))
        return self.new_id or key.event_id

    def delete(self, calendar_id: str, event_id: str, *, tells_guests: bool = False) -> None:
        """Voir `OnlineAgenda`."""
        if self.problem is not None:
            raise self.problem
        self.deleted.append(event_id)
        if tells_guests:
            self.told.append(event_id)
        self.saved.pop(event_id, None)
