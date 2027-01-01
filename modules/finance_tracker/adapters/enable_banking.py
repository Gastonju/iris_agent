"""Les comptes de la personne, lus chez sa banque par le service Enable Banking.

Lecture seule. Presque tout peut manquer dans une réponse : chaque champ est vérifié avant de
servir, et rien de ce qu'elle contient ne va dans un journal ni dans une erreur.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import cache
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

from modules.finance_tracker.adapters.bank_key import BankKey
from modules.finance_tracker.entities.bank_link import NEVER_LEFT, BankError, BankProblem
from modules.finance_tracker.entities.bank_statement import (
    FoundOperation,
    LineDoubt,
    StatementPart,
)
from shared.clean_text import one_line
from shared.table_cells import CURRENCY_CODES, simple_text
from shared.typed_json import LONGEST_TEXT

logger = logging.getLogger(__name__)

_BASE_URL = "https://api.enablebanking.com"
_TIMEOUT_S = 20
# Une réponse qui arrive goutte à goutte ne doit pas retenir Iris.
_DEADLINE_S = 60.0
_LARGEST_ANSWER = 20_000_000
# La demande n'est jamais partie : pas d'Internet, ou un portail Wi-Fi qui bloque tout.
_NOT_CONNECTED = (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError)
# Bien plus que dix ans d'un compte très actif : au-delà, la suite annoncée tourne en rond.
_MOST_PAGES = 200
_MOST_LINES = 50_000
_LONGEST_NAME = 60
_LONGEST_ACCESS = timedelta(days=180)
_MARGIN = timedelta(hours=1)
# Une opération est parfois datée du prochain jour ouvré.
_LATE = timedelta(days=5)
# Des banques écrivent une date vide « 0001-01-01 » : le compte passerait pour connu depuis.
_FIRST_DAY = date(1970, 1, 1)

_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{8,100}")
_AMOUNT = re.compile(r"-?\d{1,12}(?:\.\d{1,6})?")
_BOOKED, _IN, _OUT = "BOOK", "CRDT", "DBIT"
# Soldes comptables d'abord. Jamais un « disponible » : il compte parfois le découvert autorisé.
_BALANCES = (("CLBD", "ITBD"), ("XPCD",), ("OTHR",))
# Le jour du débit, celui de l'achat, puis la date de valeur, qui ne dit rien de l'achat.
_DAYS = ("booking_date", "transaction_date", "value_date")

_CODES = {
    BankProblem.TOO_MANY: ("ASPSP_RATE_LIMIT_EXCEEDED",),
    BankProblem.BANK_DOWN: ("ASPSP_ERROR", "ASPSP_TIMEOUT"),
    BankProblem.EXPIRED: (
        *("CLOSED_SESSION", "EXPIRED_SESSION", "REVOKED_SESSION", "SESSION_DOES_NOT_EXIST"),
        *("WRONG_SESSION_STATUS", "ASPSP_PSU_ACTION_REQUIRED"),
    ),
    BankProblem.NOT_CONFIRMED: (
        *("ALREADY_AUTHORIZED", "EXPIRED_AUTHORIZATION_CODE", "WRONG_AUTHORIZATION_CODE"),
    ),
    BankProblem.NOT_ACTIVE: ("ACCESS_DENIED", "NO_ACCOUNTS_ADDED"),
    BankProblem.KEY_REFUSED: ("AUTHORIZATION_NOT_PROVIDED", "UNAUTHORIZED_ACCESS"),
    BankProblem.RETURN_ADDRESS: ("REDIRECT_URI_NOT_ALLOWED",),
    BankProblem.PERIOD: ("WRONG_TRANSACTIONS_PERIOD",),
}
_PROBLEMS = {code: problem for problem, codes in _CODES.items() for code in codes}
# Quand la réponse ne donne pas d'autre raison.
_PROBLEMS_OF_STATUS = {
    401: BankProblem.KEY_REFUSED,
    403: BankProblem.NOT_ACTIVE,
    429: BankProblem.TOO_MANY,
}


@dataclass(frozen=True)
class Bank:
    """Une banque que le service sait lire.

    Attributes:
        name: Son nom, à redonner tel quel.
        country: Son pays, en deux lettres.
        longest_access: Durée la plus longue d'un accord.
    """

    name: str
    country: str
    longest_access: timedelta


@dataclass(frozen=True)
class BankAccount:
    """Un compte, tant que dure la connexion.

    Attributes:
        uid: Son numéro pour cette connexion. Il change à la suivante.
        ids: Ses empreintes, les mêmes d'une connexion à l'autre, la plus récente en premier. Deux
            comptes ont la même première s'ils ont le même numéro : un par devise, par exemple.
        name: Ce que la banque en dit, vide si elle ne dit rien.
    """

    uid: str = field(repr=False)
    ids: tuple[str, ...] = field(repr=False)
    name: str = field(default="", repr=False)


@dataclass(frozen=True)
class BankSession:
    """Une connexion acceptée par la personne.

    Attributes:
        key: Son numéro.
        accounts: Ses comptes.
        until: Jour où l'accord finit.
    """

    key: str = field(repr=False)
    accounts: tuple[BankAccount, ...] = field(repr=False)
    until: date


@dataclass(frozen=True)
class _Line:
    """Une opération donnée par la banque. `currency` est vide si elle est illisible."""

    currency: str
    is_booked: bool
    operation: FoundOperation


@cache
def network() -> httpx.Client:
    """Client réseau, créé à la première demande. Il ne suit aucun renvoi : le jeton partirait."""
    return httpx.Client(timeout=_TIMEOUT_S, follow_redirects=False)


class EnableBanking:
    """Les demandes faites au service. Bloquantes : jamais sur le fil Qt.

    Toutes lèvent `BankError`. Aucune n'est refaite toute seule : la limite s'userait pour rien.
    """

    def __init__(
        self,
        key: BankKey,
        is_allowed: Callable[[], bool],
        client: Callable[[], httpx.Client] = network,
        now: Callable[[], float] = time.time,
    ) -> None:
        """Prépare les demandes, sans en faire aucune.

        Args:
            key: La clé de la personne.
            is_allowed: Dit si elle est toujours d'accord. Relu avant chaque demande.
            client: Donne le client réseau.
            now: Heure, en secondes depuis 1970.
        """
        self._key, self._is_allowed, self._client, self._now = key, is_allowed, client, now
        # Vrai dès qu'une demande d'opérations est partie : la banque la compte, même sans réponse.
        self.has_asked = False

    def return_address(self) -> str:
        """Adresse où la banque renvoie la personne, déclarée chez le service, en `https`."""
        answer = self._call("GET", "/application")
        if answer.get("active") is False:
            raise BankError(BankProblem.NOT_ACTIVE)
        for url in _list(answer.get("redirect_urls")):
            if isinstance(url, str) and url.startswith("https://"):
                return url
        raise BankError(BankProblem.RETURN_ADDRESS)

    def banks(self, country: str) -> tuple[Bank, ...]:
        """Banques de ce pays ouvertes aux particuliers, par ordre alphabétique.

        Args:
            country: Le pays, en deux lettres.
        """
        params = {"country": country, "psu_type": "personal", "service": "AIS"}
        found = {}
        for item in _items(self._call("GET", "/aspsps", params=params), "aspsps"):
            name, seconds = item.get("name"), item.get("maximum_consent_validity")
            if isinstance(name, str) and 0 < len(name) <= LONGEST_TEXT:
                longest = _LONGEST_ACCESS
                if type(seconds) is int and 0 < seconds < longest.total_seconds():
                    longest = timedelta(seconds=seconds)
                found[name] = Bank(name, country, longest)
        return tuple(sorted(found.values(), key=lambda bank: simple_text(bank.name)))

    def authorize(self, bank: Bank, address: str, state: str, language: str) -> str:
        """Demande la page où la banque interroge la personne.

        Args:
            bank: La banque.
            address: Adresse de retour (`return_address`).
            state: Texte tiré au hasard, que la banque rend dans l'adresse de retour.
            language: Langue de la page, en deux lettres.

        Returns:
            L'adresse de cette page, toujours en `https`.
        """
        # Une heure de marge : l'horloge du PC avance peut-être sur la leur.
        length = max(bank.longest_access - _MARGIN, bank.longest_access / 2)
        until = datetime.fromtimestamp(self._now(), UTC) + length
        body = {
            "access": {
                "valid_until": until.isoformat(timespec="seconds"),
                "balances": True,
                "transactions": True,
            },
            "aspsp": {"name": bank.name, "country": bank.country},
            "state": state,
            "redirect_url": address,
            "psu_type": "personal",
            "language": language,
        }
        url = self._call("POST", "/auth", body=body).get("url")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise BankError(BankProblem.UNREADABLE)
        return url

    def open_session(self, code: str) -> BankSession:
        """Ouvre la connexion que la personne vient d'accepter.

        Args:
            code: Celui de l'adresse de retour (`read_return`). Il ne sert qu'une fois.
        """
        try:
            answer = self._call("POST", "/sessions", body={"code": code})
            key = _identifier(answer.get("session_id"))
        except BankError as error:
            is_lost = error.problem in (BankProblem.SERVICE_DOWN, BankProblem.UNREADABLE)
            if is_lost and not error.was_refused:
                # La demande est partie : le service l'a peut-être acceptée.
                raise BankError(BankProblem.MAYBE_OPEN) from None
            raise
        return BankSession(key, _accounts(answer, "accounts"), self._end_of(answer))

    def session(self, key: str) -> BankSession:
        """Retrouve une connexion et ses comptes, sans leur nom.

        Args:
            key: Son numéro.
        """
        answer = self._call("GET", f"/sessions/{_identifier(key)}")
        if answer.get("status") != "AUTHORIZED":
            raise BankError(BankProblem.EXPIRED)
        return BankSession(key, _accounts(answer, "accounts_data"), self._end_of(answer))

    def close_session(self, key: str) -> None:
        """Ferme une connexion, et retire l'accord chez la banque si elle le permet.

        Se fait même si la personne ne veut plus rien envoyer : c'est ce qui coupe l'accès.
        """
        self._send("DELETE", f"/sessions/{_identifier(key)}")

    def name_of(self, account: BankAccount) -> str:
        """Ce que la banque dit d'un compte, vide si elle ne dit rien."""
        return _name(self._call("GET", f"/accounts/{account.uid}/details"))

    def read(
        self, account: BankAccount, since: date | None, followed: Sequence[str] = ()
    ) -> tuple[StatementPart, ...]:
        """Les opérations comptabilisées d'un compte et son solde : une partie par devise.

        Si la banque n'en dit rien, il n'y a qu'une partie, vide et sans devise.

        Args:
            account: Le compte.
            since: Premier jour voulu, `None` pour tout ce que la banque donne.
            followed: Devises qu'Iris suit déjà : une opération sans devise lisible va dans la
                première.
        """
        today = datetime.fromtimestamp(self._now(), UTC).date()
        lines = self._lines(account.uid, since, today)
        balances = self._call("GET", f"/accounts/{account.uid}/balances")
        return _parts(account, lines, list(_items(balances, "balances")), followed, since, today)

    def _lines(self, uid: str, since: date | None, today: date) -> list[_Line]:
        params = {"strategy": "longest"} if since is None else {"date_from": since.isoformat()}
        lines: list[tuple[_Line, bool]] = []
        given: Counter[_Line] = Counter()
        for _ in range(_MOST_PAGES):
            page = self._page(uid, params)
            here: Counter[_Line] = Counter()
            for item in _items(page, "transactions"):
                line = _read_line(item, today)
                here[line] += 1
                lines.append((line, here[line] <= given[line]))
            given |= here
            if len(lines) >= _MOST_LINES:
                break
            # Une page vide peut annoncer une suite.
            following = page.get("continuation_key")
            if not isinstance(following, str) or not following:
                return _with_repeats(lines)
            params = {**params, "continuation_key": following}
        raise BankError(BankProblem.UNREADABLE)

    def _page(self, uid: str, params: Mapping[str, str]) -> dict[str, Any]:
        had_asked, self.has_asked = self.has_asked, True
        try:
            return self._call("GET", f"/accounts/{uid}/transactions", params=params)
        except BankError as error:
            if error.problem in NEVER_LEFT:
                self.has_asked = had_asked
            raise

    def _end_of(self, answer: Mapping[str, Any]) -> date:
        access = answer.get("access")
        until = _day(access.get("valid_until")) if isinstance(access, Mapping) else None
        # Sans date, la plus courte supposition : la personne sera prévenue trop tôt, pas trop tard.
        return until or datetime.fromtimestamp(self._now(), UTC).date()

    def _call(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str] | None = None,
        body: Mapping[str, object] | None = None,
    ) -> dict[str, Any]:
        if not self._is_allowed():
            raise BankError(BankProblem.NOT_ALLOWED)
        return self._send(method, path, params, body)

    def _send(
        self,
        method: str,
        path: str,
        params: Mapping[str, str] | None = None,
        body: Mapping[str, object] | None = None,
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._key.token(self._now())}"}
        url, data, deadline = f"{_BASE_URL}{path}", bytearray(), time.monotonic() + _DEADLINE_S
        try:
            with self._client().stream(
                method, url, params=params, json=body, headers=headers, follow_redirects=False
            ) as answer:
                for chunk in answer.iter_bytes():
                    data += chunk
                    if len(data) > _LARGEST_ANSWER:
                        raise BankError(BankProblem.UNREADABLE)
                    if time.monotonic() > deadline:
                        raise BankError(BankProblem.SERVICE_DOWN)
        except httpx.HTTPError as error:
            logger.info("Banque injoignable : %s", type(error).__name__)
            is_offline = isinstance(error, _NOT_CONNECTED)
            problem = BankProblem.UNREACHABLE if is_offline else BankProblem.SERVICE_DOWN
            raise BankError(problem) from None
        content = _content(bytes(data))
        if answer.is_success and content is not None:
            return content
        problem = _problem(answer.status_code, content or {})
        logger.info("Réponse %d de la banque : %s", answer.status_code, problem)
        raise BankError(problem, was_refused=400 <= answer.status_code < 500)


