"""La connexion directe, de l'accord de la personne à ses comptes, contre un faux service."""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
import pytest
from PySide6.QtCore import QCoreApplication

from modules.finance_tracker.adapters.bank_key import BankKey
from modules.finance_tracker.adapters.enable_banking import EnableBanking
from modules.finance_tracker.adapters.ledger_file import LedgerFile
from modules.finance_tracker.bank_connection import BankAccess, BankConnection
from modules.finance_tracker.entities.bank_link import BankProblem
from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.finance_tracker import FinanceTracker
from scripts import grant_consent
from shared.bookkeeping import PartChoice
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher.finance_words import BANK_PROBLEM_TEXTS, BANK_TITLE
from shared.launcher.home_window import SCREEN_CONSENTS, HomeWindow
from shared.launcher.widgets import ToggleSwitch
from shared.module_status import ModuleStatus
from shared.security.sealed_file import LockedFile
from tests._fake_bank import (
    NOW,
    RETURN_ADDRESS,
    SESSION,
    UID,
    FakeBank,
    account,
    balance,
    bank_key,
    booked,
    refusal,
)
from tests._finance import MAIN, operation
from tests._finance_desk import Desk, keep_new
from tests._finance_screen import settle
from tests._portfolio import shown_text

pytestmark = pytest.mark.usefixtures("qt_app")

_D = Decimal
_HOUR = 3600
_OTHER_UID = "17cc67f4-45d6-494b-adac-09b5cbc7e2b6"
_NEW_SESSION = "99999999-2222-4333-8444-555555555555"
_READ_SESSION, _CLOSE_SESSION = f"GET /sessions/{SESSION}", f"DELETE /sessions/{SESSION}"
_LINES = f"GET /accounts/{UID}/transactions"
_BALANCES = f"GET /accounts/{UID}/balances"
_OTHER_LINES = f"GET /accounts/{_OTHER_UID}/transactions"
_OTHER_BALANCES = f"GET /accounts/{_OTHER_UID}/balances"
_MAIN, _SAVINGS = (UID, "empreinte"), (_OTHER_UID, "autre empreinte")
# Elle porte aussi l'empreinte du compte courant, qu'elle débite.
_CARD = (_OTHER_UID, "carte", "empreinte")
# Le service a déjà changé d'empreintes une fois : l'ancienne vient derrière la nouvelle.
_RENAMED = (UID, "nouvelle", "empreinte")
_RENAMED_SAVINGS = (_OTHER_UID, "autre nouvelle", "autre empreinte")
_MONTH = [
    booked("2026-12-28", "VIR SALAIRE DECEMBRE", "1500.00"),
    booked("2026-12-14", "CARTE 13/12 BOULANGERIE DU PORT", "-5.20"),
    booked("2026-12-05", "PRLV LOYER RESIDENCE DES PINS", "-600.00"),
]
_COFFEE = booked("2026-12-29", "CARTE CAFE DU COIN", "-2.50")
_HOTEL = booked(
    *("2026-12-30", "HOTEL BROADWAY", "-120.00"),
    transaction_amount={"currency": "USD", "amount": "120.00"},
)
_SAME_MONTH = """Date;Libellé;Montant;Solde
05/12/2026;PRLV LOYER RESIDENCE DES PINS;-600,00;1400,00
14/12/2026;CARTE 13/12 BOULANGERIE DU PORT;-5,20;1394,80
28/12/2026;VIR SALAIRE DECEMBRE;1500,00;2894,80
"""


class _Site:
    """Un PC qui a une clé, relié à un faux service. L'horloge et le navigateur sont faux aussi."""

    def __init__(self, folder: Path) -> None:
        self.bank, self.now, self.opened = FakeBank(), NOW, []  # type: ignore[var-annotated]
        self.bank.answers[_LINES] = {"transactions": _MONTH, "continuation_key": None}
        self.bank.answers[_BALANCES] = {"balances": [balance("CLBD", "2894.80", "2026-12-28")]}
        self.kept_consents = SqliteConsentRepository(folder / "accords.db")
        self.consents = ConsentManager(self.kept_consents)
        client = self.bank.client()
        access = BankAccess(
            self._key, self.consents, lambda: client, self.opened.append, lambda: self.now
        )
        self.desk, self.has_key = Desk(folder, access), True

    def _key(self) -> BankKey | None:
        """Dans le même trousseau que celle du livre : muet, il ne donne ni l'une ni l'autre."""
        return bank_key() if self.has_key and self.desk.vault.is_answering else None

    def go(self) -> None:
        self.desk.later.go()

    def open(self, saved: Ledger | None = None) -> tuple[FinanceTracker, BankConnection]:
        finance = self.desk.open(saved)
        assert finance.connection is not None
        return finance, finance.connection

    def ask(self, connection: BankConnection, bank: str = "Banque Imaginaire") -> None:
        """Va jusqu'à la page de la banque."""
        connection.set_allowed(True)
        connection.look_up("FR")
        self.go()
        connection.connect_to(bank)
        self.go()

    def back(self, **changes: str) -> str:
        """L'adresse où la banque renvoie la personne."""
        sent = next(sent for name, sent in reversed(self.bank.asked) if name == "POST /auth")
        return f"{RETURN_ADDRESS}?{urlencode({'state': sent['state'], 'code': 'c0de', **changes})}"

    def lose(
        self, connection: BankConnection, answer: object, bank: str = "Banque Imaginaire"
    ) -> None:
        """Va jusqu'à l'ouverture de la connexion, où le service répond ceci."""
        self.ask(connection, bank)
        self.bank.answers["POST /sessions"] = answer  # type: ignore[assignment]
        connection.finish(self.back())
        self.go()

    def connect(self) -> tuple[FinanceTracker, BankConnection]:
        """Une banque connectée, dont la personne a gardé toutes les opérations."""
        finance, connection = self.open()
        self.ask(connection)
        connection.finish(self.back())
        self.go()
        assert finance.save_statement(keep_new(finance))
        self.bank.asked.clear()
        return finance, connection

    def later(self, hours: float = 12) -> None:
        self.now += hours * _HOUR

    def look(self, connection: BankConnection, times: int = 1, hours: float = 12) -> None:
        """Laisse passer le temps. Iris regarde d'elle-même, à chaque fois, ce qu'il faut relire."""
        for _ in range(times):
            self.later(hours)
            connection.refresh_due()
            self.go()

    def add_savings(self) -> None:
        """Un livret de plus, chez la même banque."""
        self._add(account(_OTHER_UID, "autre empreinte", product="Livret", account_id={}))

    def add_twin(self, currency: str) -> None:
        """Un deuxième compte du même numéro, dans cette devise."""
        self._add(account(_OTHER_UID, product="Compte voyage"), currency)

    def add_card(self) -> None:
        """Une carte, qui a son propre compte chez la banque."""
        uid, *marks = _CARD
        self._add(account(uid, marks[0], identification_hashes=marks, product="Carte"))

    def _add(self, other: dict[str, Any], currency: str = "EUR") -> None:
        self.bank.answers["POST /sessions"] = {
            "session_id": SESSION,
            "accounts": [other, account()],
            "access": {"valid_until": "2027-06-27T09:00:00+00:00"},
        }
        mark = other["identification_hash"]
        self.bank.answers[_READ_SESSION] = _session(_MAIN, (_OTHER_UID, mark))
        self.bank.answers[f"GET /accounts/{_OTHER_UID}/details"] = other
        self.bank.answers[_OTHER_LINES] = {"transactions": []}
        amount = balance("CLBD", "50.00", "2026-12-28", currency)
        self.bank.answers[_OTHER_BALANCES] = {"balances": [amount]}

    def add_bank(self, connection: BankConnection) -> None:
        """Une deuxième banque, dont la personne n'a pas encore rangé le compte."""
        self.bank.answers["POST /sessions"] = {
            "session_id": _NEW_SESSION,
            "accounts": [account(_OTHER_UID, "autre empreinte")],
            "access": {"valid_until": "2027-06-27T09:00:00+00:00"},
        }
        self.bank.answers[f"GET /sessions/{_NEW_SESSION}"] = _session(_SAVINGS)
        self.bank.answers[_OTHER_LINES] = {"transactions": []}
        self.bank.answers[_OTHER_BALANCES] = {"balances": [balance("CLBD", "50.00", "2026-12-28")]}
        self.bank.answers[f"DELETE /sessions/{_NEW_SESSION}"] = {"message": "OK"}
        self.ask(connection, "Épargne du Port")
        connection.finish(self.back())
        self.go()
        self.bank.asked.clear()


@pytest.fixture
def site(tmp_path: Path) -> _Site:
    return _Site(tmp_path)


def _labels(finance: FinanceTracker) -> list[str]:
    return [line.label for line in finance.operations()]


def _raising(error: Exception) -> Callable[[httpx.Request], httpx.Response]:
    """Une demande qui ne reçoit pas de réponse."""

    def answer(_request: httpx.Request) -> httpx.Response:
        raise error

    return answer


# Le service n'a pas dit que c'était fermé : une panne, une erreur imprévue, plus de réseau.
_NO_CONFIRMATION = [
    refusal(500),
    _raising(ArithmeticError("imprévu")),
    _raising(httpx.ConnectError("pas de réseau")),
]


def _only_recent(request: httpx.Request) -> object:
    """Une banque qui ne remonte pas jusqu'au jour demandé."""
    if "date_from" in request.url.params:
        return refusal(422, "WRONG_TRANSACTIONS_PERIOD")
    return {"transactions": _MONTH}


def _session(*accounts: tuple[str, ...]) -> dict[str, object]:
    """Une connexion acceptée, et ses comptes : le numéro et les empreintes de chacun."""
    return {
        "status": "AUTHORIZED",
        "accounts_data": [
            {"uid": uid, "identification_hash": marks[0], "identification_hashes": marks}
            for uid, *marks in accounts
        ],
        "access": {"valid_until": "2027-06-27T09:00:00+00:00"},
    }


# ─── Sans clé, sans accord ────────────────────────────────────────────────────


def test_without_a_key_nothing_of_it_exists(tmp_path: Path) -> None:
    assert Desk(tmp_path).open().connection is None


