"""Synchronise un compte en ligne : ses évènements vers Iris, les tâches datées vers lui.

Seule, Iris n'écrit que dans un agenda à part, « Iris », et n'y change que ce qu'elle y a mis. Elle
ne touche à un évènement de l'utilisateur que quand il le demande (`OnlineAgenda.change`).
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Protocol

from modules.planner.sync_memory import SentTask, SyncMemory
from modules.planner.task_list import Task
from modules.planner.task_title import title_elsewhere
from shared.agenda import Agenda, Event, EventKey

IRIS_CALENDAR = "Iris"
# Même période que les agendas importés d'un fichier.
_PAST = timedelta(days=365)
_FUTURE = timedelta(days=730)
_MAX_EVENTS = 20_000
_DONE_MARK = "✓ "


class AgendaError(Exception):
    """Le compte en ligne n'a pas répondu comme prévu. Le message ne cite jamais l'agenda."""


class SignedOutError(AgendaError):
    """L'accès a été retiré ou a expiré : l'utilisateur doit se reconnecter."""


class MissingAccessError(AgendaError):
    """L'utilisateur n'a pas donné tous les accès dont Iris a besoin."""


class AlreadyConnectedError(AgendaError):
    """Ce compte est déjà connecté à une autre place."""


class UnavailableError(AgendaError):
    """Pas de réseau, service en panne ou limite atteinte : réessayer plus tard."""


class NotFoundError(AgendaError):
    """L'évènement ou l'agenda n'existe plus."""


@dataclass(frozen=True)
class OnlineCalendar:
    """Un agenda du compte. `is_iris` : c'est celui qu'Iris y a créé.

    `can_edit` : l'utilisateur a le droit d'en changer les évènements.
    """

    id: str = field(repr=False)
    name: str = field(repr=False)
    owner: str = field(repr=False)
    is_main: bool
    is_shown: bool
    is_iris: bool
    can_edit: bool = False


class OnlineAgenda(Protocol):
    """Ce que chaque service (Google, Outlook) sait faire. Tout peut lever `AgendaError`."""

    def calendars(self) -> Sequence[OnlineCalendar]:
        """Tous les agendas du compte, même ceux que l'utilisateur a masqués."""
        ...

    def events(
        self, calendar_id: str, first: date, last: date, without: Collection[str]
    ) -> Sequence[Event]:
        """Évènements de la période, chaque séance à part, sauf ceux de `without`.

        Sans `key` : ceux qu'Iris ne doit pas changer.
        """
        ...

    def create_calendar(self, name: str) -> str:
        """Crée un agenda et rend son identifiant."""
        ...

    def save(self, calendar_id: str, event_id: str | None, uid: str, title: str, day: date) -> str:
        """Crée ou remplace un évènement d'une journée, et rend son identifiant.

        Args:
            calendar_id: Agenda « Iris ».
            event_id: Évènement à remplacer, `None` pour un nouveau.
            uid: Nom unique de la tâche : la créer deux fois ne fait pas de doublon.
            title: Titre.
            day: Jour.
        """
        ...

    def create(self, calendar_id: str, event: Event) -> str:
        """Crée un évènement que l'utilisateur vient de demander, et rend son identifiant.

        Args:
            calendar_id: Agenda « Iris ».
            event: Évènement. Sa `key` est ignorée, et il n'a pas d'invités.
        """
        ...

    def change(self, key: EventKey, before: Event, after: Event) -> str:
        """Change un évènement de l'utilisateur, à sa demande. Une séance ne change pas les autres.

        Si `before.tells_guests`, les invités reçoivent un mail.

        Args:
            key: Évènement.
            before: Tel que l'utilisateur l'a vu. Seul ce qui diffère est envoyé : le reste a pu
                changer entre-temps, ou être plus long que ce qu'Iris en montre.
            after: Tel qu'il le veut.

        Returns:
            L'identifiant de l'évènement, qui peut avoir changé.
        """
        ...

    def delete(self, calendar_id: str, event_id: str, *, tells_guests: bool = False) -> None:
        """Efface un évènement. S'il n'existe plus, ne fait rien.

        Args:
            calendar_id: Agenda.
            event_id: Évènement.
            tells_guests: C'est une réunion de l'utilisateur : ses invités reçoivent un mail.
        """
        ...


@dataclass(frozen=True)
class SyncResult:
    """Ce que le compte contient maintenant."""

    account_id: str = field(repr=False)
    owner: str = field(repr=False)
    agendas: tuple[Agenda, ...] = field(repr=False)