def read_return(address: str, state: str) -> str:
    """Tire le code de l'adresse où la banque a renvoyé la personne.

    Args:
        address: Adresse collée par la personne.
        state: Texte tiré au hasard au départ : une autre adresse ne l'a pas.

    Raises:
        BankError: Ce n'est pas la bonne adresse, ou la personne a refusé.
    """
    try:
        # Un demi-caractère collé avec elle ne s'enverrait pas.
        address.encode()
        answer = parse_qs(urlsplit(address.strip()).query)
    except ValueError:
        raise BankError(BankProblem.WRONG_ADDRESS) from None
    if not hmac.compare_digest(answer.get("state", [""])[0].encode(), state.encode()):
        raise BankError(BankProblem.WRONG_ADDRESS)
    if "error" in answer:
        raise BankError(BankProblem.DECLINED)
    code = answer.get("code", [""])[0]
    if not code:
        raise BankError(BankProblem.WRONG_ADDRESS)
    return code


# ─── Lire une réponse ─────────────────────────────────────────────────────────


def _content(data: bytes) -> dict[str, Any] | None:
    """Contenu d'une réponse, `None` si ce n'est pas un objet JSON (portail Wi-Fi d'un hôtel…)."""
    if not data:
        return {}
    try:
        # Aucun montant ne passe par un nombre à virgule flottante.
        content = json.loads(data, parse_float=str)
    except (ValueError, RecursionError):
        return None
    return content if isinstance(content, dict) else None