def test_nothing_leaves_without_the_agreement_of_the_person(site: _Site) -> None:
    finance, connection = site.open()
    assert not connection.is_allowed
    connection.look_up("FR")
    site.go()
    assert (connection.problem, connection.banks) == (BankProblem.NOT_ALLOWED, ())
    connection.refresh_due()
    site.go()
    assert (site.bank.asked, site.opened, finance.state) == ([], [], "empty")


# ─── Se connecter ─────────────────────────────────────────────────────────────


def test_from_the_list_of_banks_to_the_accounts(site: _Site) -> None:
    finance, connection = site.open()
    connection.set_allowed(True)
    connection.look_up("FR")
    assert (connection.step, connection.country) == ("asking", "FR")
    site.go()
    assert (connection.step, connection.banks) == (
        "idle",
        ("Banque Imaginaire", "Épargne du Port"),
    )
    connection.connect_to("Banque Imaginaire")
    site.go()
    assert (connection.step, site.opened) == ("waiting", ["https://auth.exemple.fr/depart"])
    connection.finish(site.back())
    assert connection.step == "reading"
    site.go()

    # Ses comptes se montrent aussitôt, comme un relevé. Rien n'est encore enregistré.
    assert (connection.step, connection.problem, connection.banks) == ("idle", None, ())
    assert finance.statement is not None and finance.accounts == ()
    (part,) = finance.statement.parts
    assert (part.name, part.closing, len(part.operations)) == (
        "Compte courant 4567",
        _D("2894.80"),
        3,
    )
    (bank,) = connection.links
    assert (bank.name, bank.until, bank.new_accounts) == (
        "Banque Imaginaire",
        date(2027, 6, 27),
        1,
    )
    assert finance.save_statement(keep_new(finance, name="Courant"))
    assert (finance.statement, finance.last_saved, finance.balance) == (None, 0, _D("2894.80"))
    assert _labels(finance) == [line["remittance_information"][0] for line in _MONTH]
    (bank,) = connection.links
    assert (bank.new_accounts, bank.to_check, bank.problem, bank.next_read) == (0, 0, "", None)
    assert bank.read_at == datetime.fromtimestamp(NOW)
    # Tout est encore là au lancement suivant.
    _, again = site.open()
    assert [known.name for known in again.links] == ["Banque Imaginaire"]


def test_a_list_of_banks_that_did_not_come_can_be_asked_again(site: _Site) -> None:
    _, connection = site.open()
    connection.set_allowed(True)
    banks = site.bank.answers["GET /aspsps"]
    site.bank.answers["GET /aspsps"] = refusal(500)
    connection.look_up("FR")
    site.go()
    assert (connection.problem, connection.country) == ("service_down", "FR")
    assert (connection.step, connection.banks) == ("idle", ())
    site.bank.answers["GET /aspsps"] = banks
    connection.look_up(connection.country)
    site.go()
    assert (connection.problem, len(connection.banks)) == (None, 2)


def test_a_wrong_address_can_be_pasted_again(site: _Site) -> None:
    finance, connection = site.open()
    site.ask(connection)
    connection.finish("https://localhost:8443/retour?state=autre&code=c0de")
    assert (connection.step, connection.problem) == ("waiting", BankProblem.WRONG_ADDRESS)
    connection.finish(site.back())
    site.go()
    assert finance.statement is not None and connection.problem is None


def test_a_person_who_says_no_to_the_bank_is_not_connected(site: _Site) -> None:
    finance, connection = site.open()
    site.ask(connection)
    connection.finish(site.back(error="access_denied"))
    assert (connection.step, connection.problem) == ("idle", BankProblem.DECLINED)
    # Cette page ne sert qu'une fois.
    connection.finish(site.back())
    site.go()
    assert (connection.links, finance.statement) == ((), None)
    assert "POST /sessions" not in site.bank.names()


def test_giving_up_throws_the_answer_away(site: _Site) -> None:
    _, connection = site.open()
    connection.set_allowed(True)
    connection.look_up("FR")
    connection.cancel()
    site.go()
    assert (connection.step, connection.banks) == ("idle", ())


def test_a_connection_nobody_would_know_is_closed(site: _Site) -> None:
    finance, connection = site.open()
    accepted = site.bank.answers["POST /sessions"]

    def switch_off(_request: httpx.Request) -> object:
        finance.set_enabled(False)
        return accepted

    site.ask(connection)
    site.bank.answers["POST /sessions"] = switch_off  # type: ignore[assignment]
    connection.finish(site.back())
    site.go()
    # Le module s'est éteint avant la réponse : personne ne saurait plus la fermer.
    assert site.bank.names()[-2:] == ["POST /sessions", _CLOSE_SESSION]
    finance.set_enabled(True)
    site.go()
    assert connection.links == ()


def test_a_connection_nobody_would_know_is_closed_later_if_need_be(site: _Site) -> None:
    finance, connection = site.open()
    accepted = site.bank.answers["POST /sessions"]

    def give_up(_request: httpx.Request) -> object:
        connection.cancel()
        return accepted

    site.ask(connection)
    site.bank.answers["POST /sessions"] = give_up  # type: ignore[assignment]
    site.bank.answers[_CLOSE_SESSION] = refusal(500)
    connection.finish(site.back())
    site.go()
    assert (connection.links, connection.problem) == ((), BankProblem.NOT_CLOSED)
    site.bank.asked.clear()
    _, connection = site.open()
    assert (site.bank.names(), connection.links) == ([_CLOSE_SESSION], ())


@pytest.mark.parametrize(
    "answer",
    [refusal(500), _raising(httpx.ReadTimeout("trop tard")), {"accounts": []}],
    ids=["en panne", "coupée", "sans numéro"],
)
def test_an_access_that_may_be_open_is_said_until_a_bank_connects(
    site: _Site, answer: object
) -> None:
    finance, connection = site.open()
    good = site.bank.answers["POST /sessions"]
    site.lose(connection, answer)
    assert (connection.links, connection.problem, connection.may_be_open) == ((), None, True)
    # Ni éteindre le module, ni retirer l'accord, ni abandonner un autre essai ne le ferme.
    finance.set_enabled(False)
    connection.set_allowed(False)
    site.go()
    assert finance.agreement is connection and connection.may_be_open
    finance.set_enabled(True)
    site.ask(connection)
    connection.cancel()
    assert connection.may_be_open
    site.bank.answers["POST /sessions"] = good
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    assert connection.links and not connection.may_be_open


@pytest.mark.parametrize(
    "answer",
    [
        refusal(400, "WRONG_REQUEST_PARAMETERS"),
        refusal(422, "PSU_HEADER_NOT_PROVIDED"),
        refusal(404),
    ],
    ids=["400", "422", "404"],
)
def test_a_connection_the_service_refuses_is_not_open(site: _Site, answer: httpx.Response) -> None:
    _, connection = site.open()
    site.lose(connection, answer)
    assert (connection.problem, connection.may_be_open) == (BankProblem.UNREADABLE, False)


def test_a_lost_access_and_a_bank_left_to_close_are_both_said(site: _Site) -> None:
    finance, connection = site.connect()
    site.lose(connection, refusal(500), "Épargne du Port")
    site.bank.answers[_CLOSE_SESSION] = refusal(500)
    connection.set_allowed(False)
    site.go()
    assert (connection.problem, connection.may_be_open) == (BankProblem.NOT_CLOSED, True)
    window = HomeWindow(finance=finance)
    window._navigate(SCREEN_CONSENTS)
    settle()
    for problem in ("maybe_open", "not_closed"):
        assert BANK_PROBLEM_TEXTS[problem] in shown_text(window)
    site.bank.answers[_CLOSE_SESSION] = {"message": "OK"}
    site.look(connection)
    assert (connection.problem, connection.may_be_open) == (None, True)


def test_disconnecting_the_bank_iris_knows_does_not_hide_the_lost_access(site: _Site) -> None:
    """Un renouvellement perdu, puis « Déconnecter » : seul l'ancien accès est fermé."""
    _, connection = site.connect()
    connection.renew(SESSION)
    site.go()
    site.bank.answers["POST /sessions"] = refusal(500)
    connection.finish(site.back())
    site.go()
    connection.disconnect_from(SESSION)
    site.go()
    assert site.bank.names()[-1] == _CLOSE_SESSION
    assert (connection.links, connection.problem, connection.may_be_open) == ((), None, True)


def test_an_unreadable_mark_does_not_lose_the_connection_just_opened(site: _Site) -> None:
    _, connection = site.open()
    answer = {"session_id": SESSION, "accounts": [account(mark="\ud800")], "access": {}}
    site.lose(connection, httpx.Response(200, content=json.dumps(answer).encode()))
    assert [bank.key for bank in connection.links] == [SESSION]
    assert (connection.problem, connection.may_be_open) == (None, False)


def test_an_access_that_may_be_open_is_said_even_once_given_up(site: _Site) -> None:
    _, connection = site.open()

    def give_up(_request: httpx.Request) -> object:
        connection.cancel()
        return refusal(500)

    site.lose(connection, give_up)
    assert (connection.step, connection.may_be_open) == ("idle", True)


def test_without_internet_nothing_may_be_open(site: _Site) -> None:
    _, connection = site.open()
    site.lose(connection, _raising(httpx.ConnectError("hors ligne")))
    assert (connection.problem, connection.may_be_open) == (BankProblem.UNREACHABLE, False)


def test_a_connection_given_up_in_time_is_never_opened(site: _Site) -> None:
    _, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    connection.cancel()
    site.go()
    assert (connection.step, connection.links) == ("idle", ())
    assert "POST /sessions" not in site.bank.names()


def test_a_page_nobody_comes_back_from_is_given_up(site: _Site) -> None:
    _, connection = site.connect()
    site.later(11.75)
    site.ask(connection, "Épargne du Port")
    address = site.back()
    site.bank.asked.clear()
    site.look(connection, hours=0.25)
    assert (connection.step, site.bank.asked) == ("waiting", [])
    # Une demi-heure après : l'autre banque n'attend plus, et la personne sait quoi faire.
    site.look(connection, hours=0.25)
    assert (connection.step, connection.problem) == ("idle", BankProblem.NOT_CONFIRMED)
    assert site.bank.names() == [_READ_SESSION, _LINES, _BALANCES]
    connection.finish(address)
    site.go()
    assert "POST /sessions" not in site.bank.names()


