"""La connexion directe à une banque, pour qui a sa propre clé (voir `adapters/bank_key.py`).

Un seul échange à la fois, hors du fil Qt. Rien n'est lu sans l'accord de la personne, ni quand le
module est éteint. Fermer une connexion reste toujours permis : c'est ce qui coupe l'accès. Iris ne
voit jamais le mot de passe : il se donne sur la page de la banque.
"""

from __future__ import annotations

import logging
import secrets
import time
import webbrowser
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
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
from modules.finance_tracker.use_cases.save_statement import linked_account, linked_accounts
from shared.bookkeeping import ConnectedBank
from shared.i18n import translator
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature, ConsentStatus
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
# Ce qui a empêché une déconnexion.
_OF_CLOSING = (BankProblem.NOT_CLOSED, BankProblem.NO_KEY)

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

    def open_ledger(self) -> bool:
        """Ouvre le livre s'il est fermé, même module éteint. Vrai s'il est déjà ouvert.

        Sinon, `BankConnection.close_left` est rappelé une fois le livre ouvert, ou `note_locked`
        s'il ne s'ouvre pas.
        """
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
    # Émis par un autre fil : la réponse et ce qu'il faut en faire, puis les connexions qu'il
    # fallait fermer et celles qui le sont.
    _answered = Signal(object, object)
    _was_closed = Signal(object, object)

    def __init__(self, access: BankAccess, desk: LedgerDesk, run: Run) -> None:
        """Prépare la connexion, sans rien demander (voir `start`).

        Args:
            access: Le réseau, l'horloge, les accords.
            desk: Le module.
            run: Exécute un travail lent.
        """
        super().__init__()
        self._access, self._desk, self._run = access, desk, run
        self._consents = access.consents or ConsentManager(SqliteConsentRepository())
        # Celle de la personne, `None` tant que le trousseau ne l'a pas donnée.
        self.key: BankKey | None = None
        self._is_on = False
        self.step = BankStep.IDLE
        # Ce qui a empêché de se connecter ou de se déconnecter.
        self.problem: BankProblem | None = None
        # La réponse à une ouverture s'est perdue : Iris ne peut pas fermer cet accès-là. À part de
        # `problem`, que la demande suivante remplace. Vrai jusqu'à la prochaine banque connectée.
        self.may_be_open = False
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
        # Vrai si l'accord a été retiré avant que le livre s'ouvre : ses banques sont à fermer.
        self.is_leaving = False
        # À fermer aussi, mais pas encore écrites dans le livre, avec la fin de leur accord.
        self._unsaved: dict[str, date] = {}
        # La demande est partie, et le service n'a pas encore répondu.
        self._closing: set[str] = set()
        self._answered.connect(self._on_answer)
        self._was_closed.connect(self._on_closed)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_due)

    def start(self) -> None:
        """Relit les banques connectées de temps en temps, tant que le module est allumé."""
        self._is_on = True
        self.close_left()
        if self.key is not None:
            QTimer.singleShot(_FIRST_LOOK_MS, self, self.refresh_due)

    def stop(self) -> None:
        """Ne lit plus rien, et oublie ce qui a été lu. Ce qui reste à fermer le sera quand même."""
        self._is_on = False
        self._leave()
        self._banks = ()
        if self.problem not in _OF_CLOSING:
            self.problem = None
        self._waiting.clear()
        self._problems.clear()
        self._tried.clear()
        self._set_timer()

    # ─── L'accord de la personne ──────────────────────────────────────────────

    @property
    def is_allowed(self) -> bool:
        """Vrai si la personne accepte qu'Iris passe par ce service. Refusé par défaut."""
        return self._consents.is_granted(ConsentFeature.BANK_CONNECTION)

    @property
    def was_answered(self) -> bool:
        """Vrai si la personne a déjà donné ou retiré l'accord. Sinon, aucune banque à fermer."""
        return self._consents.status(ConsentFeature.BANK_CONNECTION) is not ConsentStatus.UNDECIDED

    def set_allowed(self, allowed: bool) -> None:
        """Donne ou retire l'accord. Le retirer déconnecte toutes les banques."""
        self._consents.set_consent(ConsentFeature.BANK_CONNECTION, granted=allowed)
        if not allowed:
            self._leave()
            self._banks = ()
            self.problem = None
            self.is_leaving = True
            self.close_left()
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

        Ceux que la personne avait laissés de côté, ou effacés, se rangent à nouveau.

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
            lost=self._close,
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
        old = follow_bank.same_bank(self._desk.ledger, bank.name, bank.country)
        if not session.accounts:
            self.problem = BankProblem.NOT_ACTIVE
        elif not self._desk.change_ledger(lambda ledger: follow_bank.add_link(ledger, link)):
            self.problem = BankProblem.NOT_SAVED
        else:
            self._banks, self.may_be_open = (), False
            if old is not None:
                if waiting := self._waiting.get(old.session):
                    self._waiting[session.key] = replace(waiting, session=session.key)
                self._forget([old.session])
                self.close_left()
            self._read(session.key, session.accounts, is_shown=True)
            return
        self._close(session)

    # ─── Relire ───────────────────────────────────────────────────────────────

    @property
    def links(self) -> tuple[ConnectedBank, ...]:
        """Les banques connectées."""
        ledger, now, found = self._desk.ledger, self._now(), []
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
        """Relit l'une après l'autre les banques qui en ont besoin, si rien d'autre n'est ouvert.

        Retente aussi les fermetures qui restent, même module éteint.
        """
        self.close_left()
        if not self._is_on:
            return
        now = self._now()
        if self.step is BankStep.WAITING and now - self._opened_at >= _PAGE_LASTS_S:
            self._leave()
            self.problem = BankProblem.NOT_CONFIRMED
            self.changed.emit()
        if self.step is not BankStep.IDLE or self._desk.is_reviewing or not self.is_allowed:
            return
        self._queue = [
            link.session
            for link in self._desk.ledger.links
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
        link, now = self._link(key), self._now()
        if link is None or follow_bank.next_read(link, now):
            return
        if not self._desk.change_ledger(partial(follow_bank.count_reading, session=key, now=now)):
            self._problems[key] = BankProblem.NOT_SAVED
            self.changed.emit()
            return
        self._tried.add(key)
        ledger, today = self._desk.ledger, datetime.fromtimestamp(now, UTC).date()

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

        if not self._desk.change_ledger(add):
            self._problems[key] = BankProblem.NOT_SAVED
            return
        self._waiting.pop(key, None)
        if reading.problem is not None:
            self._problems[key] = reading.problem
        if left[0].parts:
            self._waiting[key] = left[0]
            if is_shown and not self._desk.is_reviewing:
                self.check(key)

    def _on_failure(self, key: str, problem: BankProblem, *, has_left: bool) -> None:
        self._problems[key] = problem
        if not has_left:
            self._tried.discard(key)
        self._desk.change_ledger(
            partial(
                follow_bank.note_failure,
                session=key,
                problem=problem,
                now=self._now(),
                has_left=has_left,
            )
        )

    # ─── Se déconnecter ───────────────────────────────────────────────────────

    def disconnect_from(self, key: str) -> None:
        """Ferme une connexion. Les comptes et leurs opérations restent dans Iris.

        Args:
            key: Son numéro.
        """
        link = self._link(key)
        if link is None:
            return
        # La lecture d'une autre banque continue.
        if self._current is None or self._current.key in ("", key):
            self._leave()
        self.problem = None
        if self._desk.change_ledger(partial(follow_bank.leave, leaving={key: link.until})):
            self._forget([key])
            self.close_left()
        else:
            self.problem = BankProblem.NOT_SAVED
        self.changed.emit()

    def close_all(self, before: Ledger) -> None:
        """Ferme les connexions d'un livre qui vient d'être effacé.

        Args:
            before: Ce livre.
        """
        self._leave()
        self._unsaved |= {link.session: link.until for link in before.links}
        self._unsaved |= {known.session: known.until for known in before.to_close}
        self.close_left()

    @property
    def is_closing(self) -> bool:
        """Vrai si le service n'a pas encore répondu à une demande de fermeture."""
        return bool(self._closing)

    @property
    def has_left(self) -> bool:
        """Vrai s'il reste une connexion à fermer."""
        return self.is_leaving or bool(self._unsaved or self._desk.ledger.to_close)

    def close_left(self) -> None:
        """Ferme les connexions dont la personne ne veut plus, dès que le livre est ouvert.

        Il les retient d'abord : si Iris se ferme avant la réponse du service, ce sera pour le
        lancement suivant.
        """
        was_asked, is_open = self.is_leaving or bool(self._unsaved), self._desk.open_ledger()
        if is_open:
            self._note_leaving()
        left = {*(known.session for known in self._desk.ledger.to_close), *self._unsaved}
        if self.key is None:
            # Dit à qui vient de le demander, pas à chaque lancement.
            if left and was_asked:
                self.problem = BankProblem.NO_KEY
                self.changed.emit()
            return
        if sessions := left - self._closing:
            self._closing |= sessions
            self._run(lambda: self._close_apart(sessions))
        elif is_open and not left and self.problem in _OF_CLOSING:
            self.problem = None
            self.changed.emit()
        self._set_timer()

    def note_locked(self) -> None:
        """Le livre ne s'ouvre pas : ce qui reste à fermer devra attendre."""
        if self.problem is None and self.has_left:
            self.problem = BankProblem.NOT_CLOSED
            self.changed.emit()

    def _note_leaving(self) -> None:
        """Écrit dans le livre les connexions à fermer, toutes si l'accord manque."""
        leaving = dict(self._unsaved)
        if self.is_leaving or not self.is_allowed:
            leaving |= {link.session: link.until for link in self._desk.ledger.links}
        self.is_leaving = False
        self._forget(leaving)
        if not leaving or self._desk.change_ledger(partial(follow_bank.leave, leaving=leaving)):
            leaving = {}
        # Si le PC refuse, la demande de fermeture part quand même.
        self._unsaved = leaving

    def _forget(self, sessions: Iterable[str]) -> None:
        for session in sessions:
            self._waiting.pop(session, None)
            self._problems.pop(session, None)

    def _close(self, session: BankSession) -> None:
        """Ferme une connexion que le livre ne connaît pas."""
        self._unsaved[session.key] = session.until
        self.close_left()

    def _close_apart(self, sessions: set[str]) -> None:
        service, closed = self._make_service(lambda: True), set[str]()
        for session in sessions:
            try:
                service.close_session(session)
            except BankError as error:
                # Déjà finie, ou retirée chez la banque : c'est ce que la personne voulait.
                if error.problem is not BankProblem.EXPIRED:
                    continue
            except Exception as error:
                # Le nom de l'erreur seulement : son texte recopie parfois la réponse du service.
                logger.warning("Déconnexion impossible : %s", type(error).__name__)
                continue
            closed.add(session)
        self._was_closed.emit(sessions, closed)

    def _on_closed(self, asked: set[str], closed: set[str]) -> None:
        self._closing -= asked
        # Une fois l'accord fini, il n'y a plus rien à fermer.
        done = {*closed, *follow_bank.list_over(self._desk.ledger, self._now())}
        if done and self._desk.change_ledger(partial(follow_bank.remove_links, sessions=done)):
            self._unsaved = {key: day for key, day in self._unsaved.items() if key not in done}
        if self.has_left:
            self.problem = self.problem or BankProblem.NOT_CLOSED
        elif self.problem in _OF_CLOSING:
            self.problem = None
        self._set_timer()
        self.changed.emit()

    # ─── Coulisses ────────────────────────────────────────────────────────────

    def _now(self) -> int:
        return int(self._access.now())

    def _link(self, key: str) -> BankLink | None:
        return next((link for link in self._desk.ledger.links if link.session == key), None)

    def _set_timer(self) -> None:
        """Regarde toutes les demi-heures, tant que le module est allumé ou qu'il reste à fermer."""
        if self.key is None or not (self._is_on or self.has_left):
            self._timer.stop()
        elif not self._timer.isActive():
            self._timer.start(_LOOK_MS)

    def _leave(self) -> None:
        """Abandonne l'échange en cours : plus rien n'est demandé, et sa réponse sera jetée."""
        self._current = None
        self.step, self._asked, self._queue = BankStep.IDLE, None, []

    def _make_service(self, is_allowed: Callable[[], bool]) -> EnableBanking:
        if self.key is None:
            raise BankError(BankProblem.NO_KEY)
        return EnableBanking(self.key, is_allowed, self._access.client, self._access.now)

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
        if answer is BankProblem.MAYBE_OPEN:
            # Vrai aussi pour qui a abandonné entre-temps.
            self.may_be_open = True
            self.changed.emit()
        if request is not self._current:
            if not is_problem:
                request.lost(answer)
            return
        self._current, self.step = None, BankStep.IDLE
        if not is_problem:
            request.then(answer)
        elif request.key:
            has_left = request.service.has_asked or answer not in NEVER_LEFT
            self._on_failure(request.key, answer, has_left=has_left)
        elif answer is not BankProblem.MAYBE_OPEN:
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
    # La banque donne parfois plusieurs comptes sous un même numéro, comme un par devise.
    numbers = Counter(account.ids[0] for account in accounts)
    unread = numbers.copy()
    parts: list[StatementPart] = []
    problem: BankProblem | None = None
    silent: BankProblem | None = None
    has_read = False
    for account in accounts:
        if _is_left_out(account, link, ledger):
            continue
        mine = linked_accounts(ledger.accounts, account.ids[0])
        # Deux comptes du même numéro : rien ne dit lequel a une opération sans devise lisible.
        followed = tuple(mine) if numbers[account.ids[0]] == 1 else ()
        try:
            found, cut = _read_account(service, account, mine, followed, today)
        except BankError as error:
            if error.problem in _OF_ONE_ACCOUNT:
                silent = error.problem
                continue
            if not has_read:
                raise
            return Reading(_named(parts, link, ledger, unread), error.problem)
        parts += found
        unread[account.ids[0]] -= 1
        problem, has_read = problem or cut, True
    given = _named(parts, link, ledger, unread)
    linked = [linked_account(ledger, part) for part in given]
    is_missing = not accounts or any(
        known.key in link.accounts and known not in linked for known in ledger.accounts
    )
    if not has_read and (silent or is_missing):
        raise BankError(silent or BankProblem.MISSING_ACCOUNT)
    if silent:
        problem = problem or BankProblem.SILENT_ACCOUNT
    elif is_missing:
        problem = problem or BankProblem.MISSING_ACCOUNT
    return Reading(given, problem)


def _is_left_out(account: BankAccount, link: BankLink, ledger: Ledger) -> bool:
    """Vrai si la personne n'a voulu de ce compte dans aucune devise.

    Sa première empreinte qu'Iris connaît le dit : les suivantes sont peut-être celles d'un voisin.
    """
    for mark in account.ids:
        if linked_accounts(ledger.accounts, mark):
            return False
        if any(mark == skipped for skipped, _ in link.skipped):
            return True
    return False


def _named(
    parts: Iterable[StatementPart], link: BankLink, ledger: Ledger, unread: Mapping[str, int]
) -> tuple[StatementPart, ...]:
    """Dit de quelle devise est un compte dont la banque ne dit rien, et si un autre manque.

    Deux comptes ont le même numéro, l'un en euros et l'autre en dollars. Le premier parle des
    euros, le second de rien : rien n'a bougé dans les dollars. Mais s'il n'y a que le premier, les
    dollars n'ont pas été lus.

    Un compte qui ne répond pas est sans doute celui de la devise connue qui manque. S'il n'en
    manque pas, il est peut-être de la même devise que l'autre, qui n'est alors pas entier.

    Args:
        parts: Les comptes lus. Celui dont la banque ne dit rien est vide et sans devise.
        link: La connexion : elle retient aussi les devises que la personne a laissées de côté.
        ledger: Le livre.
        unread: Par numéro, combien de comptes n'ont pas répondu.
    """
    same: defaultdict[str, list[StatementPart]] = defaultdict(list)
    for part in parts:
        same[part.bank_ids[0]].append(part)
    given: list[StatementPart] = []
    for mark, each in same.items():
        quiet = [part for part in each if part.currency is None and not part.operations]
        here = [part for part in each if part not in quiet]
        followed = linked_accounts(ledger.accounts, mark)
        left = [name for name in followed if name not in {part.currency for part in here}]
        if len(left) <= len(quiet):
            here += (replace(part, currency=name) for part, name in zip(quiet, left, strict=False))
        left_out = {
            name for skipped, name in (*link.skipped, *link.offered_again) if skipped == mark
        }
        missing = {*followed, *left_out} - {part.currency for part in here}
        is_partial = unread[mark] > len(missing)
        given += (replace(part, is_partial=is_partial) for part in here)
    return tuple(given)


def _read_account(
    service: EnableBanking,
    account: BankAccount,
    mine: Mapping[str, Account],
    followed: Sequence[str],
    today: date,
) -> tuple[tuple[StatementPart, ...], BankProblem | None]:
    """Lit un compte, depuis les derniers jours connus.

    Args:
        service: Le service.
        account: Le compte de la banque.
        mine: Ceux d'Iris qui le suivent, par devise. Vide s'il est nouveau.
        followed: Leurs devises, si ce compte est le seul à pouvoir les donner.
        today: Date du jour.

    Returns:
        Une partie par devise, et `PERIOD` si la banque ne donne plus tous ces jours.
    """
    if not (account.name or mine):
        account = replace(account, name=service.name_of(account))
    starts = [day for known in mine.values() if (day := follow_bank.first_day(known, today))]
    since = min(starts) if len(starts) == len(mine) > 0 else None
    try:
        return service.read(account, since, followed), None
    except BankError as error:
        if error.problem is not BankProblem.PERIOD or since is None:
            raise
    # Trop loin pour cette banque : autant qu'elle veut bien, et la personne le saura.
    return service.read(account, None, followed), BankProblem.PERIOD
