"""Tests de la clé et des demandes faites à la banque. Aucun réseau : voir `_fake_bank.py`."""

from __future__ import annotations

import logging
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from modules.finance_tracker.adapters import bank_key
from modules.finance_tracker.adapters.bank_key import (
    forget_key,
    load_key,
    read_key,
    save_key,
)
from modules.finance_tracker.adapters.enable_banking import (
    Bank,
    BankAccount,
    EnableBanking,
    network,
    read_return,
)
from modules.finance_tracker.entities.bank_link import BankError, BankProblem
from modules.finance_tracker.entities.bank_statement import LineDoubt, StatementPart
from scripts import import_bank_key
from tests._fake_bank import (
    APPLICATION,
    NOW,
    RETURN_ADDRESS,
    SESSION,
    UID,
    FakeBank,
    account,
    balance,
    booked,
    pem,
    refusal,
)
from tests._fake_bank import bank_key as key_of_the_person

ACCOUNT = BankAccount(UID, ("empreinte",), "Compte courant 4567")
LINES, BALANCES = f"GET /accounts/{UID}/transactions", f"GET /accounts/{UID}/balances"


@pytest.fixture
def server() -> FakeBank:
    return FakeBank()


@pytest.fixture
def api(server: FakeBank) -> EnableBanking:
    client = server.client()
    return EnableBanking(key_of_the_person(), lambda: True, lambda: client, lambda: NOW)


def _only(parts: tuple[StatementPart, ...]) -> StatementPart:
    (part,) = parts
    return part


# ─── La clé ───────────────────────────────────────────────────────────────────


def test_the_key_is_kept_in_the_keyring_and_never_written_in_an_error() -> None:
    assert load_key() is None
    assert save_key(APPLICATION, pem())
    found = load_key()
    assert found is not None and found.application == APPLICATION
    assert APPLICATION not in repr(found) and "RSA" not in repr(found)
    # La même clé, dans l'autre écriture.
    other = found.private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    assert read_key(APPLICATION, other.decode()).application == APPLICATION
    forget_key()
    assert load_key() is None


def test_a_wrong_key_is_refused_without_being_repeated(monkeypatch: pytest.MonkeyPatch) -> None:
    protected = key_of_the_person().private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.BestAvailableEncryption(b"mot"),
    )
    other_kind = ec.generate_private_key(ec.SECP384R1()).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    # Trop courte exprès : c'est elle qui doit être refusée.
    # nosemgrep: insufficient-rsa-key-size
    weak = rsa.generate_private_key(public_exponent=65537, key_size=1024)  # noqa: S505
    short = weak.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    wrong = [("cle", pem()), (APPLICATION, "n'importe quoi"), (APPLICATION, "")]
    wrong += [(APPLICATION, text.decode()) for text in (protected, other_kind, short)]
    for application, text in wrong:
        with pytest.raises(ValueError) as refused:
            save_key(application, text)
        assert "PRIVATE" not in str(refused.value) and application not in str(refused.value)
    assert load_key() is None
    # Un secret abîmé dans le trousseau : comme sans clé.
    monkeypatch.setattr(bank_key, "get_long_secret", lambda _name: "abîmé")
    assert load_key() is None


def test_the_script_keeps_the_key_of_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / f"{APPLICATION}.pem"
    file.write_text(pem(), encoding="ascii")
    monkeypatch.setattr(sys, "argv", ["import_bank_key.py", str(file)])
    import_bank_key.main()
    found = load_key()
    assert found is not None and found.application == APPLICATION
    told = capsys.readouterr().out
    assert "PRIVATE" not in told and APPLICATION not in told

    monkeypatch.setattr(sys, "argv", ["import_bank_key.py", "--forget"])
    import_bank_key.main()
    assert load_key() is None

    renamed = file.rename(tmp_path / "ma-cle.pem")
    large = tmp_path / f"{APPLICATION}.pem"
    large.write_text("a" * 30_000, encoding="ascii")
    for wrong in (renamed, large, tmp_path / "absent.pem"):
        assert import_bank_key.import_key(wrong)
        monkeypatch.setattr(sys, "argv", ["import_bank_key.py", str(wrong)])
        with pytest.raises(SystemExit):
            import_bank_key.main()
    assert load_key() is None


# ─── Se connecter ─────────────────────────────────────────────────────────────