def _problem(status: int, content: Mapping[str, Any]) -> BankProblem:
    code = content.get("error")
    if isinstance(code, str) and code in _PROBLEMS:
        return _PROBLEMS[code]
    if status in _PROBLEMS_OF_STATUS:
        return _PROBLEMS_OF_STATUS[status]
    is_broken = 200 <= status < 300 or 400 <= status < 500
    return BankProblem.UNREADABLE if is_broken else BankProblem.SERVICE_DOWN


def _list(value: object) -> list[Any]:
    """La liste, vide si ce n'en est pas une."""
    return value if isinstance(value, list) else []


def _items(page: Mapping[str, Any], name: str) -> Iterator[dict[str, Any]]:
    """Éléments d'une liste, sans ceux qui n'ont pas la forme attendue."""
    return (item for item in _list(page.get(name)) if isinstance(item, dict))


def _identifier(value: object) -> str:
    """Un numéro qui peut entrer dans une adresse."""
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise BankError(BankProblem.UNREADABLE)
    return value


def _day(value: object) -> date | None:
    try:
        day = date.fromisoformat(value[:10]) if isinstance(value, str) else None
    except ValueError:
        return None
    return day if day and day >= _FIRST_DAY else None


def _accounts(answer: Mapping[str, Any], name: str) -> tuple[BankAccount, ...]:
    """Les comptes d'une connexion, sauf ceux qui sont fermés, bloqués ou sans empreinte.

    Seule la première empreinte est sûre. Les autres désignent parfois un voisin : une carte porte
    aussi celle du compte courant qu'elle débite. Celles-là ne servent pas.
    """
    given = [(marks, item) for item in _items(answer, name) if (marks := _marks(item))]
    owners: defaultdict[str, set[str]] = defaultdict(set)
    for marks, _ in given:
        for mark in marks:
            owners[mark].add(marks[0])
    accounts = []
    for (first, *others), item in given:
        uid = item.get("uid")
        if isinstance(uid, str) and _IDENTIFIER.fullmatch(uid):
            own = [mark for mark in others if len(owners[mark]) == 1]
            accounts.append(BankAccount(uid, (first, *own), _name(item)))
    return tuple(accounts)