def test_a_connection_the_pc_cannot_keep_is_closed(site: _Site) -> None:
    _, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.desk.vault.is_answering = False
    site.go()
    assert (connection.links, connection.problem) == ((), BankProblem.NOT_SAVED)
    assert site.bank.names()[-1] == f"DELETE /sessions/{SESSION}"


def test_a_bank_without_any_account_says_why(site: _Site) -> None:
    site.bank.answers["POST /sessions"] = {"session_id": SESSION, "accounts": []}
    _, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    assert (connection.links, connection.problem) == ((), BankProblem.NOT_ACTIVE)


def test_renewing_replaces_the_old_connection(site: _Site) -> None:
    finance, connection = site.connect()
    new = SESSION.replace("1", "9")
    site.bank.answers["POST /sessions"] = {
        "session_id": new,
        # Le numéro du compte change à chaque connexion, pas son empreinte.
        "accounts": [account(_OTHER_UID)],
        "access": {"valid_until": "2027-12-20T09:00:00+00:00"},
    }
    fresh = booked("2026-12-29", "CARTE CAFE DU COIN", "-2.50")
    site.bank.answers[f"GET /accounts/{_OTHER_UID}/transactions"] = {
        "transactions": [fresh, *_MONTH]
    }
    site.bank.answers[f"GET /accounts/{_OTHER_UID}/balances"] = {"balances": []}
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    # Rien à vérifier : la suite s'ajoute comme à une lecture ordinaire.
    assert finance.statement is None and len(finance.accounts) == 1
    assert _labels(finance)[0] == "CARTE CAFE DU COIN" and len(_labels(finance)) == 4
    (bank,) = connection.links
    assert (bank.key, bank.until) == (new, date(2027, 12, 20))
    assert f"DELETE /sessions/{SESSION}" in site.bank.names()


def test_a_bank_that_asked_to_wait_still_waits_after_a_renewal(site: _Site) -> None:
    finance, connection = site.connect()
    twin = booked("2026-12-28", "VIREMENT RECU DE MON EMPLOYEUR", "1500.00")
    site.bank.answers[_LINES] = {"transactions": [twin]}
    site.look(connection)
    site.bank.answers[_LINES] = refusal(429, "ASPSP_RATE_LIMIT_EXCEEDED")
    site.look(connection)
    site.bank.answers["POST /sessions"] = {
        "session_id": _NEW_SESSION,
        "accounts": [account()],
        "access": {"valid_until": "2027-12-20T09:00:00+00:00"},
    }
    site.ask(connection)
    address = site.back()
    site.bank.asked.clear()
    connection.finish(address)
    site.go()
    # La nouvelle connexion est gardée, l'ancienne fermée, et rien n'est lu pour l'instant.
    assert site.bank.names() == ["POST /sessions", _CLOSE_SESSION]
    (bank,) = connection.links
    assert (bank.key, bank.until) == (_NEW_SESSION, date(2027, 12, 20))
    assert bank.next_read == datetime.fromtimestamp(site.now + 6 * _HOUR)
    # Ce qui attendait la personne attend toujours, et sa réponse est enregistrée.
    assert bank.to_check == 1
    connection.check(_NEW_SESSION)
    assert finance.save_statement([PartChoice(finance.accounts[0].key, "", "EUR", {})])
    assert connection.links[0].to_check == 0

    site.bank.answers[f"GET /sessions/{_NEW_SESSION}"] = _session(_MAIN)
    site.bank.answers[_LINES] = {"transactions": [_COFFEE]}
    site.look(connection, times=2, hours=6)
    assert (_labels(finance)[0], connection.links[0].problem) == ("CARTE CAFE DU COIN", "")


def test_a_renewal_offers_again_the_accounts_left_out_or_erased(site: _Site) -> None:
    site.add_savings()
    finance, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    _savings, main = keep_new(finance)
    assert finance.save_statement([PartChoice("", "", "EUR", {}), main])
    assert finance.remove_account(finance.accounts[0].key)
    site.look(connection)
    assert connection.links[0].new_accounts == 0

    answer = site.bank.answers["POST /sessions"]
    assert isinstance(answer, dict)
    site.bank.answers["POST /sessions"] = {**answer, "session_id": _NEW_SESSION}
    site.bank.answers[f"GET /sessions/{_NEW_SESSION}"] = _session(_SAVINGS, _MAIN)
    connection.renew(SESSION)
    site.go()
    connection.finish(site.back())
    site.go()
    # Les deux se rangent à nouveau, tout de suite, et rien n'y est encore gardé.
    assert connection.links[0].new_accounts == 2
    assert finance.statement is not None
    assert [part.was_left_out for part in finance.statement.parts] == [True, True]
    assert (list(finance.accounts), _labels(finance)) == ([], [])

    # Iris se ferme sans réponse : la question revient, telle quelle.
    finance, connection = site.open()
    site.look(connection)
    connection.check(_NEW_SESSION)
    assert finance.statement is not None
    assert [part.was_left_out for part in finance.statement.parts] == [True, True]
    _savings, main = keep_new(finance)
    assert finance.save_statement([PartChoice("", "", "EUR", {}), main])
    assert (len(finance.accounts), len(_labels(finance))) == (1, 3)
    site.bank.asked.clear()
    site.look(connection)
    assert (_OTHER_LINES in site.bank.names(), connection.links[0].new_accounts) == (False, 0)


def test_a_connected_bank_is_renewed_in_one_click(site: _Site) -> None:
    _, connection = site.connect()
    connection.renew("inconnue")
    assert connection.step == "idle"
    connection.renew(SESSION)
    assert (connection.step, connection.country) == ("asking", "FR")
    site.go()
    assert connection.step == "waiting" and len(site.opened) == 2
    names = site.bank.names()
    assert names[0] == "GET /aspsps" and names[-1] == "POST /auth"
    # Une connexion à la fois : la page ouverte attend toujours sa réponse.
    connection.renew(SESSION)
    assert connection.step == "waiting"


def test_a_bank_that_changed_its_name_is_chosen_again(site: _Site) -> None:
    _, connection = site.connect()
    site.bank.answers["GET /aspsps"] = {
        "aspsps": [{"name": "Banque Rebaptisée", "maximum_consent_validity": 15_552_000}]
    }
    connection.renew(SESSION)
    site.go()
    assert (connection.step, connection.banks) == ("idle", ("Banque Rebaptisée",))
    assert "POST /auth" not in site.bank.names()


# ─── Relire ───────────────────────────────────────────────────────────────────


def test_new_operations_arrive_alone(site: _Site) -> None:
    finance, connection = site.connect()
    connection.refresh_due()
    site.go()
    assert site.bank.asked == []
    site.later()
    fresh = booked("2026-12-29", "CARTE CAFE DU COIN", "-2.50")
    site.bank.answers[_LINES] = {"transactions": [fresh, *_MONTH]}
    site.bank.answers[_BALANCES] = {"balances": [balance("CLBD", "2892.30", "2026-12-29")]}
    before = site.desk.changes
    connection.refresh_due()
    site.go()
    assert (_labels(finance)[0], len(_labels(finance))) == ("CARTE CAFE DU COIN", 4)
    assert finance.balance == _D("2892.30")
    assert site.desk.changes > before and finance.statement is None
    # Dix jours relus, sans redemander le nom d'un compte connu.
    assert site.bank.asked == [
        (f"GET /sessions/{SESSION}", {}),
        (_LINES, {"date_from": "2026-12-19"}),
        (_BALANCES, {}),
    ]


def test_what_is_not_sure_waits_for_the_person(site: _Site) -> None:
    finance, connection = site.connect()
    site.later()
    twin = booked("2026-12-28", "VIREMENT RECU DE MON EMPLOYEUR", "1500.00")
    site.bank.answers[_LINES] = {"transactions": [twin]}
    connection.refresh(SESSION)
    site.go()
    (bank,) = connection.links
    assert (bank.to_check, bank.new_accounts, finance.statement) == (1, 0, None)
    # Iris redémarre avant la réponse : la question revient, sans attendre douze heures.
    finance, connection = site.open()
    assert connection.links[0].to_check == 0
    connection.refresh_due()
    site.go()
    assert connection.links[0].to_check == 1
    connection.check(SESSION)
    assert finance.statement is not None
    assert finance.usual_account(0) == finance.accounts[0].key
    assert finance.compare(0, finance.accounts[0].key) == ("maybe",)
    assert finance.save_statement([PartChoice(finance.accounts[0].key, "", "EUR", {})])
    assert (connection.links[0].to_check, len(finance.operations())) == (0, 3)
    connection.check(SESSION)
    assert finance.statement is None
    site.later()
    connection.refresh_due()
    site.go()
    assert (connection.links[0].to_check, len(finance.operations())) == (0, 3)


def test_a_question_that_comes_during_the_answer_still_waits(site: _Site) -> None:
    finance, connection = site.connect()
    first = booked("2026-12-28", "VIREMENT RECU DE MON EMPLOYEUR", "1500.00")
    second = booked("2026-12-27", "MARCHE DU PORT", "5.20", credit_debit_indicator=None)
    site.bank.answers[_LINES] = {"transactions": [first]}
    site.look(connection)
    assert connection.links[0].to_check == 1
    # Une lecture est partie juste avant que la personne ouvre la question.
    site.bank.answers[_LINES] = {"transactions": [first, second]}
    connection.refresh(SESSION)
    connection.check(SESSION)
    site.go()
    assert finance.statement is not None and len(finance.statement.parts[0].operations) == 1
    assert finance.save_statement([PartChoice(finance.accounts[0].key, "", "EUR", {})])
    assert connection.links[0].to_check == 1
    connection.check(SESSION)
    assert [line.label for line in finance.statement.parts[0].operations] == ["MARCHE DU PORT"]


@pytest.mark.parametrize("missing", ["booking_date", "transaction_amount"])
def test_a_line_that_cannot_be_kept_is_shown_once_even_after_a_restart(
    site: _Site, missing: str
) -> None:
    finance, connection = site.connect()
    toll = {**booked("2026-12-28", "PEAGE", "-7.00", entry_reference="r-1"), missing: None}
    site.bank.answers[_LINES] = {"transactions": [toll, *_MONTH]}
    site.look(connection)
    assert connection.links[0].to_check == 1
    connection.check(SESSION)
    assert finance.save_statement([PartChoice(finance.accounts[0].key, "", "EUR", {})])

    finance, connection = site.open()
    assert len(finance.operations()) == 3
    site.look(connection)
    (bank,) = connection.links
    assert (bank.to_check, bank.problem) == (0, "")
    assert bank.read_at == datetime.fromtimestamp(site.now)