def test_from_the_bank_to_its_accounts(api: EnableBanking, server: FakeBank) -> None:
    assert [bank.name for bank in api.banks("FR")] == ["Banque Imaginaire", "Épargne du Port"]
    bank = api.banks("FR")[1]
    assert bank == Bank("Épargne du Port", "FR", timedelta(days=90))
    address = api.return_address()
    assert address == RETURN_ADDRESS
    assert api.authorize(bank, address, "hasard", "fr") == "https://auth.exemple.fr/depart"
    code = read_return(f" {RETURN_ADDRESS}?state=hasard&code=c-1\n", "hasard")
    session = api.open_session(code)
    assert (session.key, session.until) == (SESSION, date(2027, 6, 27))
    (found,) = session.accounts
    # Le nom de la personne n'est pas celui du compte, et l'empreinte n'est pas gardée telle quelle.
    assert (found.uid, found.name) == (UID, "Compte courant 4567")
    assert len(found.ids) == 1 and len(found.ids[0]) == 64
    assert api.session(SESSION).accounts[0].ids == found.ids
    assert api.name_of(found) == found.name
    api.close_session(SESSION)

    assert server.asked[3] == (
        "POST /auth",
        {
            # Quatre-vingt-dix jours, moins une heure.
            "access": {
                "valid_until": "2027-03-29T09:00:00+00:00",
                "balances": True,
                "transactions": True,
            },
            "aspsp": {"name": "Épargne du Port", "country": "FR"},
            "state": "hasard",
            "redirect_url": RETURN_ADDRESS,
            "psu_type": "personal",
            "language": "fr",
        },
    )
    assert server.asked[4] == ("POST /sessions", {"code": "c-1"})
    assert server.names()[-1] == f"DELETE /sessions/{SESSION}"


@pytest.mark.parametrize(
    ("address", "problem"),
    [
        ("", BankProblem.WRONG_ADDRESS),
        ("https://[", BankProblem.WRONG_ADDRESS),
        (f"{RETURN_ADDRESS}?code=c-1", BankProblem.WRONG_ADDRESS),
        (f"{RETURN_ADDRESS}?state=autre&code=c-1", BankProblem.WRONG_ADDRESS),
        (f"{RETURN_ADDRESS}?state=hasard", BankProblem.WRONG_ADDRESS),
        (f"{RETURN_ADDRESS}?state=hasard&error=access_denied", BankProblem.DECLINED),
        (f"{RETURN_ADDRESS}?state=hasard&error=access_denied&code=c", BankProblem.DECLINED),
    ],
)
def test_another_address_is_refused(address: str, problem: BankProblem) -> None:
    with pytest.raises(BankError) as refused:
        read_return(address, "hasard")
    assert refused.value.problem is problem


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        ({"active": False, "redirect_urls": [RETURN_ADDRESS]}, BankProblem.NOT_ACTIVE),
        ({"active": True, "redirect_urls": []}, BankProblem.RETURN_ADDRESS),
        ({"active": True, "redirect_urls": "https://exemple.fr"}, BankProblem.RETURN_ADDRESS),
    ],
)
def test_an_application_not_ready(
    api: EnableBanking, server: FakeBank, answer: dict[str, object], problem: BankProblem
) -> None:
    server.answers["GET /application"] = answer
    with pytest.raises(BankError) as refused:
        api.return_address()
    assert refused.value.problem is problem


def test_a_page_that_is_not_safe_is_never_opened(api: EnableBanking, server: FakeBank) -> None:
    bank = Bank("Banque Imaginaire", "FR", timedelta(days=180))
    for url in ("http://auth.exemple.fr", "file:///C:/Windows", None, 12):
        server.answers["POST /auth"] = {"url": url}
        with pytest.raises(BankError) as refused:
            api.authorize(bank, RETURN_ADDRESS, "hasard", "fr")
        assert refused.value.problem is BankProblem.UNREADABLE


def test_accounts_that_cannot_be_read_are_left_out(api: EnableBanking, server: FakeBank) -> None:
    blocked, odd = account(uid=None), account(uid="../../autre")  # type: ignore[arg-type]
    unknown = account(identification_hash=None, identification_hashes=None)
    renewed = account(identification_hashes=["ancienne", "empreinte"], details=None, product=None)
    server.answers["POST /sessions"] = {
        "session_id": SESSION,
        "accounts": [blocked, odd, unknown, "?", renewed],
    }
    session = api.open_session("c")
    (found,) = session.accounts
    assert (found.name, len(found.ids)) == ("4567", 2)
    # Sans date de fin, la personne est prévenue tout de suite.
    assert session.until == date(2026, 12, 29)


# ─── Lire ─────────────────────────────────────────────────────────────────────