def _marks(item: Mapping[str, Any]) -> list[str]:
    """Les empreintes d'un compte, la sienne d'abord."""
    marks = [item.get("identification_hash"), *_list(item.get("identification_hashes"))]
    # Une empreinte de leur empreinte : courte, et sans rien de lisible. Un demi-caractère n'arrête
    # rien : la connexion vient de s'ouvrir, et son numéro serait perdu avec l'erreur.
    known = [
        hashlib.sha256(mark.encode(errors="surrogatepass")).hexdigest()
        for mark in marks
        if isinstance(mark, str) and mark
    ]
    return list(dict.fromkeys(known))


def _name(item: Mapping[str, Any]) -> str:
    """« Compte courant 4567 ». Le champ `name` de la banque, lui, est le nom de la personne."""
    kind = next(
        (text for key in ("details", "product") if isinstance(text := item.get(key), str) and text),
        "",
    )
    numbers = item.get("account_id")
    iban = numbers.get("iban") if isinstance(numbers, Mapping) else None
    end = iban[-4:] if isinstance(iban, str) else ""
    return one_line(f"{kind} {end}", _LONGEST_NAME)


# ─── Des réponses aux opérations ──────────────────────────────────────────────


def _with_repeats(lines: Sequence[tuple[_Line, bool]]) -> list[_Line]:
    """Marque ce qu'une page redonne d'une autre : la personne dira s'il y en a eu deux.

    Des banques redonnent en haut d'une page la fin de la précédente. Mais deux retraits pareils, de
    part et d'autre d'un changement de page, se lisent de la même façon : l'un d'eux serait perdu.
    Sans référence, ou si d'autres opérations portent la même, comme tous les achats d'un
    commerçant, rien ne laisse croire à une répétition : elles comptent toutes.

    Args:
        lines: Chaque ligne, et vrai si une autre page l'avait déjà donnée.
    """
    carried = Counter(line.operation.reference for line in {line for line, _ in lines})
    found = []
    for line, is_given in lines:
        operation = line.operation
        if is_given and operation.reference and carried[operation.reference] == 1:
            if not line.is_booked:
                # Elle n'est que comptée, avec celles en attente : une fois suffit.
                continue
            operation = replace(operation, doubts=(*operation.doubts, LineDoubt.REPEATED))
        found.append(replace(line, operation=operation))
    return found


