"""Tests de la connexion à un compte en ligne et de la garde de l'accès."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest

from modules.planner.adapters.provider import GOOGLE, OUTLOOK
from shared.accounts import provider as provider_file
from shared.accounts import sign_in as sign_in_file
from shared.accounts.account_access import AccountAccess, Grant
from shared.accounts.errors import (
    MissingAccessError,
    SignedOutError,
    SignInRefusedError,
    UnavailableError,
)
from shared.accounts.provider import Identity, Provider, read_identities
from shared.accounts.sign_in import sign_in
from shared.accounts.web_api import network
from shared.security import keyring_manager
from tests._fake_agendas import FakeServer

IDENTITY = Identity("iris-id", "iris-code")
# Lu à l'import : pendant un test, `_no_real_account` le remplace.
IDENTITY_FILE = provider_file._IDENTITY_FILE
SCOPES = " ".join(GOOGLE.scopes)
GRANTING = "POST /token"
LONG = "r" * 2_500


@pytest.fixture(autouse=True)
def safe(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Trousseau en mémoire, aussi limité que celui de Windows."""
    kept: dict[str, str] = {}

    def _set(_app: str, name: str, value: str) -> None:
        assert len(value) <= 1_280
        kept[name] = value

    def _delete(_app: str, name: str) -> None:
        del kept[name]

    monkeypatch.setattr(keyring_manager.keyring, "get_password", lambda _app, name: kept.get(name))
    monkeypatch.setattr(keyring_manager.keyring, "set_password", _set)
    monkeypatch.setattr(keyring_manager.keyring, "delete_password", _delete)
    return kept


def _granted(**changes: object) -> dict[str, object]:
    grant = {"access_token": "acces", "refresh_token": LONG, "expires_in": 3600, "scope": SCOPES}
    return {**grant, **changes}


class Browser:
    """Navigateur factice : répond à Iris comme le ferait la page de Google."""

    def __init__(self, reply: Callable[[dict[str, str]], dict[str, str] | None]) -> None:
        self.reply = reply
        self.question: dict[str, str] = {}
        self.pages: list[str] = []
        self.thread = threading.Thread(target=self._visit)

    def __call__(self, address: str) -> None:
        parts = urlsplit(address)
        self.question = {k: v[0] for k, v in parse_qs(parts.query).items()}
        self.thread.start()

    def _visit(self) -> None:
        answer = self.reply(self.question)
        if answer is None:
            return
        address = self.question["redirect_uri"]
        # Le navigateur demande aussi l'icône du site, et un curieux peut essayer un faux code.
        for query in ({"code": "faux", "state": "faux"}, answer):
            try:
                visited = f"{address}/?{urlencode(query)}"
                # L'adresse de retour ouverte par Iris sur ce PC, jamais un site.
                # nosemgrep: dynamic-urllib-use-detected
                with urllib.request.urlopen(visited, timeout=10) as page:  # noqa: S310 - ce PC
                    self.pages.append(unescape(page.read().decode()))
            except urllib.error.HTTPError as error:
                error.close()


def _accept(question: dict[str, str]) -> dict[str, str]:
    return {"code": "le-code", "state": question["state"], "scope": SCOPES}


def _sign_in(server: FakeServer, browser: Browser, provider: Provider = GOOGLE) -> Grant:
    try:
        return sign_in(provider, IDENTITY, server.client, browser, lambda: False)
    finally:
        browser.thread.join(10)


# ─── Connexion ───


def test_signing_in(caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]) -> None:
    caplog.set_level(logging.DEBUG)
    server, browser = FakeServer(), Browser(_accept)
    server.answer(GRANTING, body=_granted())
    grant = _sign_in(server, browser)
    assert (grant.access_token, grant.refresh_token) == ("acces", LONG)
    (form,) = server.forms()
    assert form["code"] == "le-code" and form["client_secret"] == IDENTITY.client_secret
    assert form["redirect_uri"] == browser.question["redirect_uri"]
    # La preuve envoyée à la fin correspond à l'empreinte donnée au début.
    digest = hashlib.sha256(form["code_verifier"].encode()).digest()
    assert browser.question["code_challenge"] == base64.urlsafe_b64encode(digest).decode().strip(
        "="
    )
    assert browser.question["scope"] == SCOPES
    assert ["C'est fait" in page for page in browser.pages] == [True]
    written = caplog.text + "".join(capfd.readouterr())
    assert "le-code" not in written and "acces" not in written
    assert LONG not in repr(grant)


