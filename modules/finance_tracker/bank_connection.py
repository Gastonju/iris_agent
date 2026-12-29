"""La connexion directe à une banque, pour qui a sa propre clé (voir `adapters/bank_key.py`).

Un seul échange à la fois, hors du fil Qt. Rien n'est demandé sans l'accord de la personne, ni quand
le module est éteint. Iris ne voit jamais le mot de passe : il se donne sur la page de la banque.
"""

from __future__ import annotations

import logging
import secrets
import time
import webbrowser
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from enum import StrEnum
from functools import partial
from typing import Any, Protocol

import httpx
from PySide6.QtCore import QObject, QTimer, Signal

from modules.finance_tracker.adapters.bank_key import BankKey, load_key
from modules.finance_tracker.adapters.enable_banking import (
    Bank,
    BankAccount,
    BankSession,
    EnableBanking,
    network,
    read_return,
)
from modules.finance_tracker.entities.bank_link import (
    NEVER_LEFT,
    BankError,
    BankLink,
    BankProblem,
)
from modules.finance_tracker.entities.bank_statement import BankStatement, StatementPart
from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.entities.operation import Account
from modules.finance_tracker.use_cases import follow_bank
from modules.finance_tracker.use_cases.follow_bank import Reading
from shared.bookkeeping import ConnectedBank
from shared.i18n import translator
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager

logger = logging.getLogger(__name__)

# Le réseau n'est pas toujours là au démarrage du PC.
_FIRST_LOOK_MS = 60_000
_LOOK_MS = 30 * 60_000
# Une page de banque fermée sans « Annuler » : personne n'en reviendra.
_PAGE_LASTS_S = 30 * 60
# Ces raisons ne concernent peut-être qu'un compte : les autres peuvent encore répondre.
_OF_ONE_ACCOUNT = (
    BankProblem.BANK_DOWN,
    BankProblem.SERVICE_DOWN,
    BankProblem.PERIOD,
    BankProblem.UNREADABLE,
)

Run = Callable[[Callable[[], None]], None]
Edit = Callable[[Ledger], Ledger]


class BankStep(StrEnum):
    """Où en est la connexion."""

    IDLE = "idle"
    # Iris attend le service : la liste des banques, ou l'adresse de la page à ouvrir.
    ASKING = "asking"
    # La personne donne son accord chez sa banque, puis colle l'adresse de retour.
    WAITING = "waiting"
    READING = "reading"


class LedgerDesk(Protocol):
    """Ce que la connexion demande au module."""

    @property
    def ledger(self) -> Ledger:
        """Le livre d'aujourd'hui."""
        ...

    @property
    def is_reviewing(self) -> bool:
        """Vrai si la personne vérifie déjà un relevé."""
        ...

    def change_ledger(self, edit: Edit) -> bool:
        """Change le livre et l'enregistre. Faux si le PC a refusé, et rien n'a changé."""
        ...

    def review(self, statement: BankStatement) -> None:
        """Montre des opérations à vérifier, comme celles d'un relevé."""
        ...


@dataclass(frozen=True)
class BankAccess:
    """Ce dont la connexion a besoin autour d'elle. Les tests le remplacent."""

    load_key: Callable[[], BankKey | None] = load_key
    consents: ConsentManager | None = None
    client: Callable[[], httpx.Client] = network
    open_page: Callable[[str], object] = webbrowser.open
    now: Callable[[], float] = time.time