def test_a_question_the_bank_takes_back_is_no_longer_asked(site: _Site) -> None:
    _, connection = site.connect()
    twin = booked("2026-12-28", "VIREMENT RECU DE MON EMPLOYEUR", "1500.00")
    site.bank.answers[_LINES] = {"transactions": [twin]}
    site.look(connection)
    assert connection.links[0].to_check == 1
    site.bank.answers[_LINES] = {"transactions": _MONTH}
    site.look(connection)
    assert connection.links[0].to_check == 0


def test_the_same_month_read_twice_gives_the_same_operations(tmp_path: Path) -> None:
    """Critère du plan : mêmes opérations que le relevé, et aucun doublon par-dessus."""
    site = _Site(tmp_path)
    finance, _ = site.connect()
    by_bank = [(line.day, line.label, line.amount) for line in finance.operations()]
    site.desk.give(finance, _SAME_MONTH)
    key = finance.accounts[0].key
    assert finance.usual_account(0) == key
    assert finance.compare(0, key) == ("saved", "saved", "saved")
    assert finance.save_statement(keep_new(finance, key))
    assert (finance.last_saved, len(finance.operations())) == (0, 3)

    alone = Desk(tmp_path / "ailleurs")
    alone.folder.mkdir()
    other = alone.open()
    alone.give(other, _SAME_MONTH)
    other.save_statement(keep_new(other))
    assert [(line.day, line.label, line.amount) for line in other.operations()] == by_bank
    assert other.balance == finance.balance


def test_a_bank_is_never_asked_too_often(site: _Site) -> None:
    _, connection = site.connect()
    for _ in range(3):
        connection.refresh(SESSION)
        site.go()
    asked = len(site.bank.asked)
    connection.refresh(SESSION)
    site.go()
    assert len(site.bank.asked) == asked
    assert connection.links[0].next_read == datetime.fromtimestamp(NOW + 24 * _HOUR)


@pytest.mark.parametrize(
    ("asked", "answer"),
    [
        (_READ_SESSION, refusal(503)),
        (_LINES, refusal(500)),
        (_LINES, _raising(httpx.ReadTimeout("trop lent"))),
        (_BALANCES, _raising(httpx.ReadTimeout("trop lent"))),
        # Internet coupé au milieu : la banque a déjà compté les opérations demandées.
        (_BALANCES, _raising(httpx.ConnectError("pas de réseau"))),
    ],
    ids=["connexion", "panne", "lent", "solde", "coupure"],
)
def test_a_service_that_fails_all_day_is_only_asked_twice(
    site: _Site, asked: str, answer: object
) -> None:
    _, connection = site.connect()
    site.bank.answers[asked] = answer  # type: ignore[assignment]
    site.look(connection, times=48, hours=0.5)
    assert site.bank.names().count(_READ_SESSION) == 2


def test_a_reading_is_counted_before_it_is_asked(site: _Site) -> None:
    _, connection = site.connect()
    site.later()
    noted: list[int] = []

    def stop_dead(_request: httpx.Request) -> dict[str, object]:
        # Le PC s'éteint d'un coup : voilà ce que le lancement suivant retrouve.
        noted.extend(site.open()[0].ledger.links[0].reads)
        return {"transactions": _MONTH}

    site.bank.answers[_LINES] = stop_dead  # type: ignore[assignment]
    connection.refresh(SESSION)
    site.go()
    assert noted == [NOW, site.now]


def test_nothing_is_asked_while_the_pc_cannot_save(site: _Site) -> None:
    finance, connection = site.connect()
    site.desk.vault.is_answering = False
    site.look(connection, times=48, hours=0.5)
    before = site.desk.changes
    connection.refresh(SESSION)
    site.go()
    assert (site.bank.asked, connection.links[0].problem) == ([], BankProblem.NOT_SAVED)
    assert site.desk.changes > before
    # Dès que le PC enregistre à nouveau, la banque est relue.
    site.desk.vault.is_answering = True
    site.bank.answers[_LINES] = {"transactions": [_COFFEE, *_MONTH]}
    site.look(connection, hours=0.5)
    assert (_labels(finance)[0], connection.links[0].problem) == ("CARTE CAFE DU COIN", "")


def test_a_reading_the_pc_cannot_save_is_counted_too(site: _Site) -> None:
    _, connection = site.connect()

    def fill_the_disk(_request: httpx.Request) -> dict[str, object]:
        site.desk.vault.is_answering = False
        return {"transactions": [_COFFEE, *_MONTH]}

    site.bank.answers[_LINES] = fill_the_disk  # type: ignore[assignment]
    site.look(connection)
    assert connection.links[0].problem == BankProblem.NOT_SAVED
    # Même si Iris redémarre aussitôt.
    site.desk.vault.is_answering = True
    finance, connection = site.open()
    assert finance.ledger.links[0].reads == (NOW, site.now)
    # Ce qu'elle avait donné n'est pas perdu.
    site.bank.answers[_LINES] = {"transactions": [_COFFEE, *_MONTH]}
    site.look(connection, hours=0.5)
    assert _labels(finance)[0] == "CARTE CAFE DU COIN"


@pytest.mark.parametrize("gesture", ["éteindre", "annuler", "déconnecter"])
def test_a_reading_given_up_asks_nothing_more_and_is_counted(site: _Site, gesture: str) -> None:
    site.add_savings()
    finance, connection = site.connect()
    site.later()

    def give_up(_request: httpx.Request) -> dict[str, object]:
        if gesture == "éteindre":
            finance.set_enabled(False)
        elif gesture == "annuler":
            connection.cancel()
        else:
            connection.disconnect_from(SESSION)
        return {"transactions": [_COFFEE], "continuation_key": "suite"}

    site.bank.answers[_LINES] = give_up  # type: ignore[assignment]
    connection.refresh(SESSION)
    site.go()
    closed = [_CLOSE_SESSION] if gesture == "déconnecter" else []
    assert site.bank.names() == [_READ_SESSION, _LINES, *closed]
    finance.set_enabled(True)
    site.go()
    assert _labels(finance)[0] == "VIR SALAIRE DECEMBRE"
    reads = [link.reads for link in finance.ledger.links]
    assert reads == ([] if closed else [(int(NOW), int(site.now))])


@pytest.mark.parametrize("asked", [_READ_SESSION, _LINES])
@pytest.mark.parametrize(
    ("answer", "problem", "wait"),
    [
        (refusal(429, "ASPSP_RATE_LIMIT_EXCEEDED"), BankProblem.TOO_MANY, 6),
        (refusal(400, "ASPSP_ERROR"), BankProblem.BANK_DOWN, 4),
        (refusal(401, "EXPIRED_SESSION"), BankProblem.EXPIRED, 0),
        (httpx.Response(200, text="<html>Wi-Fi de l'hôtel</html>"), BankProblem.UNREADABLE, 0),
    ],
)
def test_a_reading_that_fails_says_why(
    site: _Site, asked: str, answer: httpx.Response, problem: BankProblem, wait: int
) -> None:
    finance, connection = site.connect()
    site.later()
    site.bank.answers[asked] = answer
    connection.refresh_due()
    site.go()
    (bank,) = connection.links
    assert (bank.problem, connection.problem, len(finance.operations())) == (problem, None, 3)
    expected = datetime.fromtimestamp(site.now + wait * _HOUR) if wait else None
    assert (bank.next_read, bank.read_at) == (expected, datetime.fromtimestamp(NOW))


def test_no_internet_costs_nothing_and_never_loops(site: _Site) -> None:
    finance, connection = site.connect()
    site.bank.answers[_READ_SESSION] = _raising(httpx.ConnectError("pas de réseau"))
    site.look(connection)
    assert connection.links[0].problem == BankProblem.UNREACHABLE
    assert (len(site.bank.asked), finance.ledger.links[0].reads) == (1, (NOW,))
    # Une demi-heure après, il est revenu.
    site.bank.answers[_READ_SESSION] = _session(_MAIN)
    site.look(connection, hours=0.5)
    assert connection.links[0].problem == ""


def test_a_question_comes_back_with_the_internet(site: _Site) -> None:
    _, connection = site.connect()
    twin = booked("2026-12-28", "VIREMENT RECU DE MON EMPLOYEUR", "1500.00")
    site.bank.answers[_LINES] = {"transactions": [twin]}
    site.look(connection)
    # Iris redémarre sans Internet : la question revient dès qu'il est là, pas douze heures après.
    _, connection = site.open()
    site.bank.answers[_READ_SESSION] = _raising(httpx.ConnectError("pas de réseau"))
    site.look(connection, hours=0.5)
    assert connection.links[0].to_check == 0
    site.bank.answers[_READ_SESSION] = _session(_MAIN)
    site.look(connection, hours=0.5)
    assert connection.links[0].to_check == 1


@pytest.mark.parametrize("failure", [refusal(400, "ASPSP_ERROR"), refusal(500)])
def test_an_account_that_never_answers_never_stops_the_others(
    site: _Site, failure: httpx.Response
) -> None:
    site.add_savings()
    site.bank.answers[_OTHER_LINES] = failure
    finance, connection = site.connect()
    assert connection.links[0].problem == BankProblem.SILENT_ACCOUNT
    site.bank.answers[_LINES] = {"transactions": [_COFFEE, *_MONTH]}
    site.look(connection)
    (bank,) = connection.links
    # Le compte courant avance seul, et la banque n'est pas laissée de côté pour autant.
    assert (_LINES, {"date_from": "2026-12-19"}) in site.bank.asked
    assert (_labels(finance)[0], bank.to_check, bank.new_accounts) == ("CARTE CAFE DU COIN", 0, 0)
    assert (bank.problem, bank.next_read) == (BankProblem.SILENT_ACCOUNT, None)

    # Le livret répond enfin : ses opérations d'avant ne sont pas perdues.
    old = booked("2026-03-01", "VIR EPARGNE", "200.00")
    site.bank.answers[_OTHER_LINES] = {"transactions": [old]}
    site.look(connection)
    assert (connection.links[0].new_accounts, connection.links[0].problem) == (1, "")
    connection.check(SESSION)
    assert finance.statement is not None
    (part,) = finance.statement.parts
    assert (part.name, [line.label for line in part.operations]) == ("Livret", ["VIR EPARGNE"])


