"""Garde les comptes en ligne à jour, en arrière-plan.

Une demande à la fois par compte, toutes les demi-heures, à l'ouverture du calendrier et après un
changement dans les tâches. Chaque PC parle directement à Google ou Outlook : aucun serveur d'Iris.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import webbrowser
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from functools import partial
from itertools import groupby

from PySide6.QtCore import QObject, QTimer, QTimeZone, Signal

from modules.planner.adapters.google_agenda import GOOGLE_API_URL, GoogleAgenda
from modules.planner.adapters.outlook_agenda import OUTLOOK_API_URL, OutlookAgenda
from modules.planner.adapters.provider import GOOGLE, OUTLOOK
from modules.planner.planner_calendar import PlannerCalendar
from modules.planner.planner_db import PlannerDb
from modules.planner.sync_memory import SyncMemory
from modules.planner.task_list import TaskList
from modules.planner.use_cases.sync_agenda import (
    AlreadyConnectedError,
    OnlineAgenda,
    SyncResult,
    add_event,
    sync,
)
from shared.accounts.account_access import AccountAccess, Grant
from shared.accounts.errors import (
    AccountError,
    MissingAccessError,
    NotFoundError,
    SignedOutError,
    SignInRefusedError,
)
from shared.accounts.provider import Identity, Provider, read_identities
from shared.accounts.sign_in import sign_in
from shared.accounts.web_api import WebApi, network
from shared.agenda import (
    MAX_TITLE_CHARS,
    Account,
    AccountStatus,
    Event,
    EventProblem,
    Saved,
)
from shared.clean_text import clean_line

logger = logging.getLogger(__name__)

_EVERY_MS = 30 * 60 * 1000
# Le démarrage d'Iris passe d'abord.
_FIRST_MS = 8_000
# Plusieurs devoirs notés d'affilée partent ensemble.
_AFTER_TASK_MS = 4_000
_FRESH = timedelta(minutes=2)
# Comptes d'un même service. Chaque place vide coûte une lecture du trousseau au démarrage.
_MAX_ACCOUNTS = 5

Run = Callable[[Callable[[], None]], None]
SignIn = Callable[[Callable[[], bool]], Grant]


@dataclass
class Link:
    """Une place pour un compte, et où il en est."""

    key: str
    provider: Provider
    access: AccountAccess
    online: OnlineAgenda
    memory_of: Callable[[str], SyncMemory]
    sign_in: SignIn
    status: AccountStatus = AccountStatus.SIGNED_OUT
    # Connus après la première lecture. L'identifiant ne change jamais, l'adresse est montrée.
    account_id: str = ""
    owner: str = ""
    synced_at: datetime | None = None
    # Change à chaque connexion ou déconnexion : une réponse d'avant est jetée.
    turn: int = 0
    is_running: bool = False
    is_asked_again: bool = False
    # Un ajout attend la fin d'une lecture : elle effacerait l'évènement du calendrier d'Iris, et
    # deux agendas « Iris » pourraient naître dans le compte.
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


class AgendaSync(QObject):
    """Les comptes en ligne, pour la fenêtre d'Iris. Tout s'appelle depuis le fil Qt."""

    changed = Signal()
    # Fin d'un `change_event` : `None`, ou l'`EventProblem` qui l'a empêché.
    event_changed = Signal(object)
    # Suite à exécuter sur le fil Qt, envoyée par un autre fil.
    _next = Signal(object)

    def __init__(
        self,
        calendar: PlannerCalendar,
        tasks: TaskList,
        links: Sequence[Link],
        run: Run | None = None,
    ) -> None:
        """Reprend les comptes déjà connectés.

        Args:
            calendar: Où ranger les évènements lus.
            tasks: Tâches à envoyer.
            links: Places pour des comptes, dans l'ordre où elles se remplissent.
            run: Exécute un travail lent (un fil à part par défaut).
        """
        super().__init__()
        self._calendar, self._tasks = calendar, tasks
        self._links = {link.key: link for link in links}
        self._run = run or _in_thread
        self._next.connect(lambda step: step())
        for link in links:
            if link.access.is_signed_in:
                link.status = AccountStatus.READY
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._sync_all)
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.timeout.connect(self._sync_all)
        if links:
            tasks.on_changed = lambda: self._soon.start(_AFTER_TASK_MS)

    def start(self) -> None:
        """Commence à suivre les comptes, s'il y en a à proposer."""
        if not self._links:
            return
        for link in self._links.values():
            self._drop_events_without_access(link)
        self._timer.start(_EVERY_MS)
        self._soon.start(_FIRST_MS)

    def accounts(self) -> tuple[Account, ...]:
        """Les comptes de chaque service, puis une place libre quand ils sont tous connectés."""
        shown: list[Account] = []
        for _service, links in groupby(self._links.values(), lambda link: link.provider.key):
            used: list[Account] = []
            free: list[Account] = []
            for link in links:
                account = Account(
                    link.key, link.provider.name, link.status, link.owner, link.synced_at
                )
                (free if link.status is AccountStatus.SIGNED_OUT else used).append(account)
            is_settled = all(account.is_connected for account in used)
            shown += used + (free[:1] if is_settled else [])
        return tuple(shown)

    def refresh(self) -> None:
        """Relit les comptes, sauf ceux lus à l'instant."""
        for link in self._links.values():
            if link.synced_at is None or datetime.now() - link.synced_at > _FRESH:
                self._sync(link)

    def connect_account(self, key: str) -> None:
        """Ouvre la page de connexion dans le navigateur."""
        link = self._links[key]
        turn = self._begin(link, AccountStatus.SIGNING_IN)

        def _work() -> None:
            try:
                grant = link.sign_in(lambda: link.turn != turn)
            except Exception as error:
                self._next.emit(partial(self._not_signed_in, link, turn, error))
            else:
                self._next.emit(partial(self._signed_in, link, turn, grant))

        self._run(_work)

    def cancel(self, key: str) -> None:
        """N'attend plus la réponse du navigateur."""
        self._begin(self._links[key], AccountStatus.SIGNED_OUT)

    def disconnect_account(self, key: str) -> None:
        """Rend l'accès et retire les évènements du compte. À n'appeler qu'après confirmation.

        Raises:
            sqlite3.Error: Les évènements n'ont pas pu être retirés.
        """
        link = self._links[key]
        token = link.access.forget()
        self._begin(link, AccountStatus.SIGNED_OUT)
        if token is not None:
            self._run(lambda: link.access.give_back(token))
        self._calendar.keep_account(key, ())
        # Un autre compte reçoit peut-être les tâches à sa place.
        self._sync_all()

    def change_event(self, before: Event, after: Event | None) -> None:
        """Change un évènement dans son compte, puis émet `event_changed`.

        À n'appeler que si l'utilisateur vient de le demander. Si `before.tells_guests`, il doit
        savoir que ses invités recevront un mail.

        Args:
            before: Évènement tel qu'il a été montré, avec sa `key`.
            after: Ce qu'il devient, `None` pour le supprimer.

        Raises:
            ValueError: Iris ne peut pas changer cet évènement.
        """
        key = before.key
        if key is None:
            raise ValueError("évènement en lecture seule")
        link = self._links[key.account]
        turn = link.turn

        def _work() -> None:
            problem, kept = None, None
            try:
                if after is None:
                    link.online.delete(
                        key.calendar_id, key.event_id, tells_guests=before.tells_guests
                    )
                else:
                    event_id = link.online.change(key, before, after)
                    kept = replace(after, key=replace(key, event_id=event_id))
            except NotFoundError:
                problem = EventProblem.GONE
            except Exception as error:
                logger.warning("Évènement %s non changé : %s.", link.key, _name(error))
                problem = EventProblem.FAILED
            self._next.emit(partial(self._event_sent, link, turn, before, kept, problem))

        self._run(_work)

    def add_event(self, event: Event, on_saved: Callable[[Saved], None]) -> None:
        """Ajoute un évènement dans Iris, puis au premier compte connecté, qui le garde à sa place.

        À n'appeler que si l'utilisateur vient de le demander.

        Args:
            event: Évènement, sans invités.
            on_saved: Appelé une fois, sur le fil Qt, aussitôt ou plus tard.
        """
        event = replace(
            event,
            # Nettoyés comme à la lecture d'un compte : `keep_account` y cherche les mêmes.
            title=clean_line(event.title, MAX_TITLE_CHARS),
            place=clean_line(event.place, MAX_TITLE_CHARS),
            key=None,
            tells_guests=False,
        )
        # D'abord dans Iris : elle peut être fermée avant que le compte réponde.
        is_kept = self._add_here(event)
        link = next((link for link in self._links.values() if link.access.is_signed_in), None)
        if link is None:
            on_saved(Saved.EVERYWHERE if is_kept else Saved.NOWHERE)
            return
        turn, kept = link.turn, Saved.ONLY_HERE if is_kept else Saved.NOWHERE

        def _work() -> None:
            added = None
            try:
                with link.lock:
                    added = add_event(link.online, link.memory_of, event)
            except Exception as error:
                logger.warning("Évènement non ajouté à %s : %s.", link.key, _name(error))
            self._next.emit(partial(self._event_added, link, turn, added, kept, on_saved))

        self._run(_work)

    def _event_added(
        self,
        link: Link,
        turn: int,
        added: Event | None,
        kept: Saved,
        on_saved: Callable[[Saved], None],
    ) -> None:
        # L'accès est peut-être perdu, ou le compte a changé entre-temps.
        self._soon.start(_AFTER_TASK_MS)
        if added is None or link.turn != turn:
            on_saved(kept)
            return
        # Même refusé par le disque, il est dans le compte : la prochaine lecture le ramènera.
        self._add_here(added, link.key)
        on_saved(Saved.EVERYWHERE)

    def _add_here(self, event: Event, account: str = "") -> bool:
        """Range un évènement (voir `PlannerCalendar.add`). Rend faux si le disque refuse."""
        try:
            self._calendar.add(event, account)
        except sqlite3.Error as error:
            logger.warning("Évènement non enregistré : %s.", type(error).__name__)
            return False
        self.changed.emit()
        return True

    def _event_sent(
        self,
        link: Link,
        turn: int,
        before: Event,
        kept: Event | None,
        problem: EventProblem | None,
    ) -> None:
        if link.turn == turn and problem is not EventProblem.FAILED:
            try:
                self._calendar.replace_event(before, kept)
            except sqlite3.Error as error:
                logger.warning("Évènement changé non enregistré : %s.", type(error).__name__)
        self.event_changed.emit(problem)
        # Un autre compte montre peut-être le même agenda, et l'accès est peut-être perdu.
        self._soon.start(_AFTER_TASK_MS)

    def _begin(self, link: Link, status: AccountStatus) -> int:
        link.turn += 1
        link.status, link.synced_at = status, None
        link.account_id = link.owner = ""
        self.changed.emit()
        return link.turn

    def _signed_in(self, link: Link, turn: int, grant: Grant) -> None:
        if link.turn != turn:
            return
        link.access.accept(grant)
        link.status = AccountStatus.READY
        self.changed.emit()
        self._sync_all()

    def _not_signed_in(self, link: Link, turn: int, error: Exception) -> None:
        if link.turn != turn:
            return
        logger.info("Connexion à %s sans suite : %s.", link.key, type(error).__name__)
        link.status = AccountStatus.FAILED
        if isinstance(error, SignInRefusedError):
            link.status = AccountStatus.REFUSED
        elif isinstance(error, MissingAccessError):
            link.status = AccountStatus.INCOMPLETE
        self.changed.emit()

    def _sync_all(self) -> None:
        for link in self._links.values():
            self._sync(link)

    def _sync(self, link: Link) -> None:
        if not link.access.is_signed_in:
            return
        if link.is_running:
            link.is_asked_again = True
            return
        link.is_running, link.is_asked_again, turn = True, False, link.turn
        connected = [
            other
            for other in self._links.values()
            if other.provider is link.provider and other.access.is_signed_in
        ]
        # Un seul compte par service reçoit les tâches : un téléphone qui montre tous les comptes
        # de l'utilisateur afficherait sinon chaque devoir plusieurs fois.
        has_tasks = connected[:1] == [link]
        others = {other.account_id for other in connected if other is not link and other.account_id}

        def _work() -> None:
            outcome: SyncResult | AccountStatus = AccountStatus.LATE
            try:
                with link.lock:
                    tasks = self._tasks.all() if has_tasks else ()
                    outcome = sync(link.online, link.memory_of, tasks, date.today(), others)
            except SignedOutError:
                outcome = AccountStatus.EXPIRED
            except MissingAccessError:
                outcome = AccountStatus.INCOMPLETE
            except AlreadyConnectedError:
                outcome = AccountStatus.DUPLICATE
            except Exception as error:
                # Jamais la trace : elle peut citer un évènement.
                logger.warning("Agenda %s pas à jour : %s.", link.key, _name(error))
            self._next.emit(partial(self._synced, link, turn, outcome))

        self._run(_work)

    def _synced(self, link: Link, turn: int, outcome: SyncResult | AccountStatus) -> None:
        link.is_running = False
        if link.turn == turn:
            self._keep(link, outcome)
            self.changed.emit()
        if link.is_asked_again:
            self._sync(link)

    def _keep(self, link: Link, outcome: SyncResult | AccountStatus) -> None:
        if isinstance(outcome, AccountStatus):
            link.status = outcome
            if outcome is AccountStatus.DUPLICATE:
                # Pas rendu à Google : il retirerait aussi l'accès du compte déjà connecté.
                link.access.forget()
            # Sans réponse, les derniers évènements connus restent au calendrier.
            self._drop_events_without_access(link)
            return
        link.status = AccountStatus.LATE
        try:
            self._calendar.keep_account(link.key, outcome.agendas)
        except sqlite3.Error as error:
            logger.warning("Agenda en ligne non enregistré : %s.", type(error).__name__)
            return
        link.status = AccountStatus.READY
        link.account_id, link.owner = outcome.account_id, outcome.owner
        link.synced_at = datetime.now()

    def _drop_events_without_access(self, link: Link) -> None:
        """Accès perdu : ses évènements ne changeraient plus, sans bouton pour les ôter."""
        if link.access.is_signed_in:
            return
        try:
            self._calendar.keep_account(link.key, ())
        except sqlite3.Error as error:
            logger.warning("Agenda en ligne non retiré : %s.", type(error).__name__)


