"""Contacts d'un compte Apple, contre un faux iCloud."""

from __future__ import annotations

import logging
from collections.abc import Callable

import httpx
import pytest

from modules.autonomous_actions.adapters import icloud_contacts
from modules.autonomous_actions.adapters.icloud_contacts import (
    AppleLogin,
    ICloudContacts,
    app_password,
)
from shared.accounts.errors import AccountError, SignedOutError, UnavailableError
from shared.actions import Contact
from tests._fake_icloud import (
    LOGIN,
    FakeICloud,
    failed,
    multistatus,
    read_vcards,
    response,
    vcard,
)
from tests._holdings import FakeVault

ADA, BOB = vcard("Ada Martin", "+33612345678", "ada@example.com"), vcard("Bob", "0476000000")


def _read(apple: FakeICloud, is_cancelled: Callable[[], bool] = lambda: False) -> tuple[str, ...]:
    contacts = ICloudContacts(apple.client, read_vcards).read(LOGIN, is_cancelled)
    return tuple(contact.name for contact in contacts)


def test_the_contacts_of_an_account() -> None:
    apple = FakeICloud(ADA, BOB)
    contacts = ICloudContacts(apple.client, read_vcards).read(LOGIN, lambda: False)
    assert contacts == (
        Contact("Ada Martin", "+33612345678", "ada@example.com"),
        Contact("Bob", "0476000000"),
    )
    # Rien que des lectures, et toutes chez Apple.
    assert [request.method for request in apple.asked] == ["PROPFIND"] * 4 + ["REPORT"]
    assert [request.headers.get("Depth") for request in apple.asked] == ["0", "0", "1", "1", None]
    assert [request.url.host for request in apple.asked] == [
        *["contacts.icloud.com"] * 2,
        *["p42-contacts.icloud.com"] * 3,
    ]
    assert apple.logins == {"ada@example.com:abcd-efgh-ijkl-mnop"}


def test_a_long_list_is_read_in_several_times() -> None:
    apple = FakeICloud(*(vcard(f"n{index}") for index in range(120)))
    assert _read(apple) == tuple(f"n{index}" for index in range(120))
    assert [request.method for request in apple.asked].count("REPORT") == 3


def test_an_empty_address_book() -> None:
    assert _read(FakeICloud()) == ()


def test_a_card_deleted_in_the_meantime_is_left_out() -> None:
    apple = FakeICloud(ADA, BOB)

    def _delete(question: int) -> None:
        if question == 5:
            del apple.cards["/123/carddavhome/card/0&.vcf"]

    apple.on_question = _delete
    assert _read(apple) == ("Bob",)


def test_a_forbidden_sign_in_a_card_does_not_block_the_others() -> None:
    assert _read(FakeICloud(vcard("Ada\x0b"), BOB)) == ("Ada", "Bob")


# ─── L'accès ───


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("abcd-efgh-ijkl-mnop", "abcd-efgh-ijkl-mnop"),
        (" abcdefghijklmnop\n", "abcd-efgh-ijkl-mnop"),
        *(
            (wrong, "")
            for wrong in (
                *("", "Motdepasse123", "abcd-efgh-ijkl", "abcd-efgh-ijkl-mnopq"),
                *("abcd-efgh-ijkl-mno1", "Abcd-efgh-ijkl-mnop", "abcde-fgh-ijkl-mnop"),
                *("abcd efgh ijkl mnop", "àbcd-efgh-ijkl-mnop", "abcd-efgh-ijkl-mnop-qrst"),
            )
        ),
    ],
)
def test_only_an_app_password_is_accepted(typed: str, kept: str) -> None:
    assert app_password(typed) == kept
    if not kept:
        with pytest.raises(ValueError, match="inattendue"):
            AppleLogin("ada@example.com", typed)


def test_a_wrong_address_is_refused() -> None:
    with pytest.raises(ValueError, match="inattendue") as caught:
        AppleLogin("ada", LOGIN.password)
    assert "ada" not in str(caught.value)


def test_the_access_stays_in_the_vault(monkeypatch: pytest.MonkeyPatch) -> None:
    vault = FakeVault()
    monkeypatch.setattr(icloud_contacts, "get_long_secret", vault.read)
    monkeypatch.setattr(icloud_contacts, "set_long_secret", vault.write)
    monkeypatch.setattr(icloud_contacts, "delete_long_secret", vault.delete)
    client = FakeICloud().client
    account = ICloudContacts(client, read_vcards)
    assert account.login is None
    account.accept(LOGIN)
    assert list(vault.secrets) == ["contacts_icloud"]
    assert ICloudContacts(client, read_vcards).login == LOGIN
    vault.is_answering = False
    assert not account.forget() and account.login is None
    vault.is_answering = True
    assert account.forget() and vault.secrets == {}


