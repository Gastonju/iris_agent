"""Les contacts de la personne, lus dans son compte Google ou iCloud et rangés dans son carnet.

Lecture seule. Chaque PC parle directement à Google ou à Apple : aucun serveur d'Iris.
"""

from __future__ import annotations

import logging
import threading
import webbrowser
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from typing import Protocol

from PySide6.QtCore import QLocale, QObject, QTimer, Signal

from modules.autonomous_actions.adapters.google_contacts import GoogleContacts
from modules.autonomous_actions.adapters.icloud_contacts import (
    AppleLogin,
    ICloudContacts,
    app_password,
)
from shared.accounts.account_access import Grant
from shared.accounts.errors import (
    MissingAccessError,
    NotAllowedError,
    SignedOutError,
    SignInRefusedError,
)
from shared.accounts.provider import GOOGLE_KEY, read_identities
from shared.accounts.web_api import network
from shared.actions import MAX_SHORT_CHARS, Contact
from shared.app_settings import SettingsStore
from shared.clean_text import clean_line
from shared.contact_accounts import (
    ContactAccount,
    ContactAccountProblem,
    ContactAccountStatus,
    ContactSource,
)
from shared.email_address import is_email
from shared.phone_number import tidy_phone

logger = logging.getLogger(__name__)

# Combien de contacts et quand, par compte. Ni nom, ni adresse, ni accès.
_SETTING = "contact_accounts"
# Le démarrage d'Iris passe d'abord.
_FIRST_MS = 12_000
_BUSY = (ContactAccountStatus.SIGNING_IN, ContactAccountStatus.READING)
# La première qui convient.
_PROBLEMS: tuple[tuple[type[Exception], ContactAccountProblem], ...] = (
    (SignInRefusedError, ContactAccountProblem.REFUSED),
    (MissingAccessError, ContactAccountProblem.MISSING_ACCESS),
    (SignedOutError, ContactAccountProblem.SIGNED_OUT),
    (NotAllowedError, ContactAccountProblem.NOT_ALLOWED),
    (Exception, ContactAccountProblem.UNREACHABLE),
)

Run = Callable[[Callable[[], None]], None]
Read = Callable[[], tuple[Contact, ...]]


class ContactKeeper(Protocol):
    """Le carnet. Écrire rend faux si rien n'a pu être changé."""

    def keep_account_contacts(self, source: str, contacts: Sequence[Contact]) -> bool:
        """Remplace tous les contacts venus de ce compte."""
        ...

    def forget_account_contacts(self, source: str) -> bool:
        """Retire tous les contacts venus de ce compte."""
        ...


@dataclass
class _Link:
    """Un compte, tel qu'il est montré."""

    shown: ContactAccount
    # Change à chaque demande et à chaque arrêt : une réponse d'avant est jetée.
    turn: int = 0