def test_every_page_is_read_even_after_an_empty_one(api: EnableBanking, server: FakeBank) -> None:
    pages = {
        None: {"transactions": [booked("2026-12-28", "CAFE", "-2.50")], "continuation_key": "a"},
        "a": {"transactions": [], "continuation_key": "b"},
        "b": {"transactions": [booked("2026-12-01", "LOYER", "-600")], "continuation_key": None},
    }
    server.answers[LINES] = lambda request: pages[request.url.params.get("continuation_key")]
    part = _only(api.read(ACCOUNT, None))
    assert [(line.day, line.label, line.amount) for line in part.operations] == [
        (date(2026, 12, 1), "LOYER", Decimal("-600")),
        (date(2026, 12, 28), "CAFE", Decimal("-2.50")),
    ]
    asked = [sent for name, sent in server.asked if name == LINES]
    assert asked == [
        {"strategy": "longest"},
        {"strategy": "longest", "continuation_key": "a"},
        {"strategy": "longest", "continuation_key": "b"},
    ]
    server.asked.clear()
    pages["b"]["continuation_key"] = "b"
    with pytest.raises(BankError) as refused:
        api.read(ACCOUNT, date(2026, 12, 18))
    assert refused.value.problem is BankProblem.UNREADABLE
    assert server.asked[0] == (LINES, {"date_from": "2026-12-18"})


def test_the_sign_the_day_and_the_label(api: EnableBanking, server: FakeBank) -> None:
    server.answers[LINES] = {
        "transactions": [
            booked("2026-12-01", "VIR SALAIRE", "1500.00", debtor={"name": "Société Exemple"}),
            # Déjà un moins, et déjà le nom du marchand.
            booked("2026-12-02", "CARTE CAFE DU PORT", "-2.50", creditor={"name": "Café du Port"})
            | {"transaction_amount": {"currency": "EUR", "amount": "-2.50"}},
            # Une entrée négative : la banque se contredit.
            booked("2026-12-03", "?", "4.00")
            | {"transaction_amount": {"currency": "EUR", "amount": "-4.00"}},
            booked("2026-12-04", "?", "5.00", credit_debit_indicator=None),
            # Presque tout manque.
            {"transaction_amount": None, "status": "BOOK", "value_date": "2026-12-05"},
            booked("2027-06-01", "PLUS TARD", "-1", entry_reference="r-1"),
            booked("", "SANS JOUR", "-1", booking_date=None, value_date="n'importe quoi"),
            # Pas encore comptabilisées.
            booked("2026-12-28", "EN ATTENTE", "-9", status="PDNG"),
            booked("2026-12-28", "REFUSEE", "-9", status="RJCT"),
        ]
    }
    parts = api.read(ACCOUNT, None)
    euros = next(part for part in parts if part.currency == "EUR")
    assert euros.skipped == 2
    assert [(line.label, line.amount, line.doubts) for line in euros.operations] == [
        ("Société Exemple VIR SALAIRE", Decimal("1500.00"), ()),
        ("CARTE CAFE DU PORT", Decimal("-2.50"), ()),
        ("?", Decimal("-4.00"), (LineDoubt.NO_SIGN,)),
        ("?", Decimal("5.00"), (LineDoubt.NO_SIGN,)),
        ("PLUS TARD", Decimal("-1"), (LineDoubt.LATER,)),
        ("SANS JOUR", Decimal("-1"), (LineDoubt.NO_DAY,)),
    ]
    assert euros.operations[4].reference == "r-1"
    unknown = next(part for part in parts if part.currency is None)
    assert [(line.day, line.amount, line.doubts) for line in unknown.operations] == [
        (date(2026, 12, 5), None, (LineDoubt.NO_AMOUNT,))
    ]


def test_a_day_keeps_the_order_of_the_bank(api: EnableBanking, server: FakeBank) -> None:
    # La dernière d'abord, comme presque toutes les banques.
    names = [("2026-12-03", "D"), ("2026-12-02", "C"), ("2026-12-02", "B"), ("2026-12-01", "A")]
    for listed in (names, names[::-1]):
        lines = [booked(day, label, "-1") for day, label in listed]
        server.answers[LINES] = {"transactions": lines}
        found = [line.label for line in _only(api.read(ACCOUNT, None)).operations]
        assert found == ["A", "B", "C", "D"]


@pytest.mark.parametrize(
    ("balances", "expected"),
    [
        ([], (None, None)),
        # Jamais un solde disponible.
        (
            [balance("CLAV", "900", "2026-12-28"), balance("ITAV", "900", "2026-12-28")],
            (None, None),
        ),
        (
            [balance("XPCD", "80", "2026-12-29"), balance("CLBD", "100.40", "2026-12-28")],
            (Decimal("100.40"), date(2026, 12, 28)),
        ),
        (
            [balance("CLBD", "100", "2026-12-27"), balance("ITBD", "-3.10", "2026-12-28")],
            (Decimal("-3.10"), date(2026, 12, 28)),
        ),
        ([balance("OTHR", "-42", None)], (Decimal("-42"), date(2026, 12, 29))),
        ([balance("CLBD", "douze", "2026-12-27")], (None, None)),
    ],
)
def test_the_balance_is_the_one_of_the_books(
    api: EnableBanking, server: FakeBank, balances: list[object], expected: tuple[object, object]
) -> None:
    server.answers[LINES] = {"transactions": [booked("2026-12-28", "CAFE", "-2.50")]}
    server.answers[BALANCES] = {"balances": balances}
    part = _only(api.read(ACCOUNT, None))
    assert (part.closing, part.closing_day) == expected