def sync(
    online: OnlineAgenda,
    memory_of: Callable[[str], SyncMemory],
    tasks: Sequence[Task],
    today: date,
    others: Collection[str] = (),
) -> SyncResult:
    """Envoie les tâches datées, puis lit les agendas. Peut durer plusieurs secondes.

    Args:
        online: Compte en ligne.
        memory_of: Donne ce qu'Iris a déjà envoyé dans un compte, d'après son identifiant.
        tasks: Tâches que ce compte doit avoir. Aucune : celles déjà envoyées sont retirées.
        today: Date du jour.
        others: Identifiants des autres comptes connectés.

    Raises:
        AlreadyConnectedError: Ce compte est un des `others`. Rien n'y a été changé.
        AgendaError: Le compte ne répond pas. Ce qui est déjà envoyé est retenu.
        sqlite3.Error: Disque plein ou fichier abîmé.
    """
    calendars = online.calendars()
    # L'agenda principal existe toujours, et son identifiant est propre au compte.
    main = next((calendar for calendar in calendars if calendar.is_main), None)
    account_id, owner = (main.id, main.owner) if main is not None else ("", "")
    if account_id in others:
        raise AlreadyConnectedError("compte déjà connecté")
    memory = memory_of(account_id)
    wanted = {
        task.uid: ((_DONE_MARK if task.is_done else "") + title_elsewhere(task), task.due)
        for task in tasks
        if task.due is not None
    }
    iris_id = _iris_calendar(online, memory, calendars, is_needed=bool(wanted))
    if iris_id is not None:
        _send(online, memory, iris_id, wanted)
    own_ids = {sent.event_id for sent in memory.sent().values()}
    agendas = []
    for calendar in calendars:
        # Dans l'agenda « Iris », le reste vient d'un autre ordinateur de l'utilisateur.
        is_own = calendar.id == iris_id
        if not (calendar.is_shown or is_own):
            continue
        try:
            events = online.events(
                calendar.id, today - _PAST, today + _FUTURE, own_ids if is_own else ()
            )
        except NotFoundError:
            # Un agenda partagé puis supprimé par son auteur : les autres passent quand même.
            continue
        if not calendar.can_edit:
            events = [replace(event, key=None) for event in events]
        if events:
            agendas.append(Agenda(calendar.name, tuple(events)))
    if sum(len(agenda.events) for agenda in agendas) > _MAX_EVENTS:
        raise UnavailableError("trop d'évènements")
    return SyncResult(account_id, owner, tuple(agendas))


def add_event(online: OnlineAgenda, memory_of: Callable[[str], SyncMemory], event: Event) -> Event:
    """Crée un évènement dans l'agenda « Iris » du compte. Jamais pendant un `sync` du même compte.

    Args:
        online: Compte en ligne.
        memory_of: Voir `sync`.
        event: Évènement que l'utilisateur vient de demander.

    Returns:
        L'évènement, avec sa place dans le compte.

    Raises:
        AgendaError: Le compte ne répond pas.
        sqlite3.Error: Disque plein ou fichier abîmé.
    """
    calendars = online.calendars()
    account_id = next((calendar.id for calendar in calendars if calendar.is_main), "")
    iris_id = _iris_calendar(online, memory_of(account_id), calendars, is_needed=True)
    if iris_id is None:
        raise UnavailableError("pas d'agenda où écrire")
    return replace(event, key=EventKey(iris_id, online.create(iris_id, event)))


def _iris_calendar(
    online: OnlineAgenda,
    memory: SyncMemory,
    calendars: Sequence[OnlineCalendar],
    *,
    is_needed: bool,
) -> str | None:
    known = memory.calendar_id
    if known is not None and any(calendar.id == known for calendar in calendars):
        return known
    # Pas encore créé, ou effacé par l'utilisateur.
    memory.forget_calendar()
    found = next((calendar.id for calendar in calendars if calendar.is_iris), None)
    if found is None and is_needed:
        found = online.create_calendar(IRIS_CALENDAR)
    if found is not None:
        memory.calendar_id = found
    return found


def _send(
    online: OnlineAgenda, memory: SyncMemory, iris_id: str, wanted: dict[str, tuple[str, date]]
) -> None:
    """Met l'agenda « Iris » au même point que les tâches, un changement à la fois."""
    sent = memory.sent()
    for uid in sent.keys() - wanted.keys():
        online.delete(iris_id, sent[uid].event_id)
        memory.forget(uid)
    for uid, (title, day) in wanted.items():
        before = sent.get(uid)
        if before is not None and (before.title, before.due) == (title, day):
            continue
        event_id = online.save(iris_id, before.event_id if before else None, uid, title, day)
        memory.remember(uid, SentTask(event_id, title, day))