def _parts(
    account: BankAccount,
    lines: Sequence[_Line],
    balances: Iterable[Mapping[str, Any]],
    followed: Sequence[str],
    since: date | None,
    today: date,
) -> tuple[StatementPart, ...]:
    """Range les opérations par devise. Un compte sans opération garde celle de son solde."""
    known = [(*_money(balance.get("balance_amount")), balance) for balance in balances]
    booked = [line.currency for line in lines if line.is_booked]
    # Un solde illisible ne prouve pas qu'il y a là un compte de plus.
    with_balance = [currency for currency, number, _ in known if number is not None]
    named = {currency for currency in (*booked, *with_balance) if currency}
    if "" in booked:
        named |= {*followed[:1]}
    readable = [currency for currency in (*followed, *booked, *with_balance) if currency in named]
    # Une opération sans devise lisible va avec les autres. Sans aucune, la personne la choisira.
    currencies = tuple(dict.fromkeys(readable)) or ("",)
    parts = []
    for rank, currency in enumerate(currencies):
        here = (currency, "") if rank == 0 else (currency,)
        own = [line for line in lines if line.currency in here]
        operations = _in_order([line.operation for line in own if line.is_booked])
        closing, closing_day = _closing(
            [(number, balance) for code, number, balance in known if code and code == currency],
            today,
        )
        parts.append(
            StatementPart(
                name=account.name,
                currency=currency or None,
                operations=operations,
                closing=closing,
                closing_day=closing_day,
                first_day=since or min([today, *(line.day for line in operations if line.day)]),
                last_day=today,
                skipped=sum(not line.is_booked for line in own),
                bank_ids=account.ids,
            )
        )
    return tuple(parts)