class ContactAccounts(QObject):
    """Les comptes, pour la fenêtre d'Iris (`ContactAccountControls`). Tout sur le fil Qt."""

    changed = Signal()
    # Suite à exécuter sur le fil Qt, envoyée par un autre fil.
    _next = Signal(object)

    def __init__(
        self,
        keeper: ContactKeeper,
        google: GoogleContacts | None,
        icloud: ICloudContacts,
        settings: SettingsStore,
        *,
        is_agenda_on_google: Callable[[], bool] = lambda: False,
        now: Callable[[], datetime] = datetime.now,
        run: Run | None = None,
        parent: QObject | None = None,
    ) -> None:
        """Reprend les comptes déjà connectés, sans rien lire.

        Args:
            keeper: Où ranger les contacts lus.
            google: Le compte Google, `None` si Iris n'y est pas inscrite.
            icloud: Le compte Apple.
            settings: Où retenir quand chaque compte a été lu.
            is_agenda_on_google: L'agenda d'Iris est connecté à Google.
            now: Moment présent.
            run: Exécute un travail lent (un fil à part par défaut).
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._keeper, self._google, self._icloud = keeper, google, icloud
        self._settings, self._is_agenda_on_google = settings, is_agenda_on_google
        self._now, self._run = now, run or _in_thread
        self._links = {
            source: _Link(_kept_account(settings, source))
            for source in ContactSource
            if source is not ContactSource.GOOGLE or google is not None
        }
        for link in self._links.values():
            self._rest(link)
        self._next.connect(self._do_next)
        self._first = QTimer(self)
        self._first.setSingleShot(True)
        self._first.timeout.connect(self._refresh_old)

    def start(self) -> None:
        """Relit un peu plus tard les comptes qui ne l'ont pas été aujourd'hui."""
        self._first.start(_FIRST_MS)

    def stop(self) -> None:
        """N'attend plus rien. Les comptes restent connectés."""
        self._first.stop()
        for link in self._links.values():
            link.turn += 1

    def accounts(self) -> tuple[ContactAccount, ...]:
        """Les comptes possibles, connectés ou non."""
        return tuple(link.shown for link in self._links.values())

    # ─── Demandes de la personne ──────────────────────────────────────────────

    def connect_google(self) -> None:
        """Ouvre la page de connexion dans le navigateur, puis lit les contacts."""
        google, link = self._google, self._links.get(ContactSource.GOOGLE)
        if google is None or link is None:
            return
        turn = self._begin(link, ContactAccountStatus.SIGNING_IN)

        def _work() -> None:
            try:
                grant = google.sign_in(lambda: link.turn != turn)
            except Exception as error:
                self._next.emit(partial(self._fail, link, turn, error))
            else:
                self._next.emit(partial(self._signed_in, link, turn, google, grant))

        self._run(_work)

    def connect_icloud(self, address: str, password: str) -> None:
        """Essaie cet accès, et ne le garde que s'il marche.

        Args:
            address: Adresse du compte Apple.
            password: Mot de passe pour application. Un autre n'est ni envoyé ni gardé.
        """
        link = self._links[ContactSource.ICLOUD]
        address, password = clean_line(address, MAX_SHORT_CHARS + 1), app_password(password)
        problem = None
        if not is_email(address):
            problem = ContactAccountProblem.WRONG_ADDRESS
        elif not password:
            problem = ContactAccountProblem.WRONG_FORM
        if problem is not None:
            self._show(link, problem=problem)
            return
        login = AppleLogin(address, password)
        self._read_icloud(link, login, lambda: self._icloud.accept(login))

    def cancel(self, source: ContactSource) -> None:
        """N'attend plus la réponse en cours."""
        link = self._links[source]
        link.turn += 1
        self._rest(link)

    def refresh(self, source: ContactSource) -> None:
        """Relit les contacts, sans attendre. Ne fait rien sans accès, ou si c'est en cours."""
        link = self._links[source]
        if link.shown.status in _BUSY or not self._has_access(source):
            return
        if source is ContactSource.GOOGLE and self._google is not None:
            self._read(link, self._google.read)
        elif (login := self._icloud.login) is not None:
            self._read_icloud(link, login)

    def disconnect_from(self, source: ContactSource) -> None:
        """Oublie l'accès et retire les contacts du compte. À n'appeler qu'après confirmation."""
        link = self._links[source]
        link.turn += 1
        if source is ContactSource.ICLOUD:
            self._icloud.forget()
        elif self._google is not None:
            self._forget_google(self._google)
        if self._keeper.forget_account_contacts(source):
            link.shown = ContactAccount(source)
            self._remember(link, is_known=False)
            self._rest(link)
        else:
            # Encore montré : la personne peut recommencer.
            self._rest(link, ContactAccountProblem.NOT_REMOVED)

    def _forget_google(self, google: GoogleContacts) -> None:
        token = google.forget()
        # Google retire d'un coup tout ce que la personne a donné à Iris : rendre cet accès
        # déconnecterait aussi son agenda.
        if token is not None and not self._is_agenda_on_google():
            self._run(partial(google.give_back, token))

    # ─── Lecture ──────────────────────────────────────────────────────────────

    def _refresh_old(self) -> None:
        for source, link in self._links.items():
            read_at = link.shown.read_at
            # Sans trace dans les réglages, la personne s'est déconnectée mais le trousseau a
            # refusé d'effacer l'accès : rien n'est relu sans elle.
            is_today = read_at is not None and read_at.date() == self._now().date()
            if self._is_known(source) and not is_today:
                self.refresh(source)

    def _signed_in(self, link: _Link, turn: int, google: GoogleContacts, grant: Grant) -> None:
        if link.turn != turn:
            return
        google.accept(grant)
        self._remember(link)
        self._read(link, google.read)

    def _read_icloud(
        self, link: _Link, login: AppleLogin, on_read: Callable[[], None] | None = None
    ) -> None:
        # Le prochain tour : une réponse d'un autre est annulée.
        turn = link.turn + 1
        self._read(link, lambda: self._icloud.read(login, lambda: link.turn != turn), on_read)

    def _read(self, link: _Link, read: Read, on_read: Callable[[], None] | None = None) -> None:
        turn = self._begin(link, ContactAccountStatus.READING)

        def _work() -> None:
            try:
                contacts = read()
            except Exception as error:
                self._next.emit(partial(self._fail, link, turn, error))
            else:
                self._next.emit(partial(self._keep, link, turn, contacts, on_read))

        self._run(_work)

    def _keep(
        self,
        link: _Link,
        turn: int,
        contacts: tuple[Contact, ...],
        on_read: Callable[[], None] | None,
    ) -> None:
        if link.turn != turn:
            return
        if on_read is not None:
            on_read()
        useful = _useful(contacts)
        problem = None
        if self._keeper.keep_account_contacts(link.shown.source, useful):
            link.shown = replace(link.shown, count=len(useful), read_at=self._now())
        else:
            problem = ContactAccountProblem.NOT_KEPT
        self._remember(link)
        self._rest(link, problem)

    def _fail(self, link: _Link, turn: int, error: Exception) -> None:
        if link.turn != turn:
            return
        # Le nom seul : le reste pourrait citer le compte.
        logger.info("Contacts %s pas lus : %s.", link.shown.source, type(error).__name__)
        self._rest(link, next(problem for kind, problem in _PROBLEMS if isinstance(error, kind)))

    # ─── État ─────────────────────────────────────────────────────────────────

    def _do_next(self, step: Callable[[], None]) -> None:
        step()

    def _begin(self, link: _Link, status: ContactAccountStatus) -> int:
        link.turn += 1
        self._show(link, status=status, problem=None)
        return link.turn

    def _rest(self, link: _Link, problem: ContactAccountProblem | None = None) -> None:
        """Montre où en est le compte quand plus rien n'est en cours."""
        source = link.shown.source
        if self._has_access(source):
            status = ContactAccountStatus.CONNECTED
        elif self._is_known(source):
            status = ContactAccountStatus.EXPIRED
            problem = problem or ContactAccountProblem.SIGNED_OUT
        else:
            status = ContactAccountStatus.ABSENT
        self._show(link, status=status, problem=problem)

    def _show(
        self,
        link: _Link,
        *,
        problem: ContactAccountProblem | None,
        status: ContactAccountStatus | None = None,
    ) -> None:
        link.shown = replace(link.shown, status=status or link.shown.status, problem=problem)
        self.changed.emit()

    def _has_access(self, source: ContactSource) -> bool:
        if source is ContactSource.ICLOUD:
            return self._icloud.login is not None
        return self._google is not None and self._google.is_signed_in

    def _is_known(self, source: ContactSource) -> bool:
        return source in _saved(self._settings)

    def _remember(self, link: _Link, *, is_known: bool = True) -> None:
        saved = dict(_saved(self._settings))
        saved.pop(link.shown.source, None)
        if is_known:
            read_at = link.shown.read_at
            saved[link.shown.source.value] = {
                "count": link.shown.count,
                "read_at": read_at.isoformat() if read_at is not None else None,
            }
        self._settings.set(_SETTING, saved)