class BankConnection(QObject):
    """Les banques connectées, telles que l'écran les montre. Sur le fil Qt seulement."""

    changed = Signal()
    # Émis par un autre fil : la réponse et ce qu'il faut en faire, puis une fermeture manquée.
    _answered = Signal(object, object)
    _stayed_open = Signal()

    def __init__(self, key: BankKey, access: BankAccess, desk: LedgerDesk, run: Run) -> None:
        """Prépare la connexion, sans rien demander (voir `start`).

        Args:
            key: La clé de la personne.
            access: Le réseau, l'horloge, les accords.
            desk: Le module.
            run: Exécute un travail lent.
        """
        super().__init__()
        self._key, self._access, self._desk, self._run = key, access, desk, run
        self._consents = access.consents or ConsentManager(SqliteConsentRepository())
        self.step = BankStep.IDLE
        # Ce qui a empêché de se connecter ou de se déconnecter.
        self.problem: BankProblem | None = None
        self.country = ""
        self._banks: tuple[Bank, ...] = ()
        # La banque ouverte dans le navigateur, le texte qu'elle doit rendre, et depuis quand.
        self._asked: tuple[Bank, str] | None = None
        self._opened_at = 0
        # Par connexion : ce qui attend la personne, et pourquoi la dernière lecture a échoué.
        self._waiting: dict[str, BankStatement] = {}
        self._problems: dict[str, BankProblem] = {}
        # Celles déjà lues depuis le démarrage, même sans réponse.
        self._tried: set[str] = set()
        self._queue: list[str] = []
        # L'échange en cours : une réponse arrivée après « Annuler » est jetée.
        self._current: _Request | None = None
        # Les lectures que le PC n'a pas encore pu noter dans le livre.
        self._late: list[Edit] = []
        self._answered.connect(self._on_answer)
        self._stayed_open.connect(self._on_stayed_open)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_due)

    def start(self) -> None:
        """Relit les banques connectées de temps en temps, tant que le module est allumé."""
        self._timer.start(_LOOK_MS)
        QTimer.singleShot(_FIRST_LOOK_MS, self, self.refresh_due)

    def stop(self) -> None:
        """Ne demande plus rien, et oublie ce qui a été lu."""
        self._timer.stop()
        self._leave()
        self._save_late()
        self._banks, self.problem = (), None
        self._waiting.clear()
        self._problems.clear()
        self._tried.clear()

    # ─── L'accord de la personne ──────────────────────────────────────────────

    @property
    def is_allowed(self) -> bool:
        """Vrai si la personne accepte qu'Iris passe par ce service. Refusé par défaut."""
        return self._consents.is_granted(ConsentFeature.BANK_CONNECTION)

    def set_allowed(self, allowed: bool) -> None:
        """Donne ou retire l'accord. Le retirer déconnecte toutes les banques."""
        self._consents.set_consent(ConsentFeature.BANK_CONNECTION, granted=allowed)
        if not allowed:
            self._leave()
            self._banks, self.problem = (), None
            self._disconnect([link.session for link in self._ledger.links])
        self.changed.emit()

    # ─── Se connecter ─────────────────────────────────────────────────────────

    @property
    def banks(self) -> tuple[str, ...]:
        """Banques du pays choisi, par ordre alphabétique."""
        return tuple(bank.name for bank in self._banks)

    def look_up(self, country: str) -> None:
        """Demande les banques d'un pays (voir `banks`).

        Args:
            country: Ses deux lettres.
        """
        if self.step is BankStep.IDLE:
            self.country, self._banks = country, ()
            self._ask(BankStep.ASKING, lambda service: service.banks(country), self._on_banks)

    def connect_to(self, name: str) -> None:
        """Ouvre la page d'une banque dans le navigateur, pour que la personne donne son accord.

        Args:
            name: Son nom, parmi `banks`.
        """
        bank = next((bank for bank in self._banks if bank.name == name), None)
        if bank is None or self.step is not BankStep.IDLE:
            return
        state, language = secrets.token_urlsafe(32), translator.language

        def ask(service: EnableBanking) -> str:
            return service.authorize(bank, service.return_address(), state, language)

        self._ask(BankStep.ASKING, ask, partial(self._on_page, bank, state))

    def renew(self, key: str) -> None:
        """Redemande l'accord d'une banque connectée. Ses comptes reprennent où ils en étaient.

        La liste des banques est relue d'abord. Si celle-ci n'y a plus le même nom, la personne la
        choisit.

        Args:
            key: Numéro de la connexion.
        """
        link = self._link(key)
        if link is None or self.step is not BankStep.IDLE:
            return
        self.country, self._banks = link.country, ()

        def go_on(banks: tuple[Bank, ...]) -> None:
            self._on_banks(banks)
            self.connect_to(link.bank)

        self._ask(BankStep.ASKING, lambda service: service.banks(link.country), go_on)

    def finish(self, address: str) -> None:
        """Ouvre la connexion que la personne vient d'accepter, puis lit ses comptes.

        Args:
            address: Celle de la page où sa banque l'a renvoyée.
        """
        if self._asked is None:
            return
        bank, state = self._asked
        try:
            code = read_return(address, state)
        except BankError as error:
            if error.problem is BankProblem.DECLINED:
                self._leave()
            self.problem = error.problem
            self.changed.emit()
            return
        self._asked = None
        self._ask(
            BankStep.READING,
            lambda service: service.open_session(code),
            partial(self._on_session, bank),
            # Personne ne saurait plus la fermer.
            lost=lambda session: self._close([session.key]),
        )

    def cancel(self) -> None:
        """Abandonne la connexion en cours."""
        self._leave()
        self.problem = None
        self.changed.emit()

    def _on_banks(self, banks: tuple[Bank, ...]) -> None:
        self._banks = banks

    def _on_page(self, bank: Bank, state: str, url: str) -> None:
        logger.info("Page de la banque ouverte dans le navigateur")
        self._access.open_page(url)
        self._asked, self.step = (bank, state), BankStep.WAITING
        self._opened_at = self._now()

    def _on_session(self, bank: Bank, session: BankSession) -> None:
        link = BankLink(session.key, bank.name, bank.country, session.until)
        old = follow_bank.same_bank(self._ledger, bank.name, bank.country)
        if not session.accounts:
            self.problem = BankProblem.NOT_ACTIVE
        elif not self._save(lambda ledger: follow_bank.add_link(ledger, link)):
            self.problem = BankProblem.NOT_SAVED
        else:
            self._banks = ()
            if old is not None:
                if waiting := self._waiting.get(old.session):
                    self._waiting[session.key] = replace(waiting, session=session.key)
                self._forget([old.session])
                self._close([old.session])
            self._read(session.key, session.accounts, is_shown=True)
            return
        self._close([session.key])

    # ─── Relire ───────────────────────────────────────────────────────────────

    @property
    def links(self) -> tuple[ConnectedBank, ...]:
        """Les banques connectées."""
        ledger, now, found = self._ledger, self._now(), []
        for link in ledger.links:
            waiting = self._waiting.get(link.session)
            accounts, lines = follow_bank.count_waiting(ledger, waiting) if waiting else (0, 0)
            found.append(
                ConnectedBank(
                    key=link.session,
                    name=link.bank,
                    country=link.country,
                    until=link.until,
                    read_at=_moment(link.read_at),
                    next_read=_moment(follow_bank.next_read(link, now)),
                    new_accounts=accounts,
                    to_check=lines,
                    problem=self._problems.get(link.session, ""),
                )
            )
        return tuple(found)

    def refresh(self, key: str) -> None:
        """Relit une banque, si elle l'accepte déjà.

        Args:
            key: Numéro de la connexion.
        """
        if self.step is BankStep.IDLE:
            self._read(key, None, is_shown=False)

    def refresh_due(self) -> None:
        """Relit l'une après l'autre les banques qui en ont besoin, si rien d'autre n'est ouvert."""
        now = self._now()
        if self.step is BankStep.WAITING and now - self._opened_at >= _PAGE_LASTS_S:
            self._leave()
            self.problem = BankProblem.NOT_CONFIRMED
            self.changed.emit()
        self._save_late()
        if self.step is not BankStep.IDLE or self._desk.is_reviewing or not self.is_allowed:
            return
        self._queue = [
            link.session
            for link in self._ledger.links
            if follow_bank.is_due(link, now, has_forgotten=link.session not in self._tried)
        ]
        self._read_next()

    def check(self, key: str) -> None:
        """Montre à la personne ce qu'une banque a donné et qu'Iris n'a pas rangé seul.

        Args:
            key: Numéro de la connexion.
        """
        if key in self._waiting:
            shown = follow_bank.left_to_check(self._desk.ledger, self._waiting[key])
            self._desk.review(shown)

    def forget_waiting(self, key: str) -> None:
        """La personne a répondu : ne reste que ce qu'une lecture a donné entre-temps."""
        waiting = self._waiting.get(key)
        if waiting and not any(follow_bank.count_waiting(self._desk.ledger, waiting)):
            del self._waiting[key]

    def _read_next(self) -> None:
        while self._queue and self.step is BankStep.IDLE:
            self.refresh(self._queue.pop(0))

    def _read(self, key: str, accounts: tuple[BankAccount, ...] | None, *, is_shown: bool) -> None:
        """Lit une banque, sauf si elle demande d'attendre : un nouvel accord n'y change rien.

        Args:
            key: Numéro de la connexion.
            accounts: Ses comptes, `None` s'il faut les demander.
            is_shown: Vrai pour montrer aussitôt ce qui est à vérifier.
        """
        link, ledger, now = self._link(key), self._ledger, self._now()
        if link is None or follow_bank.next_read(link, now):
            return
        today = datetime.fromtimestamp(now, UTC).date()

        def read(service: EnableBanking) -> Reading:
            given = accounts or service.session(key).accounts
            return _read_accounts(service, given, link, ledger, today)

        self._ask(BankStep.READING, read, partial(self._on_reading, key, is_shown), key)

    def _on_reading(self, key: str, is_shown: bool, reading: Reading) -> None:
        left: list[BankStatement] = []

        def add(ledger: Ledger) -> Ledger:
            ledger, waiting = follow_bank.add_reading(
                ledger, key, reading, self._now(), self._waiting.get(key)
            )
            left.append(waiting)
            return ledger

        if not self._save(add):
            self._problems[key] = BankProblem.NOT_SAVED
            self._count(key)
            return
        self._tried.add(key)
        self._waiting.pop(key, None)
        if reading.problem is not None:
            self._problems[key] = reading.problem
        if left[0].parts:
            self._waiting[key] = left[0]
            if is_shown and not self._desk.is_reviewing:
                self.check(key)

    # ─── Se déconnecter ───────────────────────────────────────────────────────

    def disconnect_from(self, key: str) -> None:
        """Ferme une connexion. Les comptes et leurs opérations restent dans Iris.

        Args:
            key: Son numéro.
        """
        # La lecture d'une autre banque continue.
        if self._current is None or self._current.key in ("", key):
            self._leave()
        self.problem = None
        self._disconnect([key])
        self.changed.emit()

    def close_all(self, links: Iterable[BankLink]) -> None:
        """Ferme des connexions que le livre ne connaît déjà plus : tout vient d'être effacé."""
        sessions = [link.session for link in links]
        # Plus aucune lecture à noter : cela réécrirait le fichier qui vient d'être effacé.
        self._current, self._late = None, []
        self._leave()
        self._forget(sessions)
        self._close(sessions)

    def _disconnect(self, sessions: list[str]) -> None:
        if not sessions:
            return
        if self._save(lambda ledger: follow_bank.remove_links(ledger, sessions)):
            self._forget(sessions)
            self._close(sessions)
        else:
            self.problem = BankProblem.NOT_SAVED

    def _forget(self, sessions: Iterable[str]) -> None:
        for session in sessions:
            self._waiting.pop(session, None)
            self._problems.pop(session, None)

    def _close(self, sessions: list[str]) -> None:
        if sessions:
            self._run(lambda: self._close_apart(sessions))

    def _close_apart(self, sessions: list[str]) -> None:
        service = self._make_service(lambda: True)
        for session in sessions:
            try:
                service.close_session(session)
            except BankError as error:
                # Déjà finie, ou retirée chez la banque : c'est ce que la personne voulait.
                if error.problem is not BankProblem.EXPIRED:
                    self._stayed_open.emit()

    def _on_stayed_open(self) -> None:
        self.problem = BankProblem.NOT_CLOSED
        self.changed.emit()

    # ─── Coulisses ────────────────────────────────────────────────────────────

    def _now(self) -> int:
        return int(self._access.now())

    @property
    def _ledger(self) -> Ledger:
        """Le livre, avec les lectures que le PC n'a pas encore pu y noter."""
        return _noted(self._desk.ledger, self._late)

    def _link(self, key: str) -> BankLink | None:
        return next((link for link in self._ledger.links if link.session == key), None)

    def _save(self, edit: Edit) -> bool:
        """Change le livre, et y note aussi les lectures en retard. Faux si le PC a refusé."""
        late, self._late = self._late, []
        if self._desk.change_ledger(lambda ledger: edit(_noted(ledger, late))):
            return True
        self._late = late
        return False

    def _save_late(self) -> None:
        if self._late:
            self._save(lambda ledger: ledger)

    def _count(self, key: str, problem: BankProblem | None = None) -> None:
        """Note une lecture qui n'a rien donné : la banque, elle, l'a comptée."""
        self._tried.add(key)
        note = partial(follow_bank.note_problem, session=key, problem=problem, now=self._now())
        if not self._save(note):
            self._late.append(note)

    def _leave(self) -> None:
        """Abandonne l'échange en cours : plus rien n'est demandé, et sa réponse sera jetée."""
        left, self._current = self._current, None
        self.step, self._asked, self._queue = BankStep.IDLE, None, []
        if left is not None and left.key and left.service.has_asked:
            self._count(left.key)

    def _make_service(self, is_allowed: Callable[[], bool]) -> EnableBanking:
        return EnableBanking(self._key, is_allowed, self._access.client, self._access.now)

    def _ask(
        self,
        step: BankStep,
        ask: Callable[[EnableBanking], Any],
        then: Callable[[Any], None],
        key: str = "",
        lost: Callable[[Any], None] = lambda _answer: None,
    ) -> None:
        """Demande quelque chose au service, hors du fil Qt.

        Args:
            step: Ce que l'écran montre pendant ce temps.
            ask: La demande.
            then: Reçoit la réponse, sur le fil Qt.
            key: Connexion concernée, vide pour une nouvelle.
            lost: La reçoit à sa place si la personne a abandonné entre-temps.
        """

        def is_wanted() -> bool:
            return self._current is request and self.is_allowed

        request = _Request(self._make_service(is_wanted), then, key, lost)
        self._current, self.step = request, step
        if key:
            self._problems.pop(key, None)
        else:
            self.problem = None
        self._run(lambda: self._ask_apart(ask, request))
        self.changed.emit()

    def _ask_apart(self, ask: Callable[[EnableBanking], Any], request: _Request) -> None:
        answer: Any = BankProblem.UNREADABLE
        try:
            answer = ask(request.service)
        except BankError as error:
            answer = error.problem
        except Exception as error:
            # Le nom de l'erreur seulement : son texte recopie parfois la réponse de la banque.
            logger.warning("Échange avec la banque impossible : %s", type(error).__name__)
        finally:
            self._answered.emit(request, answer)

    def _on_answer(self, request: _Request, answer: Any) -> None:
        is_problem = isinstance(answer, BankProblem)
        if request is not self._current:
            if not is_problem:
                request.lost(answer)
            return
        self._current, self.step = None, BankStep.IDLE
        if not is_problem:
            request.then(answer)
        elif request.key:
            self._problems[request.key] = answer
            if request.service.has_asked or answer not in NEVER_LEFT:
                self._count(request.key, answer)
        else:
            self.problem = answer
        self._read_next()
        self.changed.emit()


