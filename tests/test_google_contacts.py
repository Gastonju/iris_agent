"""Contacts d'un compte Google, contre un faux serveur : aucun test ne parle à Google."""

from __future__ import annotations

import logging
from typing import Any

import httpx
import pytest

from modules.autonomous_actions.adapters.google_contacts import GOOGLE_CONTACTS, GoogleContacts
from modules.planner.adapters.provider import GOOGLE
from shared.accounts import account_access
from shared.accounts.account_access import Grant
from shared.accounts.errors import NotAllowedError, SignedOutError, UnavailableError
from shared.accounts.provider import Identity
from shared.actions import MAX_SHORT_CHARS, Contact
from tests._fake_agendas import FakeServer
from tests._holdings import FakeVault

LIST = "GET /v1/people/me/connections"
SCOPE = "https://www.googleapis.com/auth/contacts.readonly"
ADA = {
    "resourceName": "people/c1",
    "names": [{"displayName": "Ada Martin", "metadata": {"primary": True}}],
    "phoneNumbers": [{"value": "06 12 34 56 78", "canonicalForm": "+33612345678"}],
    "emailAddresses": [{"value": "ada@example.com"}],
}


@pytest.fixture
def vault(monkeypatch: pytest.MonkeyPatch) -> FakeVault:
    """Trousseau en mémoire."""
    vault = FakeVault()
    monkeypatch.setattr(account_access, "get_long_secret", vault.read)
    monkeypatch.setattr(account_access, "set_long_secret", vault.write)
    monkeypatch.setattr(account_access, "delete_long_secret", vault.delete)
    return vault


@pytest.fixture
def server() -> FakeServer:
    return FakeServer()


@pytest.fixture
def google(server: FakeServer, vault: FakeVault) -> GoogleContacts:
    account = GoogleContacts(Identity("iris"), server.client, lambda _: None)
    account.accept(Grant("acces", "durable", SCOPE, 3600))
    return account


def _read(server: FakeServer, google: GoogleContacts, **person: Any) -> Contact:
    server.answers.clear()
    server.answer(LIST, body={"connections": [{**ADA, **person}]})
    (contact,) = google.read()
    return contact


def test_the_contacts_of_every_page(server: FakeServer, google: GoogleContacts) -> None:
    bob = {"names": [{"displayName": "Bob"}], "phoneNumbers": [{"value": "0476000000"}]}
    server.answer(LIST, body={"connections": [ADA], "nextPageToken": "suite"})
    server.answer(LIST, body={"connections": [bob]})
    assert google.read() == (
        Contact("Ada Martin", "+33612345678", "ada@example.com"),
        Contact("Bob", "0476000000"),
    )
    first, second = (dict(request.url.params) for request in server.asked)
    assert first == {
        "personFields": "names,organizations,emailAddresses,phoneNumbers",
        "pageSize": "1000",
        "sortOrder": "LAST_MODIFIED_DESCENDING",
    }
    assert second == {**first, "pageToken": "suite"}
    assert {request.headers["Authorization"] for request in server.asked} == {"Bearer acces"}
    assert {request.url.host for request in server.asked} == {"people.googleapis.com"}


def test_an_account_without_contacts_is_empty(server: FakeServer, google: GoogleContacts) -> None:
    server.answer(LIST, body={})
    assert google.read() == ()


@pytest.mark.parametrize(
    ("phones", "kept"),
    [
        ([{"value": "11", "type": "home"}, {"value": "22", "type": "mobile"}], "22"),
        ([{"value": "11", "type": "work"}, {"value": "22", "type": "workMobile"}], "22"),
        ([{"value": "11", "type": "work"}, {"value": "22", "type": "home"}], "11"),
        ([{"value": "11", "type": "workFax"}, {"value": "22"}], "22"),
        ([{"value": "11", "type": "pager"}], ""),
        # Une forme inattendue ne passe pas pour un numéro.
        ([{"value": 612345678}, None, {"value": "22", "type": ["mobile"]}], "22"),
        ([{"value": "04 76", "canonicalForm": "0476"}], "0476"),
        # Collés, ces chiffres appelleraient quelqu'un d'autre : le numéro suivant sert.
        ([{"value": "06 12 34 56 78,1234", "type": "mobile"}, {"value": "22"}], "22"),
        ([{"value": "#31#06 12 34 56 78"}], ""),
        ([{"value": "poste 12", "type": "mobile"}, {"value": "06 99 88 77 65"}], "0699887765"),
        ([{"value": "06 11 22 33 44 (perso)"}, {"value": "22"}], "22"),
        # Coupé, ce serait le numéro de quelqu'un d'autre.
        ([{"value": "1" * (MAX_SHORT_CHARS + 1)}], ""),
        ("06 12 34 56 78", ""),
    ],
)
def test_which_number_is_kept(
    server: FakeServer, google: GoogleContacts, phones: object, kept: str
) -> None:
    assert _read(server, google, phoneNumbers=phones).phone == kept


