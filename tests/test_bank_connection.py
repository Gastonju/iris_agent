"""La connexion directe, de l'accord de la personne à ses comptes, contre un faux service."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode

import httpx
import pytest
from PySide6.QtCore import QCoreApplication

from modules.finance_tracker.bank_connection import BankAccess, BankConnection
from modules.finance_tracker.entities.bank_link import BankProblem
from modules.finance_tracker.entities.ledger import Ledger
from modules.finance_tracker.finance_tracker import FinanceTracker
from shared.bookkeeping import PartChoice
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.use_cases.manage_consent import ConsentManager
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
from tests._finance import operation
from tests._finance_desk import Desk, keep_new

pytestmark = pytest.mark.usefixtures("qt_app")

_D = Decimal
_HOUR = 3600
_OTHER_UID = "17cc67f4-45d6-494b-adac-09b5cbc7e2b6"
_LINES = f"GET /accounts/{UID}/transactions"
_BALANCES = f"GET /accounts/{UID}/balances"
_MONTH = [
    booked("2026-12-28", "VIR SALAIRE DECEMBRE", "1500.00"),
    booked("2026-12-14", "CARTE 13/12 BOULANGERIE DU PORT", "-5.20"),
    booked("2026-12-05", "PRLV LOYER RESIDENCE DES PINS", "-600.00"),
]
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
        self.consents = ConsentManager(SqliteConsentRepository(folder / "accords.db"))
        client = self.bank.client()
        access = BankAccess(
            bank_key, self.consents, lambda: client, self.opened.append, lambda: self.now
        )
        self.desk = Desk(folder, access)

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

    def connect(self) -> tuple[FinanceTracker, BankConnection]:
        """Une banque connectée, dont la personne a gardé toutes les opérations."""
        finance, connection = self.open()
        self.ask(connection)
        connection.finish(self.back())
        self.go()
        assert finance.save_statement(keep_new(finance))
        self.bank.asked.clear()
        return finance, connection

    def later(self, hours: int = 12) -> None:
        self.now += hours * _HOUR


@pytest.fixture
def site(tmp_path: Path) -> _Site:
    return _Site(tmp_path)


def _labels(finance: FinanceTracker) -> list[str]:
    return [line.label for line in finance.operations()]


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
    site.ask(connection)
    connection.finish(site.back())
    # Le module s'éteint avant la réponse : personne ne saurait plus la fermer.
    finance.set_enabled(False)
    site.go()
    assert site.bank.names()[-2:] == ["POST /sessions", f"DELETE /sessions/{SESSION}"]
    finance.set_enabled(True)
    site.go()
    assert connection.links == ()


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
    site.later()
    connection.refresh_due()
    site.go()
    assert (connection.links[0].to_check, len(finance.operations())) == (0, 3)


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
    ("answer", "problem", "wait"),
    [
        (refusal(429, "ASPSP_RATE_LIMIT_EXCEEDED"), BankProblem.TOO_MANY, 6),
        (refusal(400, "ASPSP_ERROR"), BankProblem.BANK_DOWN, 4),
        (refusal(401, "EXPIRED_SESSION"), BankProblem.EXPIRED, 0),
        (httpx.Response(200, text="<html>Wi-Fi de l'hôtel</html>"), BankProblem.UNREADABLE, 0),
    ],
)
def test_a_reading_that_fails_says_why(
    site: _Site, answer: httpx.Response, problem: BankProblem, wait: int
) -> None:
    finance, connection = site.connect()
    site.later()
    site.bank.answers[f"GET /sessions/{SESSION}"] = answer
    connection.refresh_due()
    site.go()
    (bank,) = connection.links
    assert (bank.problem, connection.problem, len(finance.operations())) == (problem, None, 3)
    expected = datetime.fromtimestamp(site.now + wait * _HOUR) if wait else None
    assert (bank.next_read, bank.read_at) == (expected, datetime.fromtimestamp(NOW))


def test_no_internet_costs_nothing_and_never_loops(site: _Site) -> None:
    def no_network(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("pas de réseau")

    _, connection = site.connect()
    site.later()
    site.bank.answers[f"GET /sessions/{SESSION}"] = no_network
    connection.refresh_due()
    site.go()
    assert connection.links[0].problem == BankProblem.UNREACHABLE
    assert (len(site.bank.asked), connection.links[0].next_read) == (1, None)


def test_an_account_that_fails_never_hides_the_others(site: _Site) -> None:
    finance, connection = site.open()
    second = account(_OTHER_UID, "autre empreinte", product="Livret", account_id={})
    site.bank.answers["POST /sessions"] = {
        "session_id": SESSION,
        "accounts": [second, account()],
        "access": {"valid_until": "2027-06-27T09:00:00+00:00"},
    }
    site.bank.answers[f"GET /accounts/{_OTHER_UID}/transactions"] = refusal(400, "ASPSP_ERROR")
    site.ask(connection)
    connection.finish(site.back())
    site.go()
    assert finance.statement is not None
    assert [part.name for part in finance.statement.parts] == ["Compte courant 4567"]
    assert connection.links[0].problem == BankProblem.BANK_DOWN
    finance.save_statement(keep_new(finance))

    # Le livret répond enfin : ses opérations d'avant ne sont pas perdues.
    old = booked("2026-03-01", "VIR EPARGNE", "200.00")
    site.bank.answers[f"GET /accounts/{_OTHER_UID}/transactions"] = {"transactions": [old]}
    site.bank.answers[f"GET /accounts/{_OTHER_UID}/balances"] = {"balances": []}
    site.bank.answers[f"GET /accounts/{_OTHER_UID}/details"] = second
    site.bank.answers[f"GET /sessions/{SESSION}"] = {
        "status": "AUTHORIZED",
        "accounts_data": [
            {"uid": UID, "identification_hash": "empreinte"},
            {"uid": _OTHER_UID, "identification_hash": "autre empreinte"},
        ],
        "access": {"valid_until": "2027-06-27T09:00:00+00:00"},
    }
    site.later()
    connection.refresh(SESSION)
    site.go()
    assert (connection.links[0].new_accounts, connection.links[0].problem) == (1, "")
    connection.check(SESSION)
    assert finance.statement is not None
    (part,) = finance.statement.parts
    assert (part.name, [line.label for line in part.operations]) == ("Livret", ["VIR EPARGNE"])


def test_days_too_old_for_the_bank_are_said(site: _Site) -> None:
    def only_recent(request: httpx.Request) -> object:
        if "date_from" in request.url.params:
            return refusal(422, "WRONG_TRANSACTIONS_PERIOD")
        return {"transactions": _MONTH}

    finance, connection = site.connect()
    site.later(24 * 120)
    site.bank.answers[_LINES] = only_recent  # type: ignore[assignment]
    connection.refresh(SESSION)
    site.go()
    (bank,) = connection.links
    assert (bank.problem, bank.to_check, len(finance.operations())) == (BankProblem.PERIOD, 0, 3)
    # La fois suivante repart d'aujourd'hui : inutile d'insister.
    assert bank.read_at == datetime.fromtimestamp(site.now)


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


@pytest.mark.parametrize("fresh", [[], [booked("2026-12-29", "CARTE CAFE DU COIN", "-2.50")]])
def test_a_statement_is_not_undone_once_the_bank_has_spoken(
    site: _Site, fresh: list[dict[str, object]]
) -> None:
    finance, connection = site.connect()
    older = _SAME_MONTH.replace("/12/2026", "/11/2026")
    site.desk.give(finance, older)
    finance.save_statement(keep_new(finance, finance.accounts[0].key))
    assert finance.last_saved == 3
    site.bank.answers[_LINES] = {"transactions": [*fresh, *_MONTH]}
    connection.refresh(SESSION)
    site.go()
    # Tant qu'elle n'a rien donné de nouveau, l'annulation reste possible.
    assert (finance.last_saved, finance.undo_statement()) == ((0, False) if fresh else (3, True))
    assert (len(finance.operations()), finance.balance) == (7 if fresh else 3, _D("2894.80"))


# ─── Se déconnecter ───────────────────────────────────────────────────────────


def test_disconnecting_closes_the_door_and_keeps_the_accounts(site: _Site) -> None:
    finance, connection = site.connect()
    connection.disconnect_from(SESSION)
    site.go()
    assert site.bank.names() == [f"DELETE /sessions/{SESSION}"]
    assert (connection.links, connection.problem) == ((), None)
    assert (len(finance.accounts), len(finance.operations())) == (1, 3)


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


# ─── Rien ne fuit ─────────────────────────────────────────────────────────────


def test_a_surprise_never_writes_the_answer_in_the_log(
    site: _Site, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _, connection = site.connect()
    site.later()

    def fail(*_: object) -> None:
        raise ArithmeticError("impossible : BOULANGERIE DU PORT 5,20")

    monkeypatch.setattr(connection._service, "read", fail)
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
