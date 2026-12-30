"""Tests de la clé et des demandes faites à la banque. Aucun réseau : voir `_fake_bank.py`."""

from __future__ import annotations

import gzip
import itertools
import logging
import sys
from collections import Counter
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import keyring
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from modules.finance_tracker.adapters import bank_key, enable_banking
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
from shared.security import keyring_manager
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


@pytest.mark.parametrize(
    "refused",
    [("delete_password",), ("get_password", "set_password", "delete_password")],
    ids=["effacement refusé", "trousseau muet"],
)
def test_the_script_never_says_a_key_is_erased_when_it_may_still_be_there(
    refused: tuple[str, ...], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    kept: dict[str, str] = {}

    def refuse(*_: str) -> None:
        raise OSError(1312, "trousseau")

    # Les vraies fonctions du trousseau, sur un trousseau en mémoire.
    monkeypatch.setattr(keyring, "get_password", lambda _service, name: kept.get(name))
    monkeypatch.setattr(keyring, "set_password", lambda _service, *pair: kept.update([pair]))
    monkeypatch.setattr(keyring, "delete_password", lambda _service, name: kept.pop(name))
    for name in ("get_long_secret", "set_long_secret", "delete_long_secret"):
        monkeypatch.setattr(bank_key, name, getattr(keyring_manager, name))
    assert save_key(APPLICATION, pem()) and len(kept) > 1

    monkeypatch.setattr(sys, "argv", ["import_bank_key.py", "--forget"])
    with monkeypatch.context() as broken, pytest.raises(SystemExit) as stopped:
        for name in refused:
            broken.setattr(keyring, name, refuse)
        import_bank_key.main()
    told = capsys.readouterr()
    assert (stopped.value.code, told.out) == (1, "")
    assert "peut-être encore" in told.err

    import_bank_key.main()
    told = capsys.readouterr()
    assert "Clé effacée" in told.out and "déconnecter tes banques" in told.out
    assert kept == {}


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
        # Un demi-caractère, que rien ne sait envoyer.
        (f"{RETURN_ADDRESS}?state=\ud83d&code=c-1", BankProblem.WRONG_ADDRESS),
        (f"{RETURN_ADDRESS}?state=hasard&code=\ud83d", BankProblem.WRONG_ADDRESS),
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
        ({"redirect_urls": ["http://exemple.fr/retour"]}, BankProblem.RETURN_ADDRESS),
    ],
)
def test_an_application_not_ready(
    api: EnableBanking, server: FakeBank, answer: dict[str, object], problem: BankProblem
) -> None:
    server.answers["GET /application"] = answer
    with pytest.raises(BankError) as refused:
        api.return_address()
    assert refused.value.problem is problem


def test_the_bank_only_sends_back_to_a_safe_address(api: EnableBanking, server: FakeBank) -> None:
    addresses = ["http://exemple.fr/retour", 12, RETURN_ADDRESS, "https://exemple.fr/autre"]
    server.answers["GET /application"] = {"redirect_urls": addresses}
    assert api.return_address() == RETURN_ADDRESS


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


def test_a_mark_two_accounts_share_proves_nothing(api: EnableBanking, server: FakeBank) -> None:
    """Une carte porte aussi le numéro du compte qu'elle débite : ce n'est pas le même compte."""
    main = account(mark="courant", identification_hashes=["courant", "ancienne", "commune"])
    card = account("17cc67f4-carte", "carte", identification_hashes=["carte", "courant"])
    closed = account(uid=None, mark="fermé", identification_hashes=["commune"])  # type: ignore[arg-type]
    server.answers["POST /sessions"] = {"session_id": SESSION, "accounts": [card, main, closed]}
    the_card, the_main = api.open_session("c").accounts
    # Le compte courant garde son empreinte d'avant, que personne d'autre ne porte.
    assert (len(the_card.ids), len(the_main.ids)) == (1, 2)
    assert not {*the_card.ids} & {*the_main.ids}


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
    # Tout était demandé : ses jours commencent à sa première opération.
    assert (part.first_day, part.last_day) == (date(2026, 12, 1), date(2026, 12, 29))
    server.asked.clear()
    pages["b"]["continuation_key"] = "b"
    with pytest.raises(BankError) as refused:
        api.read(ACCOUNT, date(2026, 12, 18))
    assert refused.value.problem is BankProblem.UNREADABLE
    assert server.asked[0] == (LINES, {"date_from": "2026-12-18"})