def test_a_limit_reached_halfway_keeps_what_was_read(site: _Site) -> None:
    site.add_savings()
    finance, connection = site.connect()
    site.bank.answers[_LINES] = {"transactions": [_COFFEE, *_MONTH]}
    site.bank.answers[_OTHER_LINES] = refusal(429, "ASPSP_RATE_LIMIT_EXCEEDED")
    site.look(connection)
    (bank,) = connection.links
    assert (_labels(finance)[0], bank.problem) == ("CARTE CAFE DU COIN", BankProblem.TOO_MANY)
    assert bank.next_read == datetime.fromtimestamp(site.now + 6 * _HOUR)


def test_two_banks_are_read_one_after_the_other(site: _Site) -> None:
    finance, connection = site.connect()
    site.add_bank(connection)
    assert finance.save_statement(keep_new(finance, name="Livret"))
    site.look(connection)
    second = f"GET /sessions/{_NEW_SESSION}"
    assert site.bank.names() == [
        *(_READ_SESSION, _LINES, _BALANCES),
        *(second, _OTHER_LINES, _OTHER_BALANCES),
    ]
    # Le compte de l'une ne manque pas à l'autre.
    assert [bank.problem for bank in connection.links] == ["", ""]


def test_a_bank_that_gives_no_account_keeps_what_was_never_filed(site: _Site) -> None:
    finance, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    finance.forget_file()
    site.bank.answers[_READ_SESSION] = _session()
    site.look(connection)
    (bank,) = connection.links
    assert (bank.new_accounts, bank.problem) == (1, BankProblem.MISSING_ACCOUNT)


def test_a_bank_that_gives_no_account_for_a_month_loses_nothing(site: _Site) -> None:
    finance, connection = site.connect()
    site.bank.answers[_READ_SESSION] = _session()
    site.look(connection, times=60)
    (bank,) = connection.links
    assert (bank.problem, bank.next_read) == (BankProblem.MISSING_ACCOUNT, None)
    assert bank.read_at == datetime.fromtimestamp(NOW)
    site.bank.answers[_READ_SESSION] = _session(_MAIN)
    late = booked("2027-01-08", "PRLV ASSURANCE", "-80.00")
    site.bank.answers[_LINES] = {"transactions": [late]}
    site.look(connection)
    assert (_LINES, {"date_from": "2026-12-19"}) in site.bank.asked
    assert (_labels(finance)[0], connection.links[0].problem) == ("PRLV ASSURANCE", "")


def test_an_account_missing_for_weeks_is_said_then_caught_up(site: _Site) -> None:
    site.add_savings()
    finance, connection = site.connect()
    site.bank.answers[_READ_SESSION] = _session(_MAIN)
    site.bank.answers[_LINES] = {"transactions": [_COFFEE, *_MONTH]}
    site.look(connection, times=42)
    (bank,) = connection.links
    assert (bank.problem, bank.next_read) == (BankProblem.MISSING_ACCOUNT, None)
    assert bank.read_at == datetime.fromtimestamp(site.now)
    # Le compte courant n'a pas attendu.
    assert _labels(finance)[0] == "CARTE CAFE DU COIN"
    # Iris redémarre avant que le livret revienne.
    finance, connection = site.open()
    site.bank.answers[_READ_SESSION] = _session(_MAIN, _SAVINGS)
    late = booked("2027-01-05", "VIR EPARGNE JANVIER", "50.00")
    site.bank.answers[_OTHER_LINES] = {"transactions": [late]}
    site.look(connection)
    assert (_labels(finance)[0], connection.links[0].problem) == ("VIR EPARGNE JANVIER", "")


def test_two_currencies_under_one_number_never_hide_each_other(site: _Site) -> None:
    """La banque en fait deux comptes : le silence de l'un passait pour celui de l'autre."""
    site.add_twin("USD")
    finance, connection = site.connect()
    assert [(known.name, known.currency) for known in finance.accounts] == [
        ("Compte courant", "USD"),
        ("Compte courant", "EUR"),
    ]
    site.bank.answers[_OTHER_LINES] = {"transactions": [_HOTEL]}
    # Iris est resté fermé trois semaines.
    site.look(connection, hours=21 * 24)
    last = finance.ledger.operations[-1]
    assert (last.label, connection.links[0].problem) == ("HOTEL BROADWAY", "")


def test_a_currency_missing_for_weeks_is_said_then_caught_up(site: _Site) -> None:
    site.add_twin("USD")
    finance, connection = site.connect()
    both, site.bank.answers[_READ_SESSION] = site.bank.answers[_READ_SESSION], _session(_MAIN)
    site.look(connection, times=42)
    assert connection.links[0].problem == BankProblem.MISSING_ACCOUNT
    site.bank.answers |= {_READ_SESSION: both, _OTHER_LINES: {"transactions": [_HOTEL]}}
    site.look(connection)
    last = finance.ledger.operations[-1]
    assert (last.label, connection.links[0].problem) == ("HOTEL BROADWAY", "")


def test_a_currency_where_nothing_moves_is_not_missing(site: _Site) -> None:
    """La banque ne dit rien de ce compte-là : ni solde, ni opération."""
    site.add_twin("USD")
    finance, connection = site.connect()
    site.bank.answers[_OTHER_BALANCES] = {"balances": []}
    site.look(connection, times=2)
    assert connection.links[0].problem == ""
    days = [account.bank_day for account in finance.ledger.accounts]
    assert days == [date(2026, 12, 30)] * 2
    # Si l'autre ne répond pas, ou n'est pas donné, rien ne dit lequel des deux est vide.
    alone: list[tuple[str, dict[str, object] | httpx.Response, BankProblem]] = [
        (_LINES, refusal(500), BankProblem.SILENT_ACCOUNT),
        (_READ_SESSION, _session((_OTHER_UID, "empreinte")), BankProblem.MISSING_ACCOUNT),
    ]
    for asked, answer, problem in alone:
        site.bank.answers[asked] = answer
        site.look(connection, times=2)
        assert connection.links[0].problem == problem
        assert [account.bank_day for account in finance.ledger.accounts] == days


def test_a_twin_silent_for_weeks_is_caught_up(site: _Site) -> None:
    """Deux comptes du même numéro et de la même devise : Iris n'en suit qu'un."""
    site.add_twin("EUR")
    finance, connection = site.connect()
    site.bank.answers[_OTHER_LINES] = refusal(500)
    site.look(connection, times=42)
    assert connection.links[0].problem == BankProblem.SILENT_ACCOUNT
    site.bank.answers[_OTHER_LINES] = {"transactions": [_COFFEE]}
    site.look(connection)
    assert (_labels(finance)[0], connection.links[0].problem) == ("CARTE CAFE DU COIN", "")


@pytest.mark.parametrize("is_left_out", [True, False], ids=["laissés de côté", "suivis"])
def test_dollars_that_never_answer_never_stop_the_euros(site: _Site, is_left_out: bool) -> None:
    """Un compte en dollars a le même numéro. Fermé depuis, la banque l'annonce toujours."""
    site.add_twin("USD")
    finance, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    dollars, euros = keep_new(finance)
    dollars = PartChoice("", "" if is_left_out else "Dollars", "USD", {})
    assert finance.save_statement([dollars, euros])
    site.bank.answers[_OTHER_LINES] = refusal(500)

    def known_until() -> date | None:
        site.look(connection, times=2)
        (day,) = (known.bank_day for known in finance.ledger.accounts if known.currency == "EUR")
        return day

    assert known_until() == date(2026, 12, 30)
    # L'accord renouvelé repropose les comptes laissés de côté, sauf s'ils ne répondent pas.
    answer = site.bank.answers["POST /sessions"]
    assert isinstance(answer, dict)
    site.bank.answers["POST /sessions"] = {**answer, "session_id": _NEW_SESSION}
    site.bank.answers[f"GET /sessions/{_NEW_SESSION}"] = site.bank.answers[_READ_SESSION]
    connection.renew(SESSION)
    site.go()
    connection.finish(site.back())
    site.go()
    assert known_until() == date(2026, 12, 31)


@pytest.mark.parametrize("is_left_out", [True, False], ids=["laissée de côté", "nouvelle"])
def test_a_card_is_never_taken_for_the_account_it_debits(site: _Site, is_left_out: bool) -> None:
    """Le compte courant manque un jour dans la réponse de la banque, et sa carte y est."""
    nothing = {"balances": [balance("CLBD", "0.00", "2026-12-28")]}
    if is_left_out:
        site.add_card()
    # Leurs soldes sont les mêmes, mais ils sont nuls.
    site.bank.answers[_BALANCES] = nothing
    finance, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    *cards, main = keep_new(finance)
    assert finance.save_statement([PartChoice("", "", "EUR", {}) for _ in cards] + [main])
    site.add_card()
    paid = booked("2026-12-29", "RESTAURANT DU PORT", "-31.00")
    site.bank.answers |= {
        _READ_SESSION: _session(_CARD),
        _OTHER_LINES: {"transactions": [paid]},
        _OTHER_BALANCES: nothing,
    }
    site.look(connection)
    (bank,) = connection.links
    assert (bank.problem, bank.new_accounts) == (BankProblem.MISSING_ACCOUNT, not is_left_out)
    assert (len(finance.accounts), len(finance.operations())) == (1, 3)
    # Le compte courant revient, et reprend où il en était.
    site.bank.answers |= {
        _READ_SESSION: _session(_CARD, _MAIN),
        _LINES: {"transactions": [_COFFEE, *_MONTH]},
    }
    site.look(connection)
    (bank,) = connection.links
    assert (_labels(finance)[0], len(finance.operations())) == ("CARTE CAFE DU COIN", 4)
    assert (bank.problem, bank.new_accounts, bank.to_check) == ("", not is_left_out, 0)


