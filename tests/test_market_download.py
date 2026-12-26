"""Tests du téléchargement : aucune adresse piégée, aucun site brusqué, rien sans limite."""

from __future__ import annotations

import http.client
import io
import threading
import urllib.error
import urllib.request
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


class TestRedirections:
    """Une redirection se contrôle avant d'être suivie, pas après."""

    def _follow(self, address: str, *, allowed: bool = True) -> urllib.request.Request | None:
        handler = web._SameSiteRedirects(_HOST, allowed)
        return handler.redirect_request(
            urllib.request.Request(_URL), None, 302, "", _headers(), address
        )

    def test_same_site_is_followed(self) -> None:
        request = self._follow("https://a.fr/y")
        assert request is not None
        assert request.full_url == "https://a.fr/y"

    @pytest.mark.parametrize(
        "address",
        [
            "https://b.fr/y",
            "http://a.fr/y",
            "https://a.fr:8443/y",
            "https://user:pass@a.fr/y",  # pragma: allowlist secret
            "http://169.254.169.254/latest/meta-data",
            "https://localhost/y",
        ],
    )
    def test_other_site_is_refused_before_any_request(self, address: str) -> None:
        with pytest.raises(web.DownloadError, match="adresse refusée"):
            self._follow(address)

    def test_nothing_is_followed_with_a_key(self) -> None:
        assert self._follow("https://a.fr/y", allowed=False) is None

    def test_handler_is_the_one_used_and_allows_few_steps(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        used: list[Any] = []

        def build_opener(*handlers: Any) -> Any:
            used.extend(handlers)
            return SimpleNamespace(open=lambda *_, **__: _Answer(b"a"))

        monkeypatch.setattr(web.urllib.request, "build_opener", build_opener)
        web.download(_URL, _HOST, 100)
        web.download(_URL, _HOST, 100, key="cle")
        assert [type(handler) for handler in used] == [web._SameSiteRedirects] * 2
        assert [handler._allowed for handler in used] == [True, False]
        assert used[0].max_redirections <= 3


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

    @pytest.mark.parametrize("asked_wait", ["", "bientôt", "-5"])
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

    def test_every_request_and_byte_is_counted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _answer(monkeypatch, _error(503), _Answer(b"contenu"))
        web.download(_URL, _HOST, 100)
        assert web.usage() == {_HOST: web.Usage(requests=2, bytes=7)}


def test_key_is_never_in_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    refuse: Callable[[], Exception] = lambda: _error(429, Retry_After="86400")  # noqa: E731
    _answer(monkeypatch, refuse())
    with pytest.raises(web.DownloadError) as caught:
        web.download(_URL, _HOST, 100, key="cle-secrete")
    assert "cle-secrete" not in f"{caught.value!r} {caught.value.__cause__!r}"