@dataclass(frozen=True)
class _Request:
    """Un échange en cours, et ce qu'il faut faire de sa réponse."""

    service: EnableBanking
    then: Callable[[Any], None]
    key: str
    lost: Callable[[Any], None]


def _noted(ledger: Ledger, late: Iterable[Edit]) -> Ledger:
    for note in late:
        ledger = note(ledger)
    return ledger


def _moment(seconds: int) -> datetime | None:
    """Une heure à montrer, dans le fuseau du PC."""
    return datetime.fromtimestamp(seconds) if seconds else None


def _read_accounts(
    service: EnableBanking,
    accounts: Sequence[BankAccount],
    link: BankLink,
    ledger: Ledger,
    today: date,
) -> Reading:
    """Lit chaque compte. Un compte qui manque ou ne répond pas n'empêche pas les autres.

    Args:
        service: Le service.
        accounts: Les comptes que cette connexion donne.
        link: Ce qu'Iris sait d'elle.
        ledger: Le livre.
        today: Date du jour.

    Raises:
        BankError: Aucun compte n'a pu être lu.
    """
    given = {mark for account in accounts for mark in account.ids}
    followed = [known for known in ledger.accounts if known.key in link.accounts]
    is_missing = not accounts or any(known.bank_id not in given for known in followed)
    parts: list[StatementPart] = []
    problem: BankProblem | None = None
    silent: BankProblem | None = None
    has_read = False
    for account in accounts:
        mine = [known for known in ledger.accounts if known.bank_id in account.ids]
        if not mine and any(mark in account.ids for mark, _ in link.skipped):
            continue
        try:
            found, cut = _read_account(service, account, mine, today)
        except BankError as error:
            if error.problem in _OF_ONE_ACCOUNT:
                silent = error.problem
                continue
            if not has_read:
                raise
            return Reading(tuple(parts), error.problem)
        parts += found
        problem, has_read = problem or cut, True
    if not has_read and (silent or is_missing):
        raise BankError(silent or BankProblem.MISSING_ACCOUNT)
    if silent:
        problem = problem or BankProblem.SILENT_ACCOUNT
    elif is_missing:
        problem = problem or BankProblem.MISSING_ACCOUNT
    return Reading(tuple(parts), problem)


def _read_account(
    service: EnableBanking, account: BankAccount, mine: Sequence[Account], today: date
) -> tuple[tuple[StatementPart, ...], BankProblem | None]:
    """Lit un compte, depuis les derniers jours connus.

    Args:
        service: Le service.
        account: Le compte de la banque.
        mine: Ceux d'Iris qui le suivent, un par devise. Vide s'il est nouveau.
        today: Date du jour.

    Returns:
        Une partie par devise, et `PERIOD` si la banque ne donne plus tous ces jours.
    """
    if not (account.name or mine):
        account = replace(account, name=service.name_of(account))
    starts = [day for known in mine if (day := follow_bank.first_day(known, today))]
    currencies = [known.currency for known in mine]
    since = min(starts, default=None)
    try:
        return service.read(account, since, currencies), None
    except BankError as error:
        if error.problem is not BankProblem.PERIOD or since is None:
            raise
    # Trop loin pour cette banque : autant qu'elle veut bien, et la personne le saura.
    return service.read(account, None, currencies), BankProblem.PERIOD