def test_accounts_are_still_followed_when_their_marks_change(site: _Site) -> None:
    site.add_savings()
    finance, connection = site.connect()
    # Rien ne bouge sur le livret : seul son solde le fait reconnaître.
    site.bank.answers |= {
        _READ_SESSION: _session(_RENAMED, _RENAMED_SAVINGS),
        _LINES: {"transactions": [_COFFEE, *_MONTH]},
    }
    site.look(connection)
    # Les anciennes ne sont plus données : les nouvelles suffisent.
    site.bank.answers[_READ_SESSION] = _session(_RENAMED[:2], _RENAMED_SAVINGS[:2])
    site.look(connection)
    (bank,) = connection.links
    assert (bank.problem, bank.new_accounts, bank.to_check) == ("", 0, 0)
    assert (len(finance.accounts), len(finance.operations())) == (2, 4)


def test_a_silent_account_of_the_same_number_makes_nothing_look_withdrawn(site: _Site) -> None:
    """La banque donne deux fois ce compte, et chacun n'a qu'une partie des opérations."""
    site.add_twin("EUR")
    site.bank.answers[_OTHER_LINES] = {"transactions": [_COFFEE]}
    finance, connection = site.connect()
    assert len(finance.operations()) == 4
    site.bank.answers[_OTHER_LINES] = refusal(500)
    site.look(connection)
    assert (connection.links[0].problem, connection.links[0].to_check) == ("silent_account", 0)
    # Le deuxième répond, sans le café : la banque l'a retiré.
    site.bank.answers[_OTHER_LINES] = {"transactions": []}
    site.look(connection)
    assert (connection.links[0].problem, connection.links[0].to_check) == ("", 1)


def test_a_missing_account_never_hides_what_the_bank_withdraws_elsewhere(site: _Site) -> None:
    site.add_savings()
    site.bank.answers[_LINES] = {"transactions": [_COFFEE, *_MONTH]}
    finance, connection = site.connect()
    site.bank.answers |= {_READ_SESSION: _session(_MAIN), _LINES: {"transactions": _MONTH}}
    site.look(connection)
    (bank,) = connection.links
    assert (bank.problem, bank.to_check) == (BankProblem.MISSING_ACCOUNT, 1)
    connection.check(SESSION)
    assert finance.statement is not None
    (part,) = finance.statement.parts
    known = finance.compare(0, finance.ledger.accounts[-1].key)
    assert [
        line.label for line, answer in zip(part.operations, known, strict=True) if answer == "gone"
    ] == ["CARTE CAFE DU COIN"]


def test_an_account_the_bank_gives_twice_counts_once(site: _Site) -> None:
    site.add_twin("EUR")
    site.bank.answers[_OTHER_LINES] = {"transactions": [_COFFEE, *_MONTH[1:]]}
    finance, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    assert finance.statement is not None
    (part,) = finance.statement.parts
    # Deux soldes différents : aucun n'est sûr.
    assert (len(part.operations), part.closing) == (4, None)
    assert finance.save_statement(keep_new(finance))
    site.look(connection)
    assert (len(finance.operations()), len(finance.accounts)) == (4, 1)


@pytest.mark.parametrize("known", [_MAIN, _RENAMED], ids=["même empreinte", "empreinte changée"])
def test_leaving_out_the_dollars_keeps_the_euros(site: _Site, known: tuple[str, ...]) -> None:
    site.bank.answers[_BALANCES] = {
        "balances": [
            balance("CLBD", "2894.80", "2026-12-28"),
            balance("CLBD", "0.00", "2026-12-28", "USD"),
        ]
    }
    finance, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    euros, _dollars = keep_new(finance)
    assert finance.save_statement([euros, PartChoice("", "", "USD", {})])
    # Ce choix est retenu au lancement suivant.
    finance, connection = site.open()
    site.bank.answers[_READ_SESSION] = _session(known)
    site.bank.answers[_LINES] = {"transactions": [_COFFEE, *_MONTH]}
    site.look(connection)
    assert (_labels(finance)[0], len(finance.accounts)) == ("CARTE CAFE DU COIN", 1)
    assert connection.links[0].new_accounts == 0


def test_an_account_left_out_is_no_longer_read(site: _Site) -> None:
    site.add_savings()
    finance, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    _savings, main = keep_new(finance)
    assert finance.save_statement([PartChoice("", "", "EUR", {}), main])
    site.bank.asked.clear()
    site.look(connection)
    assert site.bank.names() == [_READ_SESSION, _LINES, _BALANCES]
    assert connection.links[0].problem == ""


def test_a_bank_whose_only_account_was_erased_has_nothing_to_say(site: _Site) -> None:
    finance, connection = site.connect()
    assert finance.remove_account(finance.accounts[0].key)
    site.look(connection)
    (bank,) = connection.links
    assert site.bank.names() == [_READ_SESSION]
    assert (bank.new_accounts, bank.to_check, bank.problem) == (0, 0, "")


def test_the_history_given_only_once_waits_for_the_person(site: _Site) -> None:
    old = booked("2024-03-02", "VIR TRES ANCIEN", "10.00")
    site.bank.answers[_LINES] = {"transactions": [*_MONTH, old]}
    finance, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    # Elle répondra plus tard, et la banque ne donne alors plus que les derniers mois.
    finance.forget_file()
    site.bank.answers[_LINES] = {"transactions": [_COFFEE, *_MONTH]}
    site.look(connection)
    connection.check(SESSION)
    assert finance.statement is not None
    (part,) = finance.statement.parts
    assert part.operations[0].label == "VIR TRES ANCIEN" and len(part.operations) == 5


def test_days_too_old_for_the_bank_are_said(site: _Site) -> None:
    finance, connection = site.connect()
    site.later(24 * 120)
    site.bank.answers[_LINES] = _only_recent  # type: ignore[assignment]
    connection.refresh(SESSION)
    site.go()
    (bank,) = connection.links
    assert (bank.problem, bank.to_check, len(finance.operations())) == (BankProblem.PERIOD, 0, 3)
    # La fois suivante repart d'aujourd'hui : inutile d'insister.
    assert bank.read_at == datetime.fromtimestamp(site.now)


@pytest.mark.parametrize(
    ("asked", "answer"),
    [
        (_OTHER_LINES, {"transactions": []}),
        (_OTHER_LINES, refusal(400, "ASPSP_ERROR")),
        (_READ_SESSION, _session(_MAIN)),
    ],
    ids=["bien lu", "muet", "absent"],
)
def test_days_too_old_are_said_whatever_the_other_account_does(
    site: _Site, asked: str, answer: object
) -> None:
    """C'est la seule raison où la personne a quelque chose à faire."""
    site.add_savings()
    _, connection = site.connect()
    site.bank.answers[_LINES] = _only_recent  # type: ignore[assignment]
    site.bank.answers[asked] = answer  # type: ignore[assignment]
    site.look(connection, hours=24 * 120)
    assert connection.links[0].problem == BankProblem.PERIOD


def test_a_bank_that_refuses_every_period_is_asked_once(site: _Site) -> None:
    site.bank.answers[_LINES] = refusal(422, "WRONG_TRANSACTIONS_PERIOD")
    _, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    assert connection.links[0].problem == BankProblem.PERIOD
    assert site.bank.names().count(_LINES) == 1


def test_a_question_in_dollars_sends_iris_back_for_the_dollars(site: _Site) -> None:
    site.bank.answers[_BALANCES] = {
        "balances": [balance("CLBD", "9.00", "2026-12-28", code) for code in ("EUR", "USD")]
    }
    finance, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    assert finance.save_statement(keep_new(finance))
    money = {"currency": "USD", "amount": "9.00"}
    coffee = booked("2026-12-29", "COFFEE", "9", transaction_amount=money)
    coffee["credit_debit_indicator"] = None
    site.bank.answers[_LINES] = {"transactions": [coffee]}
    site.look(connection, times=60)
    site.bank.asked.clear()
    site.look(connection)
    # Les euros sont connus jusqu'à ce matin, mais la question date d'un mois.
    assert (_LINES, {"date_from": "2026-12-19"}) in site.bank.asked


def test_a_currency_never_read_yet_asks_for_everything(site: _Site) -> None:
    site.bank.answers[_BALANCES] = {
        "balances": [balance("CLBD", "9.00", "2026-12-28", code) for code in ("EUR", "USD")]
    }
    finance, connection = site.connect()
    euros, dollars = finance.ledger.accounts
    assert euros.bank_day == dollars.bank_day == date(2026, 12, 29)
    accounts = (euros, replace(dollars, bank_day=None))
    _, connection = site.open(replace(finance.ledger, accounts=accounts))
    site.look(connection)
    # Les euros n'en ont pas besoin, mais c'est la même demande pour les deux.
    assert (_LINES, {"strategy": "longest"}) in site.bank.asked


def test_nothing_is_read_while_a_statement_is_being_checked(site: _Site) -> None:
    finance, connection = site.connect()
    site.desk.give(finance, _SAME_MONTH)
    shown = finance.statement
    site.later()
    connection.refresh_due()
    site.go()
    assert (site.bank.asked, finance.statement) == ([], shown)
    finance.forget_file()
    connection.refresh_due()
    site.go()
    assert len(site.bank.asked) == 3


@pytest.mark.parametrize("is_withdrawn", [True, False])
def test_leaving_a_bank_closes_what_was_being_checked(site: _Site, is_withdrawn: bool) -> None:
    """Plus rien ne pourrait s'y ranger : « Ton PC a refusé » ne dirait pas pourquoi."""
    finance, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    assert finance.statement is not None and finance.statement.session == SESSION
    if is_withdrawn:
        connection.set_allowed(False)
    else:
        connection.disconnect_from(SESSION)
    assert finance.statement is None


def test_leaving_a_bank_keeps_the_file_being_checked(site: _Site) -> None:
    finance, connection = site.connect()
    site.desk.give(finance, _SAME_MONTH)
    shown = finance.statement
    connection.set_allowed(False)
    site.go()
    assert shown is not None and finance.statement is shown


def test_a_new_bank_never_takes_the_place_of_a_statement_being_checked(site: _Site) -> None:
    finance, connection = site.open()
    site.ask(connection)
    connection.finish(site.back())
    site.desk.give(finance, _SAME_MONTH)
    assert finance.statement is not None and finance.statement.session == ""
    assert connection.links[0].new_accounts == 1