def test_outlook_comes_back_to_localhost_without_a_secret() -> None:
    server, browser = FakeServer(), Browser(_accept)
    scope = "https://graph.microsoft.com/Calendars.ReadWrite"
    server.answer("POST /common/oauth2/v2.0/token", body=_granted(scope=scope))
    try:
        sign_in(OUTLOOK, Identity("iris-id"), server.client, browser, lambda: False)
    finally:
        browser.thread.join(10)
    assert browser.question["redirect_uri"].startswith("http://localhost:")
    assert "client_secret" not in server.forms()[0]


def test_a_refusal_is_understood() -> None:
    server = FakeServer()
    browser = Browser(lambda question: {"error": "access_denied", "state": question["state"]})
    with pytest.raises(SignInRefusedError):
        _sign_in(server, browser)
    assert server.asked == [] and "pas connectée" in browser.pages[0]


def test_giving_up_stops_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    server, answers = FakeServer(), iter([False, True])
    with pytest.raises(SignInRefusedError):
        sign_in(GOOGLE, IDENTITY, server.client, lambda _: None, lambda: next(answers))
    monkeypatch.setattr(sign_in_file, "_TIME_LIMIT_S", 0)
    with pytest.raises(SignInRefusedError):
        sign_in(GOOGLE, IDENTITY, server.client, lambda _: None, lambda: False)


@pytest.mark.parametrize("missing", [{"scope": GOOGLE.scopes[0]}, {"refresh_token": None}])
def test_an_unticked_box_is_noticed(missing: dict[str, object]) -> None:
    server = FakeServer()
    server.answer(GRANTING, body=_granted(**missing))
    with pytest.raises(MissingAccessError):
        _sign_in(server, Browser(_accept))


# ─── Accès gardé ───


def _access(server: FakeServer) -> AccountAccess:
    return AccountAccess(GOOGLE, IDENTITY, server.client, "google")


def test_the_access_survives_a_restart(safe: dict[str, str]) -> None:
    server = FakeServer()
    access = _access(server)
    assert not access.is_signed_in
    access.accept(Grant("acces", LONG, SCOPES, 3600))
    assert access.token() == "acces" and server.asked == []
    # Seul l'accès durable est gardé, en morceaux que Windows accepte.
    assert "".join(safe.values()) == LONG and len(safe) == 3
    server.answer(GRANTING, body=_granted(**{"access_token": "neuf", "refresh_token": None}))
    again = _access(server)
    assert again.is_signed_in and again.token() == again.token() == "neuf"
    assert [form["grant_type"] for form in server.forms()] == ["refresh_token"]


def test_each_account_has_its_own_access(safe: dict[str, str]) -> None:
    client = FakeServer().client
    first, second = (
        AccountAccess(GOOGLE, IDENTITY, client, account) for account in ("google", "google-2")
    )
    first.accept(Grant("a", "durable-1", "", 3600))
    second.accept(Grant("b", "durable-2", "", 3600))
    assert first.forget() == "durable-1"
    assert AccountAccess(GOOGLE, IDENTITY, client, "google-2").forget() == "durable-2"
    assert safe == {}


def test_a_refused_access_is_renewed_before_its_time(safe: dict[str, str]) -> None:
    server = FakeServer()
    access = _access(server)
    access.accept(Grant("vieux", "durable", SCOPES, 3600))
    server.answer(GRANTING, body=_granted(**{"access_token": "neuf"}))
    assert access.token(refused="vieux") == "neuf"
    # L'autre agenda, refusé au même moment, n'en redemande pas un.
    assert access.token(refused="vieux") == "neuf" and len(server.asked) == 1


def test_a_shorter_access_replaces_a_longer_one(safe: dict[str, str]) -> None:
    access = _access(FakeServer())
    access.accept(Grant("a", LONG, SCOPES, 3600))
    access.accept(Grant("b", "court", SCOPES, 3600))
    assert list(safe.values()) == ["court"]


