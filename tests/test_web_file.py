"""Tests du téléchargement d'un fichier affiché par le navigateur."""

from __future__ import annotations

import logging
import socket
from collections.abc import Iterator
from threading import Event

import httpx
import pytest

from shared import web_file as web_file_module
from shared.web_file import _client, is_public, web_file, web_pdf
from tests._web_site import use_web_site

_ADDRESS = "https://cours.test/chapitre.pdf"
_LIMIT = 1000


def test_a_file_is_received_in_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    use_web_site(monkeypatch, {_ADDRESS: b"contenu"})
    file = web_file(_ADDRESS, _LIMIT)
    assert file is not None
    assert (file.address, file.data) == (_ADDRESS, b"contenu")


def test_only_a_real_pdf_is_taken_for_one(monkeypatch: pytest.MonkeyPatch) -> None:
    login = "https://cours.test/connexion.pdf"
    use_web_site(monkeypatch, {_ADDRESS: b"%PDF-1.7 ...", login: b"<html>Mot de passe</html>"})
    assert web_pdf(_ADDRESS) == b"%PDF-1.7 ..."
    assert web_pdf(login) is None
    assert web_pdf("https://cours.test/refuse.pdf") is None


def test_a_page_that_is_not_a_pdf_is_left_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    received: list[int] = []

    def drops() -> Iterator[bytes]:
        for n in range(50):
            received.append(n)
            yield b"<!doctype html>"

    use_web_site(monkeypatch, {_ADDRESS: httpx.Response(200, content=drops())})
    assert web_pdf(_ADDRESS) is None
    assert received == [0]


def test_a_redirection_is_followed(monkeypatch: pytest.MonkeyPatch) -> None:
    moved = httpx.Response(302, headers={"Location": "/fichiers/7"})
    use_web_site(monkeypatch, {_ADDRESS: moved, "https://cours.test/fichiers/7": b"ici"})
    file = web_file(_ADDRESS, _LIMIT)
    assert file is not None
    assert (file.address, file.data) == ("https://cours.test/fichiers/7", b"ici")


def test_a_site_that_goes_round_in_circles_is_left(monkeypatch: pytest.MonkeyPatch) -> None:
    again = httpx.Response(302, headers={"Location": _ADDRESS})
    requests = use_web_site(monkeypatch, {_ADDRESS: again})
    assert web_file(_ADDRESS, _LIMIT) is None
    assert len(requests) == 6


def test_a_page_cannot_send_iris_into_the_home_network(monkeypatch: pytest.MonkeyPatch) -> None:
    box = "http://192.168.1.1/reglages"
    moved = httpx.Response(302, headers={"Location": box})
    requests = use_web_site(monkeypatch, {_ADDRESS: moved, box: b"secret"})
    monkeypatch.setattr(web_file_module, "is_public", lambda address: address != box)
    assert web_file(_ADDRESS, _LIMIT) is None
    assert [str(request.url) for request in requests] == [_ADDRESS]


@pytest.mark.parametrize(
    ("address", "is_expected"),
    [
        ("https://93.184.215.14/a.pdf", True),
        ("https://[2606:2800:21f:cb07:6820:80da:af6b:8b2c]/a.pdf", True),
        ("http://127.0.0.1/", False),
        ("http://localhost/", False),
        ("http://192.168.1.1/", False),
        ("http://10.0.0.8:8080/", False),
        ("http://169.254.169.254/latest", False),
        ("http://[::1]/", False),
        ("http://[::ffff:192.168.1.1]/", False),
        ("file:///C:/Windows/win.ini", False),
        ("ftp://93.184.215.14/a.pdf", False),
        ("https://93.184.215.14:99999/", False),
        ("https://", False),
        ("https://[", False),
        ("", False),
    ],
)
def test_only_a_public_site_is_asked(address: str, is_expected: bool) -> None:
    assert is_public(address) is is_expected


def test_a_name_that_also_leads_home_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    found = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, 443)) for host in _TWO_HOSTS]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: found)
    assert not is_public("https://piege.test/")

    def fail(*_: object, **__: object) -> None:
        raise socket.gaierror

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    assert not is_public("https://absent.test/")


_TWO_HOSTS = ("93.184.215.14", "192.168.1.1")


def test_a_file_too_heavy_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    use_web_site(monkeypatch, {_ADDRESS: b"a" * (_LIMIT + 1)})
    assert web_file(_ADDRESS, _LIMIT) is None


def test_a_slow_site_does_not_hold_iris(monkeypatch: pytest.MonkeyPatch) -> None:
    now = iter(range(100))
    monkeypatch.setattr(web_file_module.time, "monotonic", lambda: next(now) * 10.0)
    received: list[int] = []

    def drops() -> Iterator[bytes]:
        for n in range(50):
            received.append(n)
            yield b"a"

    use_web_site(monkeypatch, {_ADDRESS: httpx.Response(200, content=drops())})
    assert web_file(_ADDRESS, _LIMIT) is None
    assert len(received) < 10


def test_nothing_is_asked_once_cancelled(monkeypatch: pytest.MonkeyPatch) -> None:
    requests = use_web_site(monkeypatch, {_ADDRESS: b"contenu"})
    cancelled = Event()
    cancelled.set()
    assert web_file(_ADDRESS, _LIMIT, cancelled) is None
    assert requests == []


def test_a_site_that_does_not_answer_is_not_an_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("https://cours.test/chapitre.pdf")

    monkeypatch.setattr(
        web_file_module, "_client", lambda: httpx.Client(transport=httpx.MockTransport(fail))
    )
    with caplog.at_level(logging.INFO, web_file_module.logger.name):
        assert web_file(_ADDRESS, _LIMIT) is None
    # Ce que lit l'utilisateur ne regarde que lui.
    assert caplog.text and "cours.test" not in caplog.text


_WITH_CONTACT = "Iris/1.0 (https://github.com/Gastonju/iris_agent)"


@pytest.mark.parametrize(
    ("address", "introduction"),
    [
        (_ADDRESS, "Iris/1.0"),
        ("https://fr.wikipedia.org/wiki/Mitose", _WITH_CONTACT),
        ("https://upload.wikimedia.org/a.png", _WITH_CONTACT),
        ("https://wikipedia.org/", _WITH_CONTACT),
        ("https://fauxwikipedia.org/", "Iris/1.0"),
        ("https://wikipedia.org.piege.test/", "Iris/1.0"),
    ],
)
def test_only_wikipedia_is_told_how_to_reach_the_author(
    monkeypatch: pytest.MonkeyPatch, address: str, introduction: str
) -> None:
    requests = use_web_site(monkeypatch, {})
    web_file(address, _LIMIT)
    [request] = requests
    assert request.headers["User-Agent"] == introduction


def test_a_request_never_waits_forever_nor_follows_a_site_blindly() -> None:
    with _client() as client:
        assert client.timeout.read is not None
        assert not client.follow_redirects