def create_contact_accounts(
    keeper: ContactKeeper,
    read_vcards: Callable[[str], tuple[Contact, ...]],
    settings: SettingsStore,
    is_agenda_on_google: Callable[[], bool],
) -> ContactAccounts:
    """Prépare les comptes des services où Iris peut lire des contacts.

    Args:
        keeper: Où ranger les contacts lus.
        read_vcards: Lit une fiche de contact.
        settings: Où retenir quand chaque compte a été lu.
        is_agenda_on_google: L'agenda d'Iris est connecté à Google.
    """
    identity = read_identities().get(GOOGLE_KEY)
    google = None if identity is None else GoogleContacts(identity, network, webbrowser.open)
    return ContactAccounts(
        keeper,
        google,
        ICloudContacts(network, read_vcards),
        settings,
        is_agenda_on_google=is_agenda_on_google,
    )


def _useful(contacts: Sequence[Contact]) -> tuple[Contact, ...]:
    """Les contacts qu'on peut joindre, leur numéro écrit comme l'attend un lien."""
    country = QLocale.territoryToCode(QLocale.system().territory())
    return tuple(
        # Un numéro illisible reste tel quel : la personne le corrigera.
        replace(one, phone=tidy_phone(one.phone, country) or one.phone)
        for one in contacts
        if one.name and (one.phone or one.email)
    )


def _saved(settings: SettingsStore) -> Mapping[str, object]:
    saved = settings.get(_SETTING)
    return saved if isinstance(saved, dict) else {}


def _kept_account(settings: SettingsStore, source: ContactSource) -> ContactAccount:
    row = _saved(settings).get(source)
    if not isinstance(row, dict):
        return ContactAccount(source)
    count, read_at = row.get("count"), row.get("read_at")
    try:
        moment = datetime.fromisoformat(read_at) if isinstance(read_at, str) else None
    except ValueError:
        moment = None
    return ContactAccount(
        source,
        count=count if type(count) is int and count >= 0 else 0,
        read_at=moment.replace(tzinfo=None) if moment is not None else None,
    )


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la réponse.
    threading.Thread(target=work, name="iris-contacts", daemon=True).start()