def test_each_currency_is_apart(api: EnableBanking, server: FakeBank) -> None:
    dollars = {"transaction_amount": {"currency": "USD", "amount": "7"}}
    server.answers[LINES] = {
        "transactions": [
            booked("2026-12-01", "A", "-1"),
            booked("2026-12-02", "B", "-7") | dollars,
        ]
    }
    server.answers[BALANCES] = {
        "balances": [
            balance("CLBD", "10", "2026-12-28"),
            balance("CLBD", "20", "2026-12-28", "USD"),
            balance("CLBD", "30", "2026-12-28", "CHF"),
        ]
    }
    parts = api.read(ACCOUNT, None)
    assert [(part.currency, len(part.operations), part.closing) for part in parts] == [
        ("EUR", 1, 10),
        ("USD", 1, 20),
        # Un compte sans opération existe quand même.
        ("CHF", 0, 30),
    ]
    assert {part.bank_ids for part in parts} == {ACCOUNT.ids}


# ─── Les refus ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        (refusal(401, "EXPIRED_SESSION"), BankProblem.EXPIRED),
        (refusal(403, "REVOKED_SESSION"), BankProblem.EXPIRED),
        (refusal(401), BankProblem.KEY_REFUSED),
        (refusal(403, message="Application is not active"), BankProblem.NOT_ACTIVE),
        (refusal(429), BankProblem.TOO_MANY),
        (refusal(400, "ASPSP_RATE_LIMIT_EXCEEDED"), BankProblem.TOO_MANY),
        (refusal(400, "ASPSP_ERROR"), BankProblem.BANK_DOWN),
        (refusal(422, "WRONG_TRANSACTIONS_PERIOD"), BankProblem.PERIOD),
        (refusal(500), BankProblem.UNREACHABLE),
        (refusal(404), BankProblem.UNREADABLE),
        (httpx.Response(302, headers={"Location": "https://ailleurs.fr"}), BankProblem.UNREACHABLE),
        (httpx.Response(200, text="<html>Wi-Fi de l'hôtel</html>"), BankProblem.UNREADABLE),
        (httpx.Response(200, json=["liste"]), BankProblem.UNREADABLE),
    ],
)
def test_a_refusal_says_why_and_nothing_else(
    api: EnableBanking,
    server: FakeBank,
    caplog: pytest.LogCaptureFixture,
    answer: httpx.Response,
    problem: BankProblem,
) -> None:
    server.answers[LINES] = answer
    with caplog.at_level(logging.DEBUG), pytest.raises(BankError) as refused:
        api.read(ACCOUNT, None)
    assert refused.value.problem is problem
    # Une seule demande : aucun nouvel essai.
    assert server.names() == [LINES]
    told = caplog.text + str(refused.value)
    assert not any(secret in told for secret in ("secret", "4567", "FR76", APPLICATION))


def test_no_network(api: EnableBanking, server: FakeBank) -> None:
    def fail(_request: httpx.Request) -> dict[str, object]:
        raise httpx.ConnectTimeout("api.enablebanking.com")

    server.answers["GET /application"] = fail
    with pytest.raises(BankError) as refused:
        api.return_address()
    assert refused.value.problem is BankProblem.UNREACHABLE


def test_nothing_is_asked_without_an_agreement(server: FakeBank) -> None:
    client = server.client()
    api = EnableBanking(key_of_the_person(), lambda: False, lambda: client, lambda: NOW)
    calls = (api.return_address, lambda: api.banks("FR"), lambda: api.read(ACCOUNT, None))
    for call in calls:
        with pytest.raises(BankError) as refused:
            call()
        assert refused.value.problem is BankProblem.NOT_ALLOWED
    assert server.asked == []
    # Sauf fermer la connexion : c'est ce qui coupe l'accès.
    api.close_session(SESSION)
    assert server.names() == [f"DELETE /sessions/{SESSION}"]


def test_a_strange_number_never_enters_an_address(api: EnableBanking, server: FakeBank) -> None:
    with pytest.raises(BankError):
        api.session("../application")
    assert server.asked == []


def test_the_real_client_gives_up_quickly_and_follows_nobody() -> None:
    client = network()
    assert (client.timeout.read, client.follow_redirects) == (20, False)