def test_the_main_name_and_email_are_kept(server: FakeServer, google: GoogleContacts) -> None:
    main = {"primary": True}
    names = [{"displayName": "Ada M."}, {"displayName": "Ada\u202e  Martin\n", "metadata": main}]
    emails = [{"value": "vieux@example.com"}, {"value": "ada@example.com", "metadata": main}]
    contact = _read(server, google, names=names, emailAddresses=emails)
    assert (contact.name, contact.email) == ("Ada Martin", "ada@example.com")
    assert _read(server, google, names=None, emailAddresses=[{}]) == Contact("", "+33612345678")


def test_a_company_without_a_person_has_a_name(server: FakeServer, google: GoogleContacts) -> None:
    """Un dentiste ou un garage n'a souvent que le nom de sa société."""
    company = [{"name": "Cabinet Leroy", "title": "Dentiste"}]
    assert _read(server, google, names=None, organizations=company).name == "Cabinet Leroy"
    assert _read(server, google, organizations=company).name == "Ada Martin"


@pytest.mark.parametrize("second", [{"connections": "rien"}, {"connections": None}, None, []])
def test_a_list_cut_in_the_middle_is_not_a_short_list(
    server: FakeServer, google: GoogleContacts, second: object
) -> None:
    server.answer(LIST, body={"connections": [ADA], "nextPageToken": "suite"})
    if second is None:
        server.answer(LIST, 500)
    else:
        server.answer(LIST, body=second)
    with pytest.raises(UnavailableError):
        google.read()


def test_a_list_that_never_ends_is_refused(server: FakeServer, google: GoogleContacts) -> None:
    server.answer(LIST, body={"connections": [ADA], "nextPageToken": "encore"})
    with pytest.raises(UnavailableError):
        google.read()
    assert len(server.asked) == 100


def test_iris_not_allowed_yet_by_google(
    server: FakeServer, google: GoogleContacts, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    message = "People API has not been used in project 123456 before or it is disabled."
    server.answer(LIST, 403, {"error": {"message": message, "status": "PERMISSION_DENIED"}})
    with pytest.raises(NotAllowedError) as caught:
        google.read()
    # La panne vient d'Iris, pas de la personne : son accès reste.
    assert google.is_signed_in
    assert "123456" not in str(caught.value) + caplog.text


def test_no_trace_of_the_contacts_nor_the_access(
    google: GoogleContacts, vault: FakeVault, caplog: pytest.LogCaptureFixture
) -> None:
    def _cut(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadError("ada@example.com", request=request)

    caplog.set_level(logging.WARNING)
    client = httpx.Client(transport=httpx.MockTransport(_cut))
    cut = GoogleContacts(Identity("iris"), lambda: client, lambda _: None)
    cut.accept(Grant("acces", "durable", SCOPE, 3600))
    with pytest.raises(UnavailableError) as caught:
        cut.read()
    assert caught.value.__cause__ is None
    for secret in ("example", "acces", "durable"):
        assert secret not in f"{caught.value!r}{caplog.text}{cut!r}"


# ─── Une autorisation à part de l'agenda ───


def test_only_the_right_to_read_contacts_is_asked() -> None:
    assert GOOGLE_CONTACTS.scopes == (SCOPE,)
    # Le même Iris pour Google, donc la même page d'accord.
    assert (GOOGLE_CONTACTS.key, GOOGLE_CONTACTS.extra) == (GOOGLE.key, GOOGLE.extra)
    assert not GOOGLE_CONTACTS.has_every_scope(" ".join(GOOGLE.scopes))
    assert not GOOGLE.has_every_scope(SCOPE)


def test_the_access_has_its_own_place(google: GoogleContacts, vault: FakeVault) -> None:
    vault.write("agenda_google", "agenda")
    assert vault.secrets == {"contacts_google": "durable", "agenda_google": "agenda"}
    assert google.forget() == "durable"
    assert vault.secrets == {"agenda_google": "agenda"} and not google.is_signed_in
    with pytest.raises(SignedOutError):
        google.read()


def test_the_access_survives_a_restart(server: FakeServer, google: GoogleContacts) -> None:
    again = GoogleContacts(Identity("iris"), server.client, lambda _: None)
    assert again.is_signed_in
    server.answer("POST /token", body={"access_token": "neuf", "expires_in": 3600})
    server.answer(LIST, body={"connections": [ADA]})
    assert len(again.read()) == 1
    assert server.asked[-1].headers["Authorization"] == "Bearer neuf"