def _money(value: object) -> tuple[str, Decimal | None]:
    """Devise et nombre. Une devise inconnue, comme « XXX », vaut un texte vide."""
    if not isinstance(value, Mapping):
        return "", None
    code, number = value.get("currency"), value.get("amount")
    is_number = isinstance(number, str) and _AMOUNT.fullmatch(number)
    exact = Decimal(number) if is_number and isinstance(number, str) else None
    return (code if isinstance(code, str) and code in CURRENCY_CODES else ""), exact


def _read_line(item: Mapping[str, Any], today: date) -> _Line:
    currency, number = _money(item.get("transaction_amount"))
    booked, bought, moved = (_day(item.get(key)) for key in _DAYS)
    day = booked or bought or moved
    side = item.get("credit_debit_indicator")
    doubts = []
    if day is None:
        doubts.append(LineDoubt.NO_DAY)
    elif day > today + _LATE:
        doubts.append(LineDoubt.LATER)
    if number is None:
        doubts.append(LineDoubt.NO_AMOUNT)
    elif side == _OUT:
        # Des banques écrivent déjà le moins.
        number = -abs(number)
    elif side != _IN or number < 0:
        # Une entrée négative se contredit : à la personne de dire.
        doubts.append(LineDoubt.NO_SIGN)
    if number is not None and not currency:
        doubts.append(LineDoubt.NO_CURRENCY)
    reference = item.get("entry_reference")
    operation = FoundOperation(
        day,
        _label(item, is_out=side == _OUT),
        number,
        tuple(doubts),
        one_line(reference, LONGEST_TEXT) if isinstance(reference, str) else "",
        other_day=None if bought == day else bought,
    )
    return _Line(currency, item.get("status") == _BOOKED, operation)


def _label(line: Mapping[str, Any], *, is_out: bool) -> str:
    """Le libellé de la banque, précédé de l'autre personne s'il ne la nomme pas."""
    texts = _list(line.get("remittance_information"))
    words = " ".join(text for text in texts if isinstance(text, str))
    other = line.get("creditor" if is_out else "debtor")
    name = other.get("name") if isinstance(other, Mapping) else None
    if isinstance(name, str) and simple_text(name) not in simple_text(words):
        words = f"{name} {words}"
    if not words.strip():
        code = line.get("bank_transaction_code")
        kind = code.get("description") if isinstance(code, Mapping) else None
        words = kind if isinstance(kind, str) else ""
    return one_line(words, LONGEST_TEXT)


def _in_order(lines: list[FoundOperation]) -> tuple[FoundOperation, ...]:
    """De la plus ancienne à la plus récente, sans date à la fin."""
    days = [line.day for line in lines if line.day]
    if days and days[0] > days[-1]:
        # Les banques donnent souvent la dernière d'abord : l'ordre d'une même journée compte.
        lines = lines[::-1]
    return tuple(sorted(lines, key=lambda line: line.day or date.max))


def _closing(
    balances: Iterable[tuple[Decimal | None, Mapping[str, Any]]], today: date
) -> tuple[Decimal | None, date | None]:
    """Le solde comptable le plus récent, et son jour, jamais à venir."""
    known = [
        (balance.get("balance_type"), min(_balance_day(balance) or today, today), number)
        for number, balance in balances
        if number is not None
    ]
    for kinds in _BALANCES:
        fitting = [(day, kinds.index(kind), number) for kind, day, number in known if kind in kinds]
        if fitting:
            day, _, number = max(fitting)
            return number, day
    return None, None


def _balance_day(balance: Mapping[str, Any]) -> date | None:
    return _day(balance.get("reference_date")) or _day(balance.get("last_change_date_time"))