@pytest.mark.parametrize("fresh", [[], [booked("2026-12-29", "CARTE CAFE DU COIN", "-2.50")]])
def test_a_statement_is_not_undone_once_the_bank_has_spoken(
    site: _Site, fresh: list[dict[str, object]]
) -> None:
    finance, connection = site.connect()
    before = finance.ledger.accounts
    older = _SAME_MONTH.replace("/12/2026", "/11/2026")
    site.desk.give(finance, older)
    finance.save_statement(keep_new(finance, finance.accounts[0].key))
    assert finance.last_saved == 3
    site.bank.answers[_LINES] = {"transactions": [*fresh, *_MONTH]}
    site.look(connection, times=2)
    # Tant qu'elle n'a rien donné de nouveau, l'annulation reste possible.
    assert (finance.last_saved, finance.undo_statement()) == ((0, False) if fresh else (3, True))
    assert (len(finance.operations()), finance.balance) == (7 if fresh else 3, _D("2894.80"))
    # Les jours qu'elle a relus depuis ne sont alors plus connus : elle les redonnera.
    assert (finance.ledger.accounts == before) is not bool(fresh)


# ─── Se déconnecter ───────────────────────────────────────────────────────────


def test_disconnecting_closes_the_door_and_keeps_the_accounts(site: _Site) -> None:
    finance, connection = site.connect()
    connection.disconnect_from(SESSION)
    site.go()
    assert site.bank.names() == [f"DELETE /sessions/{SESSION}"]
    assert (connection.links, connection.problem) == ((), None)
    assert (len(finance.accounts), len(finance.operations())) == (1, 3)


def test_a_disconnection_the_pc_cannot_save_can_be_asked_again(site: _Site) -> None:
    _, connection = site.connect()
    site.desk.vault.is_answering = False
    connection.disconnect_from(SESSION)
    site.go()
    assert (len(connection.links), connection.problem) == (1, BankProblem.NOT_SAVED)
    assert site.bank.asked == []
    site.desk.vault.is_answering = True
    connection.disconnect_from(SESSION)
    site.go()
    assert (connection.links, connection.problem) == ((), None)


def test_disconnecting_a_bank_never_stops_the_reading_of_another(site: _Site) -> None:
    finance, connection = site.connect()
    site.add_bank(connection)
    finance.forget_file()
    assert len(connection.links) == 2

    def disconnect_the_other(_request: httpx.Request) -> dict[str, object]:
        connection.disconnect_from(_NEW_SESSION)
        return {"transactions": [_COFFEE, *_MONTH]}

    site.later()
    site.bank.answers[_LINES] = disconnect_the_other  # type: ignore[assignment]
    connection.refresh(SESSION)
    site.go()
    assert [bank.key for bank in connection.links] == [SESSION]
    assert _labels(finance)[0] == "CARTE CAFE DU COIN"


def test_taking_back_the_agreement_closes_everything(site: _Site) -> None:
    finance, connection = site.connect()
    connection.set_allowed(False)
    site.go()
    # Fermer reste permis : c'est ce qui coupe l'accès.
    assert site.bank.names() == [f"DELETE /sessions/{SESSION}"]
    assert (connection.links, connection.is_allowed, len(finance.operations())) == ((), False, 3)
    site.later()
    connection.refresh_due()
    site.go()
    assert len(site.bank.asked) == 1


def test_taking_back_the_agreement_closes_the_banks_with_the_module_off(site: _Site) -> None:
    finance, connection = site.connect()
    finance.set_enabled(False)
    connection.set_allowed(False)
    site.go()
    assert (site.bank.names(), connection.problem) == ([_CLOSE_SESSION], None)
    # Le livre s'est ouvert le temps de les fermer, et rien n'en reste en mémoire.
    assert (finance.status, finance.accounts) == (ModuleStatus.PAUSED, ())
    finance.set_enabled(True)
    site.go()
    assert (connection.links, len(finance.operations())) == ((), 3)
    assert site.bank.names() == [_CLOSE_SESSION]


def test_the_agreement_can_be_taken_back_after_a_start_with_the_module_off(site: _Site) -> None:
    finance, _ = site.connect()
    finance.set_enabled(False)
    finance = site.desk.open()
    assert finance.agreement is not None and finance.agreement.is_allowed
    assert (site.bank.asked, finance.accounts) == ([], ())
    finance.agreement.set_allowed(False)
    site.go()
    assert site.bank.names() == [_CLOSE_SESSION]
    assert (site.desk.file.load().links, finance.accounts) == ((), ())
    # La ligne ne disparaît pas sous la main de la personne.
    assert finance.agreement is not None and not finance.agreement.is_allowed


@pytest.mark.parametrize("is_on", [True, False], ids=["allumé", "éteint"])
def test_an_agreement_taken_back_while_the_vault_is_shut_waits_for_it(
    site: _Site, is_on: bool
) -> None:
    finance, _ = site.connect()
    finance.set_enabled(is_on)
    site.desk.vault.is_answering = False
    finance = site.desk.open()
    agreement = finance.agreement
    assert agreement is not None
    agreement.set_allowed(False)
    site.go()
    # Le retrait est retenu tout de suite, et la personne sait que la suite attend.
    assert not site.consents.is_granted(ConsentFeature.BANK_CONNECTION)
    assert (site.bank.asked, agreement.problem) == ([], BankProblem.NOT_CLOSED)
    assert finance._retry.isActive()
    site.desk.vault.is_answering = True
    finance._retry.timeout.emit()
    site.go()
    assert (site.bank.names(), agreement.problem) == ([_CLOSE_SESSION], None)
    assert (site.desk.file.load().links, len(finance.accounts)) == ((), int(is_on))


def test_an_agreement_given_again_too_soon_does_not_keep_the_old_banks(site: _Site) -> None:
    finance, connection = site.connect()
    finance.set_enabled(False)
    connection.set_allowed(False)
    connection.set_allowed(True)
    site.go()
    assert (site.bank.names(), site.desk.file.load().links) == ([_CLOSE_SESSION], ())


