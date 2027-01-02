"""Tests du téléchargement : aucune adresse piégée, aucun site brusqué, rien sans limite."""

from __future__ import annotations

import contextlib
import http.client
import http.server
import io
import threading
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.message import Message
from email.utils import format_datetime
from types import SimpleNamespace
from typing import Any

import pytest

from scripts.market_data import web

_URL, _HOST = "https://a.fr/x", "a.fr"


def _headers(**values: str) -> Message:
    message = Message()
    for name, value in values.items():
        message[name.replace("_", "-")] = value
    return message


class _Answer(io.BytesIO):
    url = _URL

    def __init__(self, content: bytes, **headers: str) -> None:
        super().__init__(content)
        self.headers = _headers(**headers)


@pytest.fixture(autouse=True)
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Attentes demandées, sans vraiment attendre ; compteurs remis à zéro."""
    slept: list[float] = []
    monkeypatch.setattr(web.time, "sleep", slept.append)
    monkeypatch.setattr(web, "_traffic", web._Traffic())
    return slept


def _answer(monkeypatch: pytest.MonkeyPatch, *answers: Any) -> list[urllib.request.Request]:
    """Fait répondre le réseau dans cet ordre : une réponse, ou une erreur."""
    asked: list[urllib.request.Request] = []

    def respond(request: urllib.request.Request, **options: Any) -> Any:
        assert options["timeout"] > 0
        answer = answers[len(asked)]
        asked.append(request)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(
        web.urllib.request, "build_opener", lambda *_: SimpleNamespace(open=respond)
    )
    return asked


def _error(code: int, **headers: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(_URL, code, "", _headers(**headers), None)


class TestAddress:
    """Une adresse lue dans une réponse peut être piégée."""

    @pytest.mark.parametrize(
        "url",
        [
            "http://a.fr/x",
            "https://a.fr:8443/x",
            "https://a.fr:x/x",
            "https://user@a.fr/x",
            "https://user:pass@a.fr/x",  # pragma: allowlist secret
            "https://:pass@a.fr/x",
            "https://b.fr/x",
            "https://a.fr.b.fr/x",
            "https://b.fr#@a.fr",
            "https://127.0.0.1/x",
            "https://[::1]/x",
            "https://169.254.169.254/latest/meta-data",
            "https://localhost/x",
            "file:///etc/passwd",
            "ftp://a.fr/x",
            "//a.fr/x",
            "",
        ],
    )
    def test_anything_but_the_expected_site_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, url: str
    ) -> None:
        asked = _answer(monkeypatch)
        with pytest.raises(web.DownloadError, match="adresse refusée"):
            web.download(url, _HOST, 100)
        assert asked == []

    def test_default_port_and_capital_letters_are_fine(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _answer(monkeypatch, _Answer(b"a"), _Answer(b"b"))
        assert web.download("https://a.fr:443/x", _HOST, 100).read() == b"a"
        assert web.download("https://A.FR/x", _HOST, 100).read() == b"b"


class _Site(http.server.BaseHTTPRequestHandler):
    """Vrai petit site : `/x` renvoie vers `/y`."""

    asked: list[str]

    def do_GET(self) -> None:
        self.asked.append(self.path)
        self.send_response(302 if self.path == "/x" else 200)
        self.send_header("Location", "/y")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_: Any) -> None:
        """N'écrit rien pendant les tests."""


class _Drops(http.server.BaseHTTPRequestHandler):
    """Vrai petit site qui met trois secondes à envoyer soixante octets, l'un après l'autre.

    `/x` envoie les siens en renvoyant vers `/y`, qui répond tout de suite.
    """

    def do_GET(self) -> None:
        self.send_response(302 if self.path == "/x" else 200)
        self.send_header("Location", "/y")
        self.end_headers()
        if self.path == "/y":
            return
        with contextlib.suppress(OSError):
            for _ in range(60):
                self.wfile.write(b"a")
                threading.Event().wait(0.05)

    def log_message(self, *_: Any) -> None:
        """N'écrit rien pendant les tests."""