def test_an_account_that_never_ends_is_given_up(
    api: EnableBanking, server: FakeBank, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(enable_banking, "_MOST_LINES", 4)
    lines = [booked("2026-12-28", "CAFE", "-2.50")] * 2
    server.answers[LINES] = {"transactions": lines, "continuation_key": "suite"}
    with pytest.raises(BankError) as refused:
        api.read(ACCOUNT, None)
    assert (refused.value.problem, len(server.asked)) == (BankProblem.UNREADABLE, 2)


def test_an_operation_given_on_two_pages_is_asked(api: EnableBanking, server: FakeBank) -> None:
    """La fin d'une page répétée en haut de la suivante, ou deux cafés coupés par ce changement."""
    coffee = booked("2026-12-28", "CAFE", "-2.50", entry_reference="r-1")
    second = booked("2026-12-28", "CAFE", "-2.50", entry_reference="r-2")
    # Sans référence, rien ne dit que ce n'est pas un deuxième café.
    plain = booked("2026-12-28", "CAFE", "-2.50")
    pages = {
        None: {"transactions": [coffee, plain], "continuation_key": "a"},
        "a": {"transactions": [coffee, plain, second], "continuation_key": "b"},
        "b": {"transactions": [coffee, coffee], "continuation_key": "c"},
        "c": {"transactions": [second], "continuation_key": "d"},
        "d": {"transactions": [coffee, second]},
    }
    server.answers[LINES] = lambda request: pages[request.url.params.get("continuation_key")]
    part = _only(api.read(ACCOUNT, None))
    # Deux fois sur une même page : la banque en compte bien deux.
    sure = Counter(line.reference for line in part.operations if not line.doubts)
    assert sure == {"r-1": 2, "r-2": 1, "": 2}
    asked = [line for line in part.operations if line.doubts]
    assert Counter(line.reference for line in asked) == {"r-1": 3, "r-2": 2}
    assert {line.doubts for line in asked} == {(LineDoubt.REPEATED,)}


def test_a_reference_that_others_share_proves_no_repetition(
    api: EnableBanking, server: FakeBank
) -> None:
    """Tous les achats chez un même commerçant la portent parfois."""
    coffee, tea = (
        booked("2026-12-28", name, "-2.50", entry_reference="m-1") for name in ("CAFE", "THE")
    )
    pages = {
        None: {"transactions": [coffee, tea], "continuation_key": "a"},
        "a": {"transactions": [coffee]},
    }
    server.answers[LINES] = lambda request: pages[request.url.params.get("continuation_key")]
    part = _only(api.read(ACCOUNT, None))
    found = Counter((line.label, line.doubts) for line in part.operations)
    assert found == {("CAFE", ()): 2, ("THE", ()): 1}


def test_a_waiting_operation_given_on_two_pages_is_counted_once(
    api: EnableBanking, server: FakeBank
) -> None:
    waiting = booked("2026-12-28", "CAFE", "-2.50", entry_reference="r-1", status="PDNG")
    pages = {
        None: {"transactions": [waiting], "continuation_key": "a"},
        "a": {"transactions": [waiting, booked("2026-12-28", "METRO", "-2.15")]},
    }
    server.answers[LINES] = lambda request: pages[request.url.params.get("continuation_key")]
    part = _only(api.read(ACCOUNT, None))
    assert ([line.label for line in part.operations], part.skipped) == (["METRO"], 1)


@pytest.mark.parametrize(
    "other",
    [
        booked("2026-12-20", "METRO", "-2.15", entry_reference="MANDAT0001"),
        booked("2026-12-28", "METRO", "-8.60", entry_reference="MANDAT0001"),
        booked("2026-12-28", "TRAM", "-2.15", entry_reference="MANDAT0001"),
    ],
)
def test_a_reference_shared_by_other_operations_proves_nothing(
    api: EnableBanking, server: FakeBank, other: dict[str, object]
) -> None:
    """Deux tickets pareils le même jour, de part et d'autre d'un changement de page."""
    ticket = booked("2026-12-28", "METRO", "-2.15", entry_reference="MANDAT0001")
    pages = {
        None: {"transactions": [ticket], "continuation_key": "a"},
        "a": {"transactions": [ticket, other]},
    }
    server.answers[LINES] = lambda request: pages[request.url.params.get("continuation_key")]
    assert len(_only(api.read(ACCOUNT, None)).operations) == 3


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
    euros = _only(api.read(ACCOUNT, None))
    assert (euros.currency, euros.skipped) == ("EUR", 2)
    assert [(line.label, line.amount, line.doubts) for line in euros.operations] == [
        ("Société Exemple VIR SALAIRE", Decimal("1500.00"), ()),
        ("CARTE CAFE DU PORT", Decimal("-2.50"), ()),
        ("?", Decimal("-4.00"), (LineDoubt.NO_SIGN,)),
        ("?", Decimal("5.00"), (LineDoubt.NO_SIGN,)),
        ("", None, (LineDoubt.NO_AMOUNT,)),
        ("PLUS TARD", Decimal("-1"), (LineDoubt.LATER,)),
        ("SANS JOUR", Decimal("-1"), (LineDoubt.NO_DAY,)),
    ]
    assert euros.operations[4].day == date(2026, 12, 5)
    assert euros.operations[5].reference == "r-1"


@pytest.mark.parametrize(
    ("dates", "day", "other"),
    [
        ({"transaction_date": "2026-12-24"}, 28, 24),
        ({"transaction_date": "2026-12-28"}, 28, None),
        ({"transaction_date": "n'importe quoi"}, 28, None),
        ({"transaction_date": "2026-12-24", "booking_date": None}, 24, None),
        # La date de valeur ne dit rien de l'achat.
        ({"value_date": "2026-12-31"}, 28, None),
    ],
)
def test_the_day_of_the_purchase_is_kept_beside_the_one_of_the_debit(
    api: EnableBanking, server: FakeBank, dates: dict[str, object], day: int, other: int | None
) -> None:
    server.answers[LINES] = {"transactions": [booked("2026-12-28", "CAFE", "-2.50", **dates)]}
    (line,) = _only(api.read(ACCOUNT, None)).operations
    assert (line.day, line.other_day) == (
        date(2026, 12, day),
        None if other is None else date(2026, 12, other),
    )


def test_an_empty_day_does_not_make_the_account_known_for_ever(
    api: EnableBanking, server: FakeBank
) -> None:
    """Sinon, un mois à moitié lu passerait pour complet."""
    server.answers[LINES] = {
        "transactions": [
            booked("2026-12-10", "CAFE", "-2.50"),
            booked("0001-01-01", "SANS JOUR", "-9"),
        ]
    }
    part = _only(api.read(ACCOUNT, None))
    assert part.first_day == date(2026, 12, 10)
    assert [line.day for line in part.operations] == [date(2026, 12, 10), None]


def test_an_amount_without_a_currency_is_never_sure(api: EnableBanking, server: FakeBank) -> None:
    unknown = {"transaction_amount": {"currency": "XXX", "amount": "9"}}
    odd = booked("2026-12-02", "INCONNUE", "-9") | unknown
    waiting = booked("2026-12-03", "EN ATTENTE", "-9", status="PDNG") | unknown
    server.answers[LINES] = {"transactions": [odd, waiting]}
    expected = ("INCONNUE", Decimal("-9"), (LineDoubt.NO_CURRENCY,))
    # La devise suivie d'abord, sinon celle du solde : jamais un compte de plus.
    server.answers[BALANCES] = {"balances": [balance("CLBD", "20", "2026-12-28", "USD")]}
    for followed, currency in (((), "USD"), (("EUR",), "EUR")):
        part = api.read(ACCOUNT, None, followed)[0]
        (line,) = part.operations
        assert (part.currency, part.skipped) == (currency, 1)
        assert (line.label, line.amount, line.doubts) == expected
    # Rien ne la dit : la personne la choisira.
    server.answers[BALANCES] = {"balances": [balance("CLBD", "20", "2026-12-28", "XXX")]}
    part = _only(api.read(ACCOUNT, None))
    assert (part.currency, len(part.operations), part.closing) == (None, 1, None)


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
        # Un jour à venir : aucun relevé ne serait jamais plus récent.
        ([balance("CLBD", "100", "9999-12-31")], (Decimal("100"), date(2026, 12, 29))),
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


@pytest.mark.parametrize(
    "unreadable",
    [
        balance("CLBD", "20", "2026-12-28", "XXX"),
        balance("CLBD", "douze", "2026-12-28", "USD"),
        {"name": "Solde", "balance_type": "CLBD", "balance_amount": None},
    ],
)
def test_a_balance_that_cannot_be_read_is_not_an_account(
    api: EnableBanking, server: FakeBank, unreadable: dict[str, object]
) -> None:
    server.answers[BALANCES] = {"balances": [unreadable]}
    nothing = _only(api.read(ACCOUNT, None))
    assert (nothing.currency, nothing.operations, nothing.closing) == (None, (), None)
    server.answers[LINES] = {"transactions": [booked("2026-12-01", "A", "-1")]}
    assert _only(api.read(ACCOUNT, None)).currency == "EUR"


@pytest.mark.parametrize("followed", [(), ("EUR",), ("EUR", "USD")])
def test_an_account_is_read_even_if_nothing_moved(
    api: EnableBanking, followed: tuple[str, ...]
) -> None:
    """Sans cela, Iris ne saurait pas que ces jours sont complets. Rien ne dit sa devise."""
    nothing = _only(api.read(ACCOUNT, date(2026, 12, 18), followed))
    assert (nothing.currency, nothing.operations) == (None, ())
    assert (nothing.first_day, nothing.last_day) == (date(2026, 12, 18), date(2026, 12, 29))
    # Tout était demandé, et il n'y a rien : le jour de la lecture.
    nothing = _only(api.read(ACCOUNT, None, followed))
    assert (nothing.first_day, nothing.last_day) == (date(2026, 12, 29), date(2026, 12, 29))


def test_a_currency_the_bank_does_not_name_was_not_read(
    api: EnableBanking, server: FakeBank
) -> None:
    """Elle est peut-être dans un autre compte du même numéro, qui ne répond pas."""
    day = date(2026, 12, 18)
    server.answers[BALANCES] = {"balances": [balance("CLBD", "20", "2026-12-28", "USD")]}
    for followed in (("EUR", "USD"), ("EUR",)):
        assert _only(api.read(ACCOUNT, day, followed)).currency == "USD"


def test_a_first_day_still_to_come_is_never_known(api: EnableBanking, server: FakeBank) -> None:
    server.answers[LINES] = {"transactions": [booked("2026-12-31", "DEMAIN", "-1")]}
    part = _only(api.read(ACCOUNT, None))
    assert (part.first_day, part.last_day) == (date(2026, 12, 29), date(2026, 12, 29))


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
        (refusal(500), BankProblem.SERVICE_DOWN),
        (refusal(404), BankProblem.UNREADABLE),
        (httpx.Response(302, headers={"Location": "https://ailleurs"}), BankProblem.SERVICE_DOWN),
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


@pytest.mark.parametrize(
    "code", ["ALREADY_AUTHORIZED", "EXPIRED_AUTHORIZATION_CODE", "WRONG_AUTHORIZATION_CODE"]
)
def test_an_agreement_that_came_too_late(api: EnableBanking, server: FakeBank, code: str) -> None:
    server.answers["POST /sessions"] = refusal(400, code)
    with pytest.raises(BankError) as refused:
        api.open_session("c-1")
    assert refused.value.problem is BankProblem.NOT_CONFIRMED


@pytest.mark.parametrize(
    ("error", "problem", "is_counted"),
    [
        # Rien n'est parti.
        (httpx.ConnectError, BankProblem.UNREACHABLE, False),
        (httpx.ConnectTimeout, BankProblem.UNREACHABLE, False),
        (httpx.ProxyError, BankProblem.UNREACHABLE, False),
        # La demande est partie : la banque la compte, même si sa réponse n'arrive jamais.
        (httpx.ReadTimeout, BankProblem.SERVICE_DOWN, True),
        (httpx.RemoteProtocolError, BankProblem.SERVICE_DOWN, True),
    ],
)
def test_no_internet_is_not_a_service_that_fails(
    api: EnableBanking,
    server: FakeBank,
    error: type[httpx.TransportError],
    problem: BankProblem,
    is_counted: bool,
) -> None:
    def fail(_request: httpx.Request) -> dict[str, object]:
        raise error("api.enablebanking.com")

    server.answers["GET /application"] = server.answers[LINES] = fail
    for call in (api.return_address, lambda: api.read(ACCOUNT, None)):
        assert not api.has_asked
        with pytest.raises(BankError) as refused:
            call()
        assert refused.value.problem is problem
    assert api.has_asked is is_counted


def test_a_page_that_cannot_leave_forgets_none_of_the_others(
    api: EnableBanking, server: FakeBank
) -> None:
    def first_only(request: httpx.Request) -> dict[str, object]:
        if "continuation_key" in request.url.params:
            raise httpx.ConnectError("api.enablebanking.com")
        return {"transactions": [], "continuation_key": "a"}

    server.answers[LINES] = first_only
    with pytest.raises(BankError):
        api.read(ACCOUNT, None)
    assert api.has_asked


def test_an_answer_too_large_is_given_up(
    api: EnableBanking, server: FakeBank, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(enable_banking, "_LARGEST_ANSWER", 100_000)
    # Cinq kilo-octets sur le réseau, mille fois plus une fois ouverts.
    packed = gzip.compress(b" " * 5_000_000)
    received: list[int] = []

    def pieces() -> Iterator[bytes]:
        for start in range(0, len(packed), 100):
            received.append(start)
            yield packed[start : start + 100]

    server.answers["GET /application"] = httpx.Response(
        200, content=pieces(), headers={"Content-Encoding": "gzip"}
    )
    with pytest.raises(BankError) as refused:
        api.return_address()
    assert refused.value.problem is BankProblem.UNREADABLE
    assert len(received) < 10 < len(packed) / 100


def test_an_answer_too_slow_is_given_up(
    api: EnableBanking, server: FakeBank, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = itertools.count(step=10)
    monkeypatch.setattr(enable_banking.time, "monotonic", lambda: float(next(now)))
    received: list[int] = []

    def drops() -> Iterator[bytes]:
        for number in range(50):
            received.append(number)
            yield b" "

    server.answers["GET /application"] = httpx.Response(200, content=drops())
    with pytest.raises(BankError) as refused:
        api.return_address()
    assert refused.value.problem is BankProblem.SERVICE_DOWN
    assert len(received) < 10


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


def test_nothing_more_is_asked_once_the_reading_is_given_up(server: FakeBank) -> None:
    client, wanted = server.client(), [True]
    api = EnableBanking(key_of_the_person(), lambda: wanted[0], lambda: client, lambda: NOW)

    def leave(_request: httpx.Request) -> dict[str, object]:
        wanted[0] = False
        return {"transactions": [], "continuation_key": "a"}

    server.answers[LINES] = leave
    with pytest.raises(BankError) as refused:
        api.read(ACCOUNT, None)
    assert (refused.value.problem, server.names()) == (BankProblem.NOT_ALLOWED, [LINES])
    assert api.has_asked


def test_a_strange_number_never_enters_an_address(api: EnableBanking, server: FakeBank) -> None:
    with pytest.raises(BankError):
        api.session("../application")
    assert server.asked == []


def test_the_real_client_gives_up_quickly_and_follows_nobody() -> None:
    client = network()
    assert (client.timeout.read, client.follow_redirects) == (20, False)