def test_an_access_removed_at_google_is_forgotten(safe: dict[str, str]) -> None:
    server = FakeServer()
    access = _access(server)
    access.accept(Grant("a", "durable", SCOPES, 0))
    access._expires_at = 0.0
    server.answer(GRANTING, 400, {"error": "invalid_grant"})
    with pytest.raises(SignedOutError):
        access.token()
    assert not access.is_signed_in and safe == {}


def test_an_account_connected_before_a_new_permission_must_sign_in_again(
    safe: dict[str, str],
) -> None:
    server = FakeServer()
    access = _access(server)
    access.accept(Grant("a", "durable", SCOPES, 0))
    access._expires_at = 0.0
    server.answer(GRANTING, body=_granted(scope=SCOPES.replace("events", "events.readonly")))
    with pytest.raises(MissingAccessError):
        access.token()
    assert not access.is_signed_in and safe == {}


def test_a_renewal_that_does_not_name_its_permissions_is_accepted(safe: dict[str, str]) -> None:
    server = FakeServer()
    access = _access(server)
    access.accept(Grant("a", "durable", SCOPES, 0))
    access._expires_at = 0.0
    server.answer(GRANTING, body=_granted(access_token="neuf", scope=""))  # noqa: S106 - factice
    assert access.token() == "neuf"


def test_a_breakdown_does_not_sign_out(safe: dict[str, str]) -> None:
    server = FakeServer()
    access = _access(server)
    access.accept(Grant("a", "durable", SCOPES, 0))
    access._expires_at = 0.0
    server.answer(GRANTING, 503, {"error": "backend_error", "detail": "moi@example.com"})
    with pytest.raises(UnavailableError) as caught:
        access.token()
    assert access.is_signed_in and "example" not in str(caught.value)


def test_signing_out_during_a_renewal_wins(safe: dict[str, str]) -> None:
    access: AccountAccess

    def _slow(_request: httpx.Request) -> httpx.Response:
        access.forget()
        return httpx.Response(200, json=_granted())

    transport = httpx.MockTransport(_slow)
    access = AccountAccess(GOOGLE, IDENTITY, lambda: httpx.Client(transport=transport), "google")
    access.accept(Grant("a", "durable", SCOPES, 0))
    access._expires_at = 0.0
    with pytest.raises(SignedOutError):
        access.token()
    assert not access.is_signed_in and safe == {}


def test_the_access_is_given_back() -> None:
    server = FakeServer()
    access = _access(server)
    access.accept(Grant("a", "durable", SCOPES, 3600))
    kept = access.forget()
    assert kept == "durable"
    access.give_back(kept)
    assert server.forms() == [{"token": "durable"}]


# ─── Identité d'Iris ───


def test_identities_are_read_from_a_file_kept_out_of_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    file = tmp_path / "identity.json"
    monkeypatch.setattr(provider_file, "_IDENTITY_FILE", file)
    assert read_identities() == {}
    file.write_text(json.dumps({"google": {"client_id": "a", "client_secret": "b"}}))
    assert read_identities() == {"google": Identity("a", "b")}
    assert "'a'" not in repr(read_identities())
    for broken in ("", "[]", '{"google": {}}', '{"google": 3}'):
        file.write_text(broken)
        assert read_identities() == {}
    assert "client" not in caplog.text


def test_the_identity_file_is_ignored_by_git_and_where_the_package_puts_it() -> None:
    root = Path(__file__).resolve().parent.parent
    assert "accounts/identity.json" in (root / ".gitignore").read_text("utf-8").splitlines()
    assert IDENTITY_FILE == root / "accounts" / "identity.json"


def test_no_cookie_outlives_an_account() -> None:
    """Un seul client sert à tous les comptes : le suivant serait pris pour celui d'avant."""
    question = httpx.Request("GET", "https://contacts.icloud.com/")
    answer = httpx.Response(200, headers={"Set-Cookie": "qui=ada; Path=/"}, request=question)
    network().cookies.extract_cookies(answer)
    assert not list(network().cookies.jar)