@pytest.mark.parametrize("is_on", [True, False], ids=["allumé", "éteint"])
def test_an_agreement_revoked_by_the_script_closes_the_banks_at_the_next_start(
    site: _Site,
    is_on: bool,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    finance, _ = site.connect()
    finance.set_enabled(is_on)
    monkeypatch.setattr(grant_consent, "SqliteConsentRepository", lambda: site.kept_consents)
    monkeypatch.setattr(sys, "argv", ["grant_consent.py", "bank_connection", "--revoke"])
    grant_consent.main()
    assert "Iris déconnectera tes banques" in capsys.readouterr().out
    assert site.bank.asked == []
    finance = site.desk.open()
    assert site.bank.names() == [_CLOSE_SESSION]
    assert (site.desk.file.load().links, len(finance.accounts)) == ((), int(is_on))


def test_taking_back_the_agreement_closes_the_banks_even_if_the_pc_cannot_save(
    site: _Site,
) -> None:
    finance, connection = site.connect()
    site.desk.vault.is_answering = False
    connection.set_allowed(False)
    site.go()
    assert (site.bank.names(), connection.problem) == ([_CLOSE_SESSION], BankProblem.NOT_CLOSED)
    # Fermée chez le service, mais encore dans le livre : Iris recommence jusqu'à l'y effacer.
    site.desk.vault.is_answering = True
    site.bank.answers[_CLOSE_SESSION] = refusal(404, "SESSION_DOES_NOT_EXIST")
    site.look(connection, hours=0.5)
    assert (connection.links, connection.problem) == ((), None)
    assert site.desk.file.load() == finance.ledger


@pytest.mark.parametrize("answer", _NO_CONFIRMATION, ids=["panne", "surprise", "coupure"])
def test_a_bank_the_service_did_not_close_is_closed_later(site: _Site, answer: object) -> None:
    _, connection = site.connect()
    site.bank.answers[_CLOSE_SESSION] = answer  # type: ignore[assignment]
    connection.disconnect_from(SESSION)
    site.go()
    assert (connection.links, connection.problem) == ((), BankProblem.NOT_CLOSED)
    # Jamais relue, mais encore à fermer : avec les relectures, puis au lancement suivant.
    site.look(connection)
    assert site.bank.names() == [_CLOSE_SESSION] * 2
    _, connection = site.open()
    assert site.bank.names() == [_CLOSE_SESSION] * 3
    assert (connection.links, connection.problem) == ((), BankProblem.NOT_CLOSED)
    site.bank.answers[_CLOSE_SESSION] = {"message": "OK"}
    site.look(connection, times=3, hours=0.5)
    assert (len(site.bank.asked), connection.problem) == (4, None)


def test_a_bank_that_stays_open_is_closed_later_with_the_module_off(site: _Site) -> None:
    finance, connection = site.connect()
    site.bank.answers[_CLOSE_SESSION] = refusal(500)
    connection.set_allowed(False)
    site.go()
    finance.set_enabled(False)
    assert (finance.accounts, connection.problem) == ((), BankProblem.NOT_CLOSED)
    finance._retry.timeout.emit()
    site.go()
    assert (len(site.bank.asked), finance.accounts) == (2, ())
    finance = site.desk.open()
    assert (len(site.bank.asked), finance.status) == (3, ModuleStatus.PAUSED)
    site.bank.answers[_CLOSE_SESSION] = {"message": "OK"}
    finance._retry.timeout.emit()
    site.go()
    assert (len(site.bank.asked), site.desk.file.load().to_close) == (4, ())
    assert not finance._retry.isActive()


def test_an_agreement_can_be_taken_back_without_the_key(site: _Site) -> None:
    site.connect()
    site.has_key = False
    finance = site.desk.open()
    agreement = finance.agreement
    # Sans clé, rien ne se voit, sauf l'accord déjà donné.
    assert finance.connection is None and agreement is not None
    agreement.set_allowed(False)
    site.go()
    assert (site.bank.asked, agreement.problem) == ([], BankProblem.NO_KEY)
    assert finance.agreement is agreement
    assert site.desk.open().agreement is None
    # La clé revenue, la banque se ferme, même si l'accord a été redonné entre-temps.
    site.has_key = True
    site.consents.set_consent(ConsentFeature.BANK_CONNECTION, granted=True)
    _, connection = site.open()
    assert (site.bank.names(), connection.links) == ([_CLOSE_SESSION], ())
    assert connection.problem is None


@pytest.mark.parametrize(
    ("has_key", "problem"), [(True, "not_closed"), (False, "no_key")], ids=["panne", "sans clé"]
)
def test_the_consents_page_follows_the_disconnection_to_its_end(
    site: _Site, has_key: bool, problem: str
) -> None:
    """La vraie page, module éteint : c'est là que la personne retire son accord."""
    finance, _ = site.connect()
    finance.set_enabled(False)
    site.has_key = has_key
    site.bank.answers[_CLOSE_SESSION] = refusal(500)
    finance = site.desk.open()
    window = HomeWindow(finance=finance)
    window._navigate(SCREEN_CONSENTS)
    finance.changed.connect(window.schedule_refresh)
    settle()
    switches = [found for found in window.findChildren(ToggleSwitch) if found.isVisibleTo(window)]
    assert BANK_TITLE in shown_text(window) and switches[-1].isChecked()
    switches[-1].toggled.emit(False)
    site.go()
    settle()
    assert BANK_TITLE in shown_text(window) and BANK_PROBLEM_TEXTS[problem] in shown_text(window)
    if has_key:
        assert finance.agreement is not None
        site.bank.answers[_CLOSE_SESSION] = {"message": "OK"}
        finance.agreement.refresh_due()
        site.go()
        settle()
        assert BANK_PROBLEM_TEXTS[problem] not in shown_text(window)
        assert (site.bank.names(), finance.accounts) == ([_CLOSE_SESSION] * 2, ())


def test_erasing_everything_without_the_key_still_closes_the_banks_later(site: _Site) -> None:
    site.connect()
    site.has_key = False
    finance = site.desk.open()
    assert finance.erase_all()
    assert (finance.accounts, finance.ledger.links) == ((), ())
    assert finance.agreement is not None and finance.agreement.problem == BankProblem.NO_KEY
    # Sans clé, la carte du module n'existe pas : la page des accords le dit, l'accord encore donné.
    window = HomeWindow(finance=finance)
    window._navigate(SCREEN_CONSENTS)
    settle()
    assert finance.agreement.is_allowed
    assert BANK_PROBLEM_TEXTS["no_key"] in shown_text(window)
    # La clé revient pendant qu'Iris tourne : il la relit en rallumant le module.
    site.has_key = True
    finance.set_enabled(False)
    finance.set_enabled(True)
    site.go()
    assert (site.bank.names(), finance.ledger) == ([_CLOSE_SESSION], Ledger())
    assert finance.connection is not None and finance.connection.problem is None


def test_quitting_right_after_disconnecting_loses_nothing(site: _Site) -> None:
    _, connection = site.connect()
    connection.disconnect_from(SESSION)
    site.desk.later.works.clear()
    assert site.bank.asked == []
    _, connection = site.open()
    assert (site.bank.names(), connection.links) == ([_CLOSE_SESSION], ())
    site.open()
    assert len(site.bank.asked) == 1


def test_a_bank_is_no_longer_closed_once_its_agreement_is_over(site: _Site) -> None:
    _, connection = site.connect()
    site.bank.answers[_CLOSE_SESSION] = refusal(500)
    connection.disconnect_from(SESSION)
    site.go()
    site.look(connection, hours=24 * 181)
    assert (len(site.bank.asked), connection.problem) == (2, None)
    site.look(connection, times=3)
    assert len(site.bank.asked) == 2


def test_a_bank_whose_agreement_seems_over_is_closed_all_the_same(site: _Site) -> None:
    """Sans date donnée par la banque, la fin de l'accord n'est qu'une supposition."""
    opened = {"session_id": SESSION, "accounts": [account()]}
    site.bank.answers["POST /sessions"] = opened
    _, connection = site.connect()
    site.later(hours=48)
    connection.disconnect_from(SESSION)
    site.go()
    assert site.bank.names() == [_CLOSE_SESSION]


def test_switching_off_while_a_bank_is_closing_forgets_nothing(site: _Site) -> None:
    finance, connection = site.connect()
    connection.set_allowed(False)
    finance.set_enabled(False)
    site.go()
    assert (site.bank.names(), connection.problem) == ([_CLOSE_SESSION], None)
    assert (site.desk.file.load().to_close, finance.accounts) == ((), ())


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        ({"message": "OK"}, None),
        (refusal(404, "SESSION_DOES_NOT_EXIST"), None),
        (refusal(500), BankProblem.NOT_CLOSED),
    ],
)
def test_erasing_everything_closes_the_banks_too(
    site: _Site, answer: object, problem: BankProblem | None
) -> None:
    finance, connection = site.connect()
    site.bank.answers[f"DELETE /sessions/{SESSION}"] = answer  # type: ignore[assignment]
    assert finance.erase_all()
    # Effacé tout de suite sur ce PC, avant même la réponse du service.
    assert (finance.accounts, connection.links, site.bank.asked) == ((), (), [])
    site.go()
    assert site.bank.names() == [f"DELETE /sessions/{SESSION}"]
    assert connection.problem == problem


def test_quitting_right_after_erasing_everything_still_closes_the_banks(site: _Site) -> None:
    finance, _ = site.connect()
    assert finance.erase_all()
    site.desk.later.works.clear()
    finance, _ = site.open()
    assert (site.bank.names(), finance.ledger) == ([_CLOSE_SESSION], Ledger())


def test_erasing_everything_during_a_reading_leaves_nothing(site: _Site) -> None:
    finance, connection = site.connect()

    def erase(_request: httpx.Request) -> dict[str, object]:
        assert finance.erase_all()
        return {"transactions": _MONTH}

    site.later()
    site.bank.answers[_LINES] = erase  # type: ignore[assignment]
    connection.refresh(SESSION)
    site.go()
    assert site.bank.names() == [_READ_SESSION, _LINES, _CLOSE_SESSION]
    finance, connection = site.open()
    assert (finance.accounts, finance.ledger.links) == ((), ())


def test_a_module_that_is_off_asks_nothing(site: _Site) -> None:
    finance, connection = site.connect()
    site.later()
    finance.set_enabled(False)
    connection.refresh_due()
    connection.refresh(SESSION)
    site.go()
    assert site.bank.asked == []
    finance.set_enabled(True)
    site.go()
    assert finance.connection is connection
    connection.refresh_due()
    site.go()
    assert len(site.bank.asked) == 3


# ─── Repartir de zéro ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("cause", ["coffre muet", "fichier abîmé"])
def test_starting_over_brings_the_connection_back_without_a_restart(
    site: _Site, cause: str
) -> None:
    site.connect()
    if cause == "coffre muet":
        site.desk.vault.is_answering = False
    else:
        (site.desk.folder / "finance" / "mes-comptes.bin").write_bytes(b"abime")
    finance = site.desk.open()
    assert finance.state == "locked"
    assert finance.start_over()
    site.go()
    if cause == "coffre muet":
        assert (finance.state, finance.connection) == ("empty", None)
        assert finance._retry.isActive()
        site.desk.vault.is_answering = True
        finance._retry.timeout.emit()
        site.go()
    connection = finance.connection
    assert finance.state == "empty" and connection is not None
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    assert finance.save_statement(keep_new(finance))
    site.bank.asked.clear()
    # Et elle relit d'elle-même, comme après un démarrage.
    site.look(connection)
    assert len(site.bank.asked) == 3


@pytest.mark.parametrize("is_back", [True, False], ids=["livre ouvert", "coffre muet"])
def test_an_answer_that_comes_after_starting_over_changes_nothing(
    site: _Site, is_back: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    site.connect()
    site.desk.vault.is_answering = False
    finance = site.desk.open()
    old = Ledger((MAIN,), (operation(date(2026, 12, 20), "LOYER", "-600"),))

    def load(_file: LedgerFile) -> Ledger:
        # La personne clique pendant que le coffre répond.
        assert finance.start_over()
        if is_back:
            return old
        raise LockedFile("clé absente du trousseau")

    monkeypatch.setattr(LedgerFile, "load", load)
    finance._retry.timeout.emit()
    site.desk.later.works.pop(0)()
    assert (finance.state, finance.status, finance.accounts) == ("empty", ModuleStatus.RUNNING, ())


# ─── Rien ne fuit ─────────────────────────────────────────────────────────────


def test_a_surprise_never_writes_the_answer_in_the_log(
    site: _Site, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _, connection = site.connect()
    site.later()

    def fail(*_: object) -> None:
        raise ArithmeticError("impossible : BOULANGERIE DU PORT 5,20")

    monkeypatch.setattr(EnableBanking, "read", fail)
    with caplog.at_level(logging.DEBUG):
        connection.refresh(SESSION)
        site.go()
    assert connection.links[0].problem == BankProblem.UNREADABLE
    # `httpx` note chaque adresse : `main.py` le fait taire pour toute l'application.
    ours = " ".join(line.getMessage() for line in caplog.records if line.name != "httpx")
    assert "ArithmeticError" in ours
    assert "BOULANGERIE" not in ours and SESSION not in ours


def test_only_what_the_bank_needs_is_sent(site: _Site) -> None:
    secret = operation(date(2026, 12, 20), "LOYER TRES SECRET", "-612.34")
    finance, connection = site.open(Ledger((), (), ()))
    site.desk.give(finance, _SAME_MONTH.replace("LOYER RESIDENCE DES PINS", secret.label))
    finance.save_statement(keep_new(finance, name="Mon compte secret"))
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    sent = " ".join(f"{name} {content}" for name, content in site.bank.asked)
    for private in ("SECRET", "secret", "612", "1394", "EUR"):
        assert private not in sent


def _wait(is_done: Callable[[], bool]) -> None:
    app = QCoreApplication.instance()
    assert app is not None
    for _ in range(500):
        app.processEvents()
        if is_done():
            return
        app.thread().msleep(10)
    raise AssertionError("trop long")


def test_the_real_threads_answer_on_the_window_thread(tmp_path: Path) -> None:
    site = _Site(tmp_path)
    finance = FinanceTracker(site.desk.settings, site.desk.file, access=site.desk.access)
    finance.start()
    _wait(lambda: finance.connection is not None)
    connection = finance.connection
    assert connection is not None
    connection.set_allowed(True)
    connection.look_up("FR")
    _wait(lambda: connection.step == "idle")
    connection.connect_to("Banque Imaginaire")
    _wait(lambda: connection.step == "waiting")
    connection.finish(site.back())
    _wait(lambda: finance.statement is not None)
    assert finance.save_statement(keep_new(finance))
    assert len(finance.operations()) == 3