def create_agenda_sync(db: PlannerDb, calendar: PlannerCalendar, tasks: TaskList) -> AgendaSync:
    """Prépare les comptes des services où Iris est inscrite.

    Args:
        db: Fichier du module.
        calendar: Où ranger les évènements lus.
        tasks: Tâches à envoyer.
    """
    links = [
        _link(db, provider, identity, number)
        for provider, identity in _known_providers(read_identities())
        for number in range(1, _MAX_ACCOUNTS + 1)
    ]
    return AgendaSync(calendar, tasks, links)


def _link(db: PlannerDb, provider: Provider, identity: Identity, number: int) -> Link:
    # La première place garde le nom d'avant : le compte déjà connecté est retrouvé.
    key = provider.key if number == 1 else f"{provider.key}-{number}"
    access = AccountAccess(provider, identity, network, f"agenda_{key}")
    online: OnlineAgenda
    if provider is GOOGLE:
        online = GoogleAgenda(WebApi(GOOGLE_API_URL, network, access.token))
    else:
        zone = bytes(QTimeZone.systemTimeZoneId().data()).decode() or "UTC"
        online = OutlookAgenda(WebApi(OUTLOOK_API_URL, network, access.token), zone)

    def _memory_of(account_id: str) -> SyncMemory:
        return SyncMemory(db, f"{provider.key}:{account_id}")

    attempt = partial(sign_in, provider, identity, network, webbrowser.open)
    return Link(key, provider, access, online, _memory_of, attempt)


def _known_providers(identities: Mapping[str, Identity]) -> list[tuple[Provider, Identity]]:
    return [
        (provider, identities[provider.key])
        for provider in (GOOGLE, OUTLOOK)
        if provider.key in identities
    ]


def _name(error: Exception) -> str:
    """Nom de l'erreur, et ses mots seulement quand ils viennent d'Iris."""
    is_ours = isinstance(error, AccountError)
    return f"{type(error).__name__} ({error})" if is_ours else type(error).__name__


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la réponse.
    threading.Thread(target=work, name="iris-agendas", daemon=True).start()
