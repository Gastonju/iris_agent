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
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import partial

from PySide6.QtCore import QObject, QTimer, QTimeZone, Signal

from modules.planner.adapters.account_access import AccountAccess, Grant
from modules.planner.adapters.google_agenda import GOOGLE_API_URL, GoogleAgenda
from modules.planner.adapters.outlook_agenda import OUTLOOK_API_URL, OutlookAgenda
from modules.planner.adapters.provider import GOOGLE, OUTLOOK, Identity, Provider, read_identities
from modules.planner.adapters.sign_in import MissingAccessError, SignInRefusedError, sign_in
from modules.planner.adapters.web_api import WebApi, network
from modules.planner.planner_calendar import PlannerCalendar
from modules.planner.planner_db import PlannerDb
from modules.planner.sync_memory import SyncMemory
from modules.planner.task_list import TaskList
from modules.planner.use_cases.sync_agenda import OnlineAgenda, SignedOutError, SyncResult, sync
from shared.agenda import Account, AccountStatus

logger = logging.getLogger(__name__)

_EVERY_MS = 30 * 60 * 1000
# Le démarrage d'Iris passe d'abord.
_FIRST_MS = 8_000
# Plusieurs devoirs notés d'affilée partent ensemble.
_AFTER_TASK_MS = 4_000
_FRESH = timedelta(minutes=2)

Run = Callable[[Callable[[], None]], None]
SignIn = Callable[[Callable[[], bool]], Grant]


@dataclass
class Link:
    """Un compte possible, et où il en est."""

    provider: Provider
    access: AccountAccess
    online: OnlineAgenda
    memory: SyncMemory
    sign_in: SignIn
    status: AccountStatus = AccountStatus.SIGNED_OUT
    owner: str = ""
    synced_at: datetime | None = None
    # Change à chaque connexion ou déconnexion : une réponse d'avant est jetée.
    turn: int = 0
    is_running: bool = False
    is_asked_again: bool = False


class AgendaSync(QObject):
    """Les comptes en ligne, pour la fenêtre d'Iris. Tout s'appelle depuis le fil Qt."""

    changed = Signal()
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
            links: Comptes possibles.
            run: Exécute un travail lent (un fil à part par défaut).
        """
        super().__init__()
        self._calendar, self._tasks = calendar, tasks
        self._links = {link.provider.key: link for link in links}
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
        """Les comptes possibles, connectés ou non."""
        return tuple(
            Account(key, link.provider.name, link.status, link.owner, link.synced_at)
            for key, link in self._links.items()
        )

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

    def _begin(self, link: Link, status: AccountStatus) -> int:
        link.turn += 1
        link.status, link.owner, link.synced_at = status, "", None
        self.changed.emit()
        return link.turn

    def _signed_in(self, link: Link, turn: int, grant: Grant) -> None:
        if link.turn != turn:
            return
        link.access.accept(grant)
        link.status = AccountStatus.READY
        self.changed.emit()
        self._sync(link)

    def _not_signed_in(self, link: Link, turn: int, error: Exception) -> None:
        if link.turn != turn:
            return
        logger.info("Connexion à %s sans suite : %s.", link.provider.key, type(error).__name__)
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

        def _work() -> None:
            result: SyncResult | None = None
            is_signed_out = False
            try:
                result = sync(link.online, link.memory, self._tasks.all(), date.today())
            except SignedOutError:
                is_signed_out = True
            except Exception as error:
                # Jamais la trace : elle peut citer un évènement.
                logger.warning("Agenda %s pas à jour : %s.", link.provider.key, _name(error))
            self._next.emit(partial(self._synced, link, turn, result, is_signed_out))

        self._run(_work)

    def _synced(
        self, link: Link, turn: int, result: SyncResult | None, is_signed_out: bool
    ) -> None:
        link.is_running = False
        if link.turn == turn:
            self._keep(link, result, is_signed_out)
            self.changed.emit()
        if link.is_asked_again:
            self._sync(link)

    def _keep(self, link: Link, result: SyncResult | None, is_signed_out: bool) -> None:
        if is_signed_out:
            link.status = AccountStatus.EXPIRED
            self._drop_events_without_access(link)
            return
        # Sans réponse, les derniers évènements connus restent au calendrier.
        link.status = AccountStatus.LATE
        if result is None:
            return
        try:
            self._calendar.keep_account(link.provider.key, result.agendas)
        except sqlite3.Error as error:
            logger.warning("Agenda en ligne non enregistré : %s.", type(error).__name__)
            return
        link.status = AccountStatus.READY
        link.owner, link.synced_at = result.owner, datetime.now()

    def _drop_events_without_access(self, link: Link) -> None:
        """Accès perdu : ses évènements ne changeraient plus, sans bouton pour les ôter."""
        if link.access.is_signed_in:
            return
        try:
            self._calendar.keep_account(link.provider.key, ())
        except sqlite3.Error as error:
            logger.warning("Agenda en ligne non retiré : %s.", type(error).__name__)


def create_agenda_sync(db: PlannerDb, calendar: PlannerCalendar, tasks: TaskList) -> AgendaSync:
    """Prépare les comptes des services où Iris est inscrite.

    Args:
        db: Fichier du module.
        calendar: Où ranger les évènements lus.
        tasks: Tâches à envoyer.
    """
    links = []
    for provider, identity in _known_providers(read_identities()):
        access = AccountAccess(provider, identity, network)
        online: OnlineAgenda
        if provider is GOOGLE:
            online = GoogleAgenda(WebApi(GOOGLE_API_URL, network, access.token))
        else:
            zone = bytes(QTimeZone.systemTimeZoneId().data()).decode() or "UTC"
            online = OutlookAgenda(WebApi(OUTLOOK_API_URL, network, access.token), zone)
        attempt = partial(sign_in, provider, identity, network, webbrowser.open)
        links.append(Link(provider, access, online, SyncMemory(db, provider.key), attempt))
    return AgendaSync(calendar, tasks, links)


def _known_providers(identities: Mapping[str, Identity]) -> list[tuple[Provider, Identity]]:
    return [
        (provider, identities[provider.key])
        for provider in (GOOGLE, OUTLOOK)
        if provider.key in identities
    ]


def _name(error: Exception) -> str:
    """Nom de l'erreur, et ses mots seulement quand ils viennent d'Iris."""
    is_ours = type(error).__module__.startswith("modules.planner")
    return f"{type(error).__name__} ({error})" if is_ours else type(error).__name__


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la réponse.
    threading.Thread(target=work, name="iris-agendas", daemon=True).start()