class TestRedirections:
    """Aucune redirection n'est suivie, même vers le même site, sauf demande contraire."""

    @pytest.mark.parametrize("key", ["", "cle"])
    def test_real_redirection_is_a_refused_answer(
        self, monkeypatch: pytest.MonkeyPatch, key: str
    ) -> None:
        asked: list[str] = []
        handler = type("Handler", (_Site,), {"asked": asked})
        with http.server.HTTPServer(("127.0.0.1", 0), handler) as site:
            threading.Thread(target=site.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{site.server_port}/x"
            # Un site local n'a pas de certificat : seul ce contrôle-là est levé.
            monkeypatch.setattr(web, "_check_address", lambda *_: None)
            with pytest.raises(web.DownloadError, match="réponse 302"):
                web.download(url, "127.0.0.1", 100, key=key)
            site.shutdown()
        assert asked == ["/x"]

    @pytest.mark.parametrize(
        "address",
        [
            "https://a.fr/y",
            "https://b.fr/y",
            "http://a.fr/y",
            "https://a.fr:8443/y",
            "https://user:pass@a.fr/y",  # pragma: allowlist secret
            "http://169.254.169.254/latest/meta-data",
            "https://localhost/y",
        ],
    )
    def test_no_address_is_ever_followed(self, address: str) -> None:
        request = urllib.request.Request(_URL)
        followed: Any = web._NoRedirect().redirect_request(  # type: ignore[func-returns-value]
            request, None, 302, "", _headers(), address
        )
        assert followed is None

    @pytest.mark.parametrize("key", ["", "cle"])
    def test_handler_is_the_one_used(self, monkeypatch: pytest.MonkeyPatch, key: str) -> None:
        used: list[Any] = []

        def build_opener(*handlers: Any) -> Any:
            used.extend(handlers)
            return SimpleNamespace(open=lambda *_, **__: _Answer(b"a"))

        monkeypatch.setattr(web.urllib.request, "build_opener", build_opener)
        web.download(_URL, _HOST, 100, key=key)
        assert used == [web._NoRedirect]

    def test_a_site_that_redirects_to_itself_is_followed_once(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """L'agence américaine de l'énergie renvoie vers une adresse signée du même site."""
        asked: list[str] = []
        handler = type("Handler", (_Site,), {"asked": asked})
        with http.server.HTTPServer(("127.0.0.1", 0), handler) as site:
            threading.Thread(target=site.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{site.server_port}/x"
            monkeypatch.setattr(web, "_check_address", lambda *_: None)
            web.download(url, "127.0.0.1", 100, redirects_to_itself=True)
            site.shutdown()
        assert asked == ["/x", "/y"]
        assert web.usage()["127.0.0.1"].requests == 2

    @pytest.mark.parametrize(
        "address",
        [
            "https://b.fr/y",
            "http://a.fr/y",
            "https://a.fr:8443/y",
            "https://user:pass@a.fr/y",  # pragma: allowlist secret
            "http://169.254.169.254/latest/meta-data",
        ],
    )
    def test_even_then_no_other_site_is_reached(self, address: str) -> None:
        request = urllib.request.Request("https://a.fr/x")
        handler = web._RedirectToItself("a.fr")
        with pytest.raises(web.DownloadError):
            handler.redirect_request(request, io.BytesIO(), 302, "", _headers(), address)
        followed = handler.redirect_request(
            request, io.BytesIO(), 302, "", _headers(), "https://a.fr/y?signature=1"
        )
        assert followed is not None and followed.full_url == "https://a.fr/y?signature=1"


class TestLimits:
    """Un fichier trop gros ou coupé ne passe pas."""

    def test_announced_size_is_enough_to_refuse(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answer = _Answer(b"abc", Content_Length="1000")
        _answer(monkeypatch, answer)
        with pytest.raises(web.DownloadError, match="trop gros"):
            web.download(_URL, _HOST, 100)
        assert answer.closed

    def test_real_size_counts_even_if_the_announced_one_lies(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _answer(monkeypatch, _Answer(b"a" * 200, Content_Length="10"))
        with pytest.raises(web.DownloadError, match="trop gros"):
            web.download(_URL, _HOST, 100)

    def test_a_site_that_trickles_is_given_up(self, monkeypatch: pytest.MonkeyPatch) -> None:
        moments = iter([0.0, 0.0, web._LONGEST_DOWNLOAD_S - 1.0, web._LONGEST_DOWNLOAD_S + 1.0])
        monkeypatch.setattr(web, "_CHUNK_BYTES", 1)
        monkeypatch.setattr(web.time, "monotonic", lambda: next(moments))
        asked = _answer(monkeypatch, _Answer(b"contenu"))
        with pytest.raises(web.DownloadError, match="trop lent"):
            web.download(_URL, _HOST, 100)
        # Le redemander prendrait autant de temps.
        assert len(asked) == 1

    def test_a_real_site_that_sends_drop_by_drop_does_not_hold_the_night(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Attendre un morceau entier avant de regarder l'heure laisserait passer la limite."""
        monkeypatch.setattr(web, "_check_address", lambda *_: None)
        monkeypatch.setattr(web, "_LONGEST_DOWNLOAD_S", 0.2)
        with http.server.HTTPServer(("127.0.0.1", 0), _Drops) as site:
            threading.Thread(target=site.serve_forever, daemon=True).start()
            start = time.monotonic()
            with pytest.raises(web.DownloadError, match="trop lent"):
                web.download(f"http://127.0.0.1:{site.server_port}/", "127.0.0.1", 1_000)
            assert time.monotonic() - start < 1.5
            site.shutdown()

    def test_what_comes_with_a_redirection_is_never_read(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Rien n'en borne la taille ni la durée."""
        monkeypatch.setattr(web, "_check_address", lambda *_: None)
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Drops) as site:
            threading.Thread(target=site.serve_forever, daemon=True).start()
            start = time.monotonic()
            url = f"http://127.0.0.1:{site.server_port}/x"
            assert web.download(url, "127.0.0.1", 100, redirects_to_itself=True).read() == b""
            assert time.monotonic() - start < 1.5
            site.shutdown()

    def test_a_site_too_slow_twice_is_left_alone_for_the_night(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Euronext donne treize fichiers : à trente minutes chacun, la nuit serait coupée."""
        asked = _answer(monkeypatch, *(_Answer(b"contenu") for _ in range(3)))
        with monkeypatch.context() as slow:
            slow.setattr(web, "_LONGEST_DOWNLOAD_S", -1)
            for _ in range(2):
                with pytest.raises(web.DownloadError, match="trop lent"):
                    web.download(_URL, _HOST, 100)
        with pytest.raises(web.DownloadError, match="trop lent"):
            web.download(_URL, _HOST, 100)
        assert len(asked) == 2
        # Les autres sites n'y sont pour rien.
        with pytest.raises(web.DownloadError, match="adresse refusée, b.fr attendu"):
            web.download("https://b.fr/x", "b.fr", 100)
        assert len(asked) == 3

    def test_truncated_file_is_asked_again(self, monkeypatch: pytest.MonkeyPatch) -> None:
        cut, whole = _Answer(b"con", Content_Length="7"), _Answer(b"contenu", Content_Length="7")
        asked = _answer(monkeypatch, cut, whole)
        assert web.download(_URL, _HOST, 100).read() == b"contenu"
        assert len(asked) == 2


class TestPatience:
    """Quelques essais, de plus en plus espacés, et jamais sans fin."""

    def test_waits_grow(self, monkeypatch: pytest.MonkeyPatch, waits: list[float]) -> None:
        breakdowns = [TimeoutError(), _error(503), http.client.IncompleteRead(b"")]
        _answer(monkeypatch, *breakdowns, _Answer(b"a"))
        assert web.download(_URL, _HOST, 100).read() == b"a"
        assert waits == [5, 10, 20]

    def test_wait_asked_by_the_site_is_respected(
        self, monkeypatch: pytest.MonkeyPatch, waits: list[float]
    ) -> None:
        _answer(monkeypatch, _error(429, Retry_After="42"), _Answer(b"a"))
        web.download(_URL, _HOST, 100)
        assert waits == [42]

    def test_wait_can_be_a_date(self, monkeypatch: pytest.MonkeyPatch, waits: list[float]) -> None:
        moment = format_datetime(datetime.now(UTC) + timedelta(seconds=60), usegmt=True)
        _answer(monkeypatch, _error(503, Retry_After=moment), _Answer(b"a"))
        web.download(_URL, _HOST, 100)
        assert 55 <= waits[0] <= 60

    @pytest.mark.parametrize(
        "asked_wait", ["", "bientôt", "-5", f"Fri, 31 Dec {'9' * 20} 23:59:59 GMT"]
    )
    def test_unreadable_wait_changes_nothing(
        self, monkeypatch: pytest.MonkeyPatch, waits: list[float], asked_wait: str
    ) -> None:
        _answer(monkeypatch, _error(429, Retry_After=asked_wait), _Answer(b"a"))
        web.download(_URL, _HOST, 100)
        assert waits == [5]

    def test_too_long_a_wait_stops_at_once(
        self, monkeypatch: pytest.MonkeyPatch, waits: list[float]
    ) -> None:
        asked = _answer(monkeypatch, _error(429, Retry_After="86400"))
        with pytest.raises(web.DownloadError, match="attendre 86400 secondes"):
            web.download(_URL, _HOST, 100)
        assert (len(asked), waits) == (1, [])


class TestPace:
    """La SEC bloque l'adresse d'un programme qui demande trop vite."""

    def test_sec_gets_at_most_five_requests_per_second_from_all_tasks(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        turns: list[float] = []
        monkeypatch.setattr(web.time, "monotonic", lambda: 100.0)
        monkeypatch.setattr(web.time, "sleep", turns.append)
        traffic = web._Traffic()
        tasks = [
            threading.Thread(target=lambda: [traffic.wait_turn("www.sec.gov") for _ in range(5)])
            for _ in range(4)
        ]
        for task in tasks:
            task.start()
        for task in tasks:
            task.join()
        assert sorted(turns) == pytest.approx([0.2 * n for n in range(1, 20)])

    def test_other_sites_do_not_wait_for_it(self, waits: list[float]) -> None:
        traffic = web._Traffic()
        traffic.wait_turn("www.sec.gov")
        traffic.wait_turn(_HOST)
        traffic.wait_turn(_HOST)
        assert waits == []

    def test_the_energy_agency_never_gets_two_requests_in_a_second(
        self, monkeypatch: pytest.MonkeyPatch, waits: list[float]
    ) -> None:
        """Ses conditions l'interdisent. Son renvoi vers une adresse signée compte aussi."""
        monkeypatch.setattr(web.time, "monotonic", lambda: 100.0)
        site = "ir.eia.gov"
        web._traffic.wait_turn(site)
        web._RedirectToItself(site).redirect_request(
            urllib.request.Request(f"https://{site}/x"),
            io.BytesIO(),
            302,
            "",
            _headers(),
            f"https://{site}/x?signature=1",
        )
        web._traffic.wait_turn(site)
        assert waits == [2, 4]

    def test_every_request_and_byte_is_counted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _answer(monkeypatch, _error(503), _Answer(b"contenu"))
        web.download(_URL, _HOST, 100)
        assert web.usage() == {_HOST: web.Usage(requests=2, bytes=7)}


@pytest.mark.parametrize(
    ("compression", "header"),
    # Au début d'une archive LZMA, la taille d'un dictionnaire : abîmée, elle prendrait des Go.
    [
        (zipfile.ZIP_STORED, 0),
        (zipfile.ZIP_DEFLATED, 0),
        (zipfile.ZIP_BZIP2, 0),
        (zipfile.ZIP_LZMA, 9),
    ],
)
def test_every_error_of_a_damaged_archive_is_known(compression: int, header: int) -> None:
    """Une seule oubliée arrête toute la nuit : chaque octet est abîmé, l'un après l'autre."""
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", compression) as archive:
        archive.writestr("a.csv", "jour;cours\n" * 20)
    whole = file.getvalue()
    start, end = whole.index(b"a.csv") + len("a.csv") + header, whole.index(b"PK\x01\x02")
    refused = 0
    for place in range(start, end):
        damaged = bytearray(whole)
        damaged[place] ^= 0b0100_0000
        with zipfile.ZipFile(io.BytesIO(damaged)) as archive:
            try:
                archive.read("a.csv")
            except web.DAMAGED_ARCHIVE:
                refused += 1
    assert refused > (end - start) / 2


def test_key_is_never_in_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    refuse: Callable[[], Exception] = lambda: _error(429, Retry_After="86400")  # noqa: E731
    _answer(monkeypatch, refuse())
    with pytest.raises(web.DownloadError) as caught:
        web.download(_URL, _HOST, 100, key="cle-secrete")
    assert "cle-secrete" not in f"{caught.value!r} {caught.value.__cause__!r}"


@pytest.mark.parametrize(
    ("url", "expected"),
    [(_URL, f"{_URL}?api_key=cl%C3%A9+a"), (f"{_URL}?b=1", f"{_URL}?b=1&api_key=cl%C3%A9+a")],
)
def test_key_in_the_address_when_the_site_wants_it_there(
    monkeypatch: pytest.MonkeyPatch, url: str, expected: str
) -> None:
    asked = _answer(monkeypatch, _Answer(b"ok"))
    web.download(url, _HOST, 100, key="clé a", key_parameter="api_key")
    assert asked[0].full_url == expected
    assert not asked[0].has_header("Authorization")


@pytest.mark.parametrize(
    "failures",
    [
        lambda: [_error(401)],
        lambda: [_error(500)] * web._ATTEMPTS,
        lambda: [urllib.error.URLError("hors ligne")] * web._ATTEMPTS,
        lambda: [_Answer(b"x" * 101)],
    ],
    ids=["refusée", "en panne", "hors ligne", "trop grand"],
)
def test_key_in_the_address_is_never_written(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failures: Callable[[], list[Any]],
) -> None:
    # Dans une variable : une trace d'erreur recopie la ligne du test elle-même.
    hidden = "cle-secrete"
    caplog.set_level("DEBUG")
    _answer(monkeypatch, *failures())
    with pytest.raises(web.DownloadError) as caught:
        web.download(_URL, _HOST, 100, key=hidden, key_parameter="api_key")
    said = "".join(traceback.format_exception(caught.value))
    assert hidden not in said + caplog.text
    assert hidden not in repr(web.usage())