@pytest.mark.parametrize(
    "kept",
    ["", "{", "[]", "{}", '{"address": 1, "password": 2}', '{"address": "a", "password": ""}'],
)
def test_an_unreadable_access_is_an_absent_one(kept: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(icloud_contacts, "get_long_secret", lambda _: kept)
    assert ICloudContacts(FakeICloud().client, read_vcards).login is None


def test_a_refused_access(caplog: pytest.LogCaptureFixture) -> None:
    apple = FakeICloud(ADA)
    apple.answers[1] = httpx.Response(401, text="ada@example.com")
    with pytest.raises(SignedOutError) as caught:
        _read(apple)
    assert len(apple.asked) == 1 and "example" not in f"{caught.value!r}{caplog.text}"


def test_giving_up_stops_sending_the_access() -> None:
    apple = FakeICloud(ADA)
    with pytest.raises(AccountError):
        _read(apple, lambda: len(apple.asked) >= 2)
    assert len(apple.asked) == 2


# ─── L'accès ne part que chez Apple ───

ELSEWHERE = (
    "http://contacts.icloud.com/",
    "https://example.com/",
    "//example.com/",
    "https://icloud.com.example.com/",
    "https://evilicloud.com/",
    "https://contacts.icloud.com@example.com/",
    "https://qui:quoi@contacts.icloud.com/",  # pragma: allowlist secret
    "https://example.com\\@contacts.icloud.com/",
    "https://contacts.icloud.com:8443/",
    "https://contacts.icloud.com./",
    "https://ıcloud.com/",
    "https://[::1",
    "ftp://contacts.icloud.com/",
)


@pytest.mark.parametrize("address", ELSEWHERE)
def test_an_address_of_the_answer_never_leads_elsewhere(address: str) -> None:
    for name, asked in (("principal", 1), ("home", 2)):
        apple = FakeICloud(ADA)
        setattr(apple, name, address)
        with pytest.raises(UnavailableError):
            _read(apple)
        assert len(apple.asked) == asked


@pytest.mark.parametrize("address", ELSEWHERE)
def test_an_address_book_elsewhere_is_refused(address: str) -> None:
    apple = FakeICloud(ADA)
    kinds = "<resourcetype><collection/><card:addressbook/></resourcetype>"
    apple.answers[3] = httpx.Response(207, text=multistatus(response(address, kinds)))
    with pytest.raises(UnavailableError):
        _read(apple)
    assert len(apple.asked) == 3


@pytest.mark.parametrize("address", [address for address in ELSEWHERE if address.isascii()])
def test_a_redirect_never_leads_elsewhere(address: str) -> None:
    apple = FakeICloud(ADA)
    apple.answers[1] = httpx.Response(301, headers={"Location": address})
    with pytest.raises(UnavailableError):
        _read(apple)
    assert len(apple.asked) == 1


@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_a_redirect_at_apple_is_followed(status: int) -> None:
    apple = FakeICloud(ADA)
    place = {"Location": "https://p7-contacts.icloud.com/"}
    apple.answers[1] = httpx.Response(status, headers=place)
    assert _read(apple) == ("Ada Martin",)
    assert apple.asked[1].method == "PROPFIND" and apple.asked[1].content == apple.asked[0].content
    # L'adresse qui suit, sans son début, part de celle qui a répondu.
    assert apple.asked[2].url.host == "p7-contacts.icloud.com"


@pytest.mark.parametrize("place", [{"Location": "/"}, {}])
def test_redirects_that_never_end_are_refused(place: dict[str, str]) -> None:
    apple = FakeICloud(ADA)
    apple.answers = {number: httpx.Response(302, headers=place) for number in range(1, 20)}
    with pytest.raises(UnavailableError):
        _read(apple)
    assert len(apple.asked) == 4


# ─── Une réponse ratée n'est jamais une liste vide ───

BOMB = (
    '<?xml version="1.0"?><!DOCTYPE a [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]>'
    '<multistatus xmlns="DAV:">&b;</multistatus>'
)
WRONG = {
    "vide": httpx.Response(207, text=""),
    "pas du XML": httpx.Response(207, text="<html>Wi-Fi de l'hôtel"),
    "autre chose": httpx.Response(207, text="<a/>"),
    "coupée": httpx.Response(207, text=multistatus(response("/", ""))[:-20]),
    "entités": httpx.Response(207, text=BOMB),
    "entités après une remarque": httpx.Response(207, text=f"<!-- <a> -->{BOMB[21:]}"),
    "entités trop tard": httpx.Response(207, text=f"<a>{BOMB[21:]}</a>"),
    "entités cachées": httpx.Response(207, content=BOMB.encode("utf-16")),
    "en panne": httpx.Response(503),
    "refusée": httpx.Response(403),
    "une page": httpx.Response(200, text=multistatus()),
}


@pytest.mark.parametrize("question", [1, 2, 3, 5])
@pytest.mark.parametrize("name", WRONG)
def test_a_wrong_answer_is_a_breakdown(question: int, name: str) -> None:
    apple = FakeICloud(ADA)
    apple.answers[question] = WRONG[name]
    with pytest.raises(UnavailableError) as caught:
        _read(apple)
    assert len(apple.asked) == question and caught.value.__cause__ is None


def test_a_cut_connection_is_a_breakdown() -> None:
    def _cut(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadError("ada@example.com", request=request)

    account = ICloudContacts(lambda: httpx.Client(transport=httpx.MockTransport(_cut)), read_vcards)
    with pytest.raises(UnavailableError) as caught:
        account.read(LOGIN, lambda: False)
    assert "example" not in repr(caught.value) and caught.value.__cause__ is None


BOOK, CARD = "/123/carddavhome/card/", "/123/carddavhome/card/0&.vcf"
FOLDER = "<resourcetype><collection/><card:addressbook/></resourcetype>"


@pytest.mark.parametrize("status", ["500 Oups", "503 Occupé", "507 Plein", "403 Non", "OK"])
@pytest.mark.parametrize("make", [failed, lambda href, status: response(href, "", status)])
def test_a_breakdown_inside_an_answer_is_not_a_deleted_card(
    status: str, make: Callable[[str, str], str]
) -> None:
    """La réponse entière dit que tout va bien : les contacts d'avant s'effaceraient."""
    listed = response(BOOK, FOLDER)
    for question, answer in (
        (1, make("/", status)),
        (3, listed + make("/123/carddavhome/autre/", status)),
        (4, listed + make(CARD, status)),
        (5, make(CARD, status)),
    ):
        apple = FakeICloud(ADA)
        apple.answers[question] = httpx.Response(207, text=multistatus(answer))
        with pytest.raises(UnavailableError):
            _read(apple)
        assert len(apple.asked) == question


def test_a_book_that_says_nothing_is_not_an_empty_one() -> None:
    apple = FakeICloud(ADA)
    apple.answers[4] = httpx.Response(207, text=multistatus())
    with pytest.raises(UnavailableError):
        _read(apple)


@pytest.mark.parametrize("status", ["404 Not Found", "410 Gone"])
def test_a_card_gone_since_the_list_is_left_out(status: str) -> None:
    apple = FakeICloud(ADA)
    apple.answers[5] = httpx.Response(207, text=multistatus(failed(CARD, status)))
    assert _read(apple) == ()


def test_a_note_that_looks_like_a_definition_blocks_nothing() -> None:
    odd = "<!DOCTYPE html><!ENTITY a 'b'>"
    assert _read(FakeICloud(f"{ADA}NOTE:{odd}\n", BOB)) == ("Ada Martin", "Bob")


def test_a_list_with_missing_cards_is_refused() -> None:
    apple = FakeICloud(ADA, BOB)
    card = response("/123/carddavhome/card/0&.vcf", "<card:address-data>x</card:address-data>")
    apple.answers[5] = httpx.Response(207, text=multistatus(card))
    with pytest.raises(UnavailableError, match="incomplète"):
        _read(apple)


@pytest.mark.parametrize(
    ("limit", "value"),
    [
        *(("_LARGEST_ANSWER", 100), ("_DEADLINE_S", -1.0), ("_MOST_TAGS", 5)),
        *(("_MOST_CARDS", 1), ("_MOST_BOOKS", 0)),
    ],
)
def test_everything_is_bounded(limit: str, value: float, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(icloud_contacts, limit, value)
    with pytest.raises(UnavailableError):
        _read(FakeICloud(ADA, BOB))


def test_nothing_private_is_written_down(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    account = ICloudContacts(FakeICloud(ADA).client, read_vcards)
    account.accept(LOGIN)
    contacts = account.read(LOGIN, lambda: False)
    written = f"{LOGIN!r}{account!r}{contacts!r}{caplog.text}"
    for private in ("example", "abcd", "Martin", "612345678", "/123/"):
        assert private not in written
