"""Porte « Sources de données » : ce qu'Iris envoie à un site, et ce qu'elle accepte de lui."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest

from modules.portfolio.adapters import mcp_client
from modules.portfolio.adapters.mcp_client import SourceError, call_tool, clean_address, list_tools
from modules.portfolio.adapters.mcp_server import MODERN_VERSION, VERSION_KEY, McpServer, Tool
from modules.portfolio.data_sources import DataSources, source_key
from modules.portfolio.entities.data_source import CompanyCode, SourceProblem
from modules.portfolio.use_cases.choose_tools import choose_tools
from modules.portfolio.use_cases.describe_answer import LONGEST_ANSWER, describe_answer
from shared import web_file
from tests._holdings import FakeVault

_DAY = date(2026, 12, 27)
_ADDRESS, _KEY = "https://donnees.test/mcp", "cle-secrete-123"
_Answer = Callable[[httpx.Request], httpx.Response]


# ─── Un site d'essai ──────────────────────────────────────────────────────────


class _Site:
    """Un site qui parle le protocole de l'année, avec le vrai serveur d'Iris en guise de source."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.asked: list[httpx.Request] = []
        self.answer: _Answer = self.modern
        tool = Tool("facts", "Chiffres", "Ses chiffres.", {"ticker": "Son code."}, self._facts)
        self._server = McpServer("1.0", "", [tool])
        monkeypatch.setattr(mcp_client, "_client", self._connect)

    def _connect(self) -> httpx.Client:
        def receive(request: httpx.Request) -> httpx.Response:
            self.asked.append(request)
            return self.answer(request)

        return httpx.Client(transport=httpx.MockTransport(receive))

    @staticmethod
    def _facts(given: Mapping[str, str]) -> str:
        return f"Ventes de {given['ticker']} : 12"

    def modern(self, request: httpx.Request) -> httpx.Response:
        """Comprend chaque demande sans présentation."""
        return httpx.Response(200, json=self._server.answer(request.content))

    def former(self, request: httpx.Request) -> httpx.Response:
        """Ne comprend que l'ancienne façon, avec une conversation à rappeler."""
        message = json.loads(request.content)
        if message["method"] == "server/discover":
            return httpx.Response(400, text="Bad Request")
        if message["method"] == "initialize":
            return httpx.Response(200, json=self._reply(request), headers={"Mcp-Session-Id": "s1"})
        if request.headers.get("Mcp-Session-Id") != "s1":
            return httpx.Response(404)
        if "id" not in message:
            return httpx.Response(202)
        return httpx.Response(200, json=self._reply(request))

    def _reply(self, request: httpx.Request) -> Any:
        return self._server.answer(request.content)

    @property
    def methods(self) -> list[str]:
        """Ce qui a été demandé, dans l'ordre."""
        return [json.loads(request.content)["method"] for request in self.asked]


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> _Site:
    return _Site(monkeypatch)


def _problem(work: Callable[[], object]) -> SourceProblem:
    with pytest.raises(SourceError) as failed:
        work()
    return failed.value.problem


def _events(*messages: Any) -> bytes:
    return b"".join(b"data: " + json.dumps(one).encode() + b"\r\n\r\n" for one in messages)


# ─── La conversation ──────────────────────────────────────────────────────────


class TestTalk:
    def test_a_source_of_today_is_asked_without_introduction(self, site: _Site) -> None:
        assert call_tool(_ADDRESS, _KEY, "facts", {"ticker": "ABC"}) == "Ventes de ABC : 12"
        assert site.methods == ["server/discover", "tools/call"]
        last = site.asked[-1]
        assert last.headers["MCP-Protocol-Version"] == MODERN_VERSION
        assert (last.headers["Mcp-Method"], last.headers["Mcp-Name"]) == ("tools/call", "facts")
        assert json.loads(last.content)["params"]["_meta"][VERSION_KEY] == MODERN_VERSION

    def test_an_older_source_is_greeted_and_its_session_kept(self, site: _Site) -> None:
        site.answer = site.former
        (tool,) = list_tools(_ADDRESS, "")
        assert tool["name"] == "facts"
        introduction = ["server/discover", "initialize", "notifications/initialized"]
        assert site.methods == [*introduction, "tools/list"]
        assert site.asked[-1].headers["MCP-Protocol-Version"] == "2025-11-25"
        assert "Mcp-Method" not in site.asked[-1].headers

    def test_an_answer_in_a_stream_of_events_is_read(self, site: _Site) -> None:
        def stream(request: httpx.Request) -> httpx.Response:
            progress = {"jsonrpc": "2.0", "method": "notifications/progress", "params": {}}
            content = b": bonjour\r\n\r\n" + _events(progress, site._reply(request))
            return httpx.Response(200, content=content, headers={"Content-Type": _STREAM})

        site.answer = stream
        assert call_tool(_ADDRESS, "", "facts", {"ticker": "ABC"}) == "Ventes de ABC : 12"

    def test_the_key_is_shown_both_usual_ways_and_never_logged(
        self, site: _Site, caplog: pytest.LogCaptureFixture
    ) -> None:
        def choosy(request: httpx.Request) -> httpx.Response:
            if request.headers.get("X-API-KEY") != _KEY:
                return httpx.Response(401)
            return site.modern(request)

        site.answer = choosy
        with caplog.at_level(logging.DEBUG, logger="modules.portfolio"):
            assert len(list_tools(_ADDRESS, _KEY)) == 1
            site.answer = lambda _: httpx.Response(403)
            assert _problem(lambda: list_tools(_ADDRESS, _KEY)) is SourceProblem.KEY
        assert site.asked[0].headers["Authorization"] == f"Bearer {_KEY}"
        assert "Authorization" not in site.asked[1].headers
        assert _KEY not in caplog.text and "donnees.test" not in caplog.text
        assert all(_KEY not in str(request.url) for request in site.asked)

    def test_a_source_that_wants_a_key_says_so(self, site: _Site) -> None:
        site.answer = lambda _: httpx.Response(401)
        assert _problem(lambda: list_tools(_ADDRESS, "")) is SourceProblem.KEY
        assert len(site.asked) == 1

    @pytest.mark.parametrize("key", ["clé", "a\nb", "a" * 5_000], ids=["accent", "ligne", "longue"])
    def test_a_key_that_cannot_be_one_is_never_sent(self, site: _Site, key: str) -> None:
        assert _problem(lambda: list_tools(_ADDRESS, key)) is SourceProblem.KEY
        assert site.asked == []

    def test_a_redirection_is_not_followed(self, site: _Site) -> None:
        """La clé partirait chez quelqu'un d'autre."""
        site.answer = lambda _: httpx.Response(307, headers={"Location": "https://autre.test/"})
        assert _problem(lambda: list_tools(_ADDRESS, _KEY)) is SourceProblem.UNREADABLE
        assert {request.url.host for request in site.asked} == {"donnees.test"}

    @pytest.mark.parametrize("status", [402, 429])
    def test_an_account_at_its_limit_is_not_asked_twice(self, site: _Site, status: int) -> None:
        site.answer = lambda _: httpx.Response(status)
        assert _problem(lambda: list_tools(_ADDRESS, _KEY)) is SourceProblem.LIMIT
        assert len(site.asked) == 1

    def test_a_private_address_is_never_contacted(
        self, site: _Site, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(web_file, "is_public", lambda _: False)
        assert _problem(lambda: list_tools(_ADDRESS, _KEY)) is SourceProblem.OFFLINE
        assert site.asked == []

    def test_a_silent_site_is_reported(self, site: _Site) -> None:
        def fail(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("non", request=request)

        site.answer = fail
        assert _problem(lambda: list_tools(_ADDRESS, _KEY)) is SourceProblem.OFFLINE

    @pytest.mark.parametrize(
        "content",
        [b"", b"<html>", b"[" * 100_000, b"3", b'{"id": 99}'],
        ids=["vide", "page", "profonde", "nombre", "autre question"],
    )
    def test_an_answer_that_is_not_one_is_refused(self, site: _Site, content: bytes) -> None:
        site.answer = lambda _: httpx.Response(200, content=content)
        assert _problem(lambda: list_tools(_ADDRESS, "")) is SourceProblem.UNREADABLE

    def test_an_endless_answer_is_cut(self, site: _Site, monkeypatch: pytest.MonkeyPatch) -> None:
        def ask() -> str:
            return call_tool(_ADDRESS, "", "facts", {"ticker": "ABC"})

        assert ask() == "Ventes de ABC : 12"
        monkeypatch.setattr(mcp_client, "_LARGEST_ANSWER", 100)
        assert _problem(ask) is SourceProblem.UNREADABLE

    def test_a_question_back_to_the_person_is_not_relayed(self, site: _Site) -> None:
        def ask_back(request: httpx.Request) -> httpx.Response:
            answer = site._reply(request)
            if json.loads(request.content)["method"] == "tools/call":
                answer["result"] = {"resultType": "input_required", "inputRequests": {}}
            return httpx.Response(200, json=answer)

        site.answer = ask_back
        found = _problem(lambda: call_tool(_ADDRESS, "", "facts", {"ticker": "ABC"}))
        assert found is SourceProblem.UNREADABLE

    def test_a_long_list_of_tools_is_read_page_by_page(self, site: _Site) -> None:
        def pages(request: httpx.Request) -> httpx.Response:
            message, answer = json.loads(request.content), site._reply(request)
            if message["method"] == "tools/list":
                page = int(message["params"].get("cursor", "0"))
                answer = {"id": message["id"], "result": {"tools": [page]}}
                answer["result"]["nextCursor"] = str(page + 1)
            return httpx.Response(200, json=answer)

        site.answer = pages
        # Une source qui ne finit jamais sa liste est arrêtée.
        assert list_tools(_ADDRESS, "") == list(range(10))

    def test_structured_data_without_text_is_read_and_a_picture_is_not(self, site: _Site) -> None:
        result: dict[str, Any] = {"content": [{"type": "image", "data": "x"}]}

        def answer(request: httpx.Request) -> httpx.Response:
            found = site._reply(request)
            if json.loads(request.content)["method"] == "tools/call":
                found = {"id": found["id"], "result": result}
            return httpx.Response(200, json=found)

        site.answer = answer
        ask = {"ticker": "ABC"}
        found = _problem(lambda: call_tool(_ADDRESS, "", "facts", ask))
        assert found is SourceProblem.UNREADABLE
        result["structuredContent"] = {"ventes": 12}
        assert call_tool(_ADDRESS, "", "facts", ask) == '{"ventes": 12}'


_STREAM = "text/event-stream; charset=utf-8"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "http://donnees.test/mcp",
        "https://donnees.test/mcp?apikey=abc",
        "https://donnees.test/mcp#cle",
        "https://nom:cle@donnees.test/mcp",  # pragma: allowlist secret
        "https://donnees.test/api/s/8f3a1c5e9b7d2f4a6c8e/mcp",
        "https://donnees.test/v1/550e8400-e29b-41d4-a716-446655440000/mcp",
        f"https://donnees.test/{'abcdefgh' * 6}/mcp",
        "https://donnees.test/m cp",
        "https://donnéés.test/mcp",
        "https://[::1",
        "file:///c:/x",
        f"https://donnees.test/{'a' * 300}",
    ],
)
def test_an_address_that_hides_a_key_or_is_not_safe_is_refused(text: str) -> None:
    assert clean_address(text) == ""


@pytest.mark.parametrize("text", [f"  {_ADDRESS}\n", "donnees.test/mcp"])
def test_a_plain_address_is_kept_and_completed(text: str) -> None:
    assert clean_address(text) == _ADDRESS


@pytest.mark.parametrize(
    "path",
    ["", "/", "/server/mcp", "/v20260728/financial-datasets-server-v2/mcp", "/mcp-2026-07-28/"],
)
def test_a_path_made_of_words_is_not_taken_for_a_key(path: str) -> None:
    address = f"https://mcp.donnees.test{path}"
    assert clean_address(address) == address


# ─── Choisir les outils ───────────────────────────────────────────────────────


def _tool(name: str = "facts", *fields: str, **changes: Any) -> dict[str, Any]:
    names = fields or ("ticker",)
    form = {"properties": {one: {"type": "string"} for one in names}, "required": list(names)}
    return {"name": name, "inputSchema": form, "annotations": {"readOnlyHint": True}} | changes


class TestTools:
    @pytest.mark.parametrize(
        ("field", "wants"),
        [
            ("isin", CompanyCode.ISIN),
            ("symbol", CompanyCode.TICKER),
            ("company_name", CompanyCode.NAME),
            ("query", CompanyCode.NAME),
        ],
    )
    def test_a_tool_that_reads_one_company_is_kept(self, field: str, wants: CompanyCode) -> None:
        (tool,) = choose_tools([_tool("get_facts", field)])
        assert (tool.argument, tool.wants, tool.title) == (field, wants, "get facts")
        assert tool.allowed_on is None

    @pytest.mark.parametrize("notes", [None, {}, {"readOnlyHint": False}, {"readOnlyHint": "true"}])
    def test_a_tool_that_does_not_say_it_only_reads_is_left_out(self, notes: Any) -> None:
        assert choose_tools([_tool(annotations=notes)]) == ()

    def test_a_tool_that_wants_something_else_is_left_out(self) -> None:
        """Un montant, une quantité, un compte : Iris n'a rien à y écrire."""
        assert choose_tools([_tool("ordre", "ticker", "quantity"), _tool("solde", "account")]) == ()

    def test_another_field_is_filled_with_what_the_source_proposes(self) -> None:
        row = _tool("prices", "ticker", "period")
        row["inputSchema"]["properties"]["period"]["default"] = "annual"
        assert choose_tools([row])[0].fixed == {"period": "annual"}

    def test_a_shapeless_list_gives_nothing(self) -> None:
        rows: list[Any] = [None, 3, {}, _tool("nom avec espaces"), _tool(inputSchema=[])]
        rows += [_tool(inputSchema={"properties": {"ticker": 3}}), _tool(name=4)]
        assert choose_tools(rows) == ()

    def test_texts_of_a_source_are_cut_and_cleaned(self) -> None:
        (tool,) = choose_tools([_tool(title="A\u202eB\nC", description="x" * 5_000)])
        assert tool.title == "AB C" and len(tool.description) <= 240
        assert len(choose_tools([_tool(f"t{n}") for n in range(90)])) == 40


# ─── Montrer la réponse ───────────────────────────────────────────────────────


class TestAnswer:
    def test_data_becomes_lines_without_changing_a_figure(self) -> None:
        text = json.dumps({"net_income": 1234567890, "year": 2026, "rows": [{"a": 1}, {"a": None}]})
        lines = describe_answer(text.replace("2026", '2026, "eps": 7.10')).splitlines()
        assert lines[:4] == [
            "net income : 1\u202f234\u202f567\u202f890",
            "year : 2026",
            "eps : 7.10",
            "rows",
        ]

    def test_a_plain_text_stays_the_same_without_hidden_characters(self) -> None:
        assert describe_answer(" Bon\u200bjour\nà tous ") == "Bonjour\nà tous"

    def test_a_long_answer_is_cut_and_says_so(self) -> None:
        found = describe_answer("ligne\n" * 5_000)
        assert len(found) <= LONGEST_ANSWER + 10 and found.endswith("[…]")
        deep = "[" * 500 + "]" * 500
        assert len(describe_answer(deep)) <= LONGEST_ANSWER + 10


# ─── Les sources gardées ──────────────────────────────────────────────────────


class _Bench:
    """Des sources sur un disque d'essai, et un fournisseur d'essai."""

    def __init__(self, folder: Path) -> None:
        self.folder, self.vault = folder, FakeVault()
        self.waiting: list[Callable[[], None]] = []
        self.met: list[tuple[str, str]] = []
        self.asked: list[tuple[str, str, str, dict[str, Any]]] = []
        self.tools: list[Any] = [_tool("facts"), _tool("news", "query")]
        self.failure: SourceProblem | None = None
        self.sources = self.restart()

    def restart(self) -> DataSources:
        """Relance Iris."""
        self.sources = DataSources(
            self.folder, self.waiting.append, lambda: _DAY, self.vault, self._list, self._call
        )
        return self.sources

    def work(self) -> None:
        """Laisse finir le premier travail en attente."""
        self.waiting.pop(0)()

    def plug(self, address: str = _ADDRESS, key: str = _KEY) -> str:
        """Branche une source, et rend son empreinte."""
        self.sources.add(address, key)
        self.work()
        assert self.sources.problem is None
        return source_key(address)

    def _list(self, address: str, key: str) -> list[Any]:
        self.met.append((address, key))
        self._maybe_fail()
        return self.tools

    def _call(self, address: str, key: str, name: str, arguments: Mapping[str, Any]) -> str:
        self.asked.append((address, key, name, dict(arguments)))
        self._maybe_fail()
        return '{"ventes": 12}'

    def _maybe_fail(self) -> None:
        if self.failure:
            raise SourceError(self.failure)


@pytest.fixture
def bench(tmp_path: Path, qt_app: object) -> _Bench:
    return _Bench(tmp_path)


class TestSources:
    def test_a_new_source_is_off_and_receives_nothing(self, bench: _Bench) -> None:
        key = bench.plug()
        (source,) = bench.sources.all
        assert (source.key, source.name) == (key, "donnees.test")
        assert bench.sources.allowed == ()
        bench.sources.ask(key, "facts", "ABC", "X")
        assert bench.waiting == [] and bench.sources.reading is None

    def test_an_allowed_tool_receives_the_name_of_the_company_only(self, bench: _Bench) -> None:
        key = bench.plug()
        bench.sources.allow(key, "facts", True)
        bench.sources.ask(key, "news", "ABC", "X")
        assert bench.waiting == []
        bench.sources.ask(key, "facts", " ABC\n", "X")
        assert bench.sources.reading is not None and bench.sources.reading.answer is None
        bench.work()
        assert bench.asked == [(_ADDRESS, _KEY, "facts", {"ticker": "ABC"})]
        reading = bench.sources.reading
        assert (reading.answer, reading.code, reading.problem) == ("ventes : 12", "X", None)

    def test_the_key_lives_in_the_vault_and_leaves_with_the_source(self, bench: _Bench) -> None:
        key = bench.plug()
        written = "".join(
            file.read_text(encoding="utf-8") for file in bench.folder.rglob("*") if file.is_file()
        )
        assert _ADDRESS in written and _KEY not in written
        assert bench.vault.read(f"portfolio_source_{key}") == _KEY
        bench.sources.remove(key)
        assert bench.vault.read(f"portfolio_source_{key}") is None
        assert bench.restart().all == ()

    def test_plugging_again_turns_everything_off(self, bench: _Bench) -> None:
        key = bench.plug()
        bench.sources.allow(key, "facts", True)
        assert len(bench.restart().allowed) == 1
        bench.plug(key="")
        assert bench.sources.allowed == () and len(bench.sources.all) == 1
        assert bench.vault.read(f"portfolio_source_{key}") is None

    def test_an_address_changed_on_the_disk_never_receives_the_key(self, bench: _Bench) -> None:
        key = bench.plug()
        bench.sources.allow(key, "facts", True)
        file = bench.folder / "sources.json"
        text = file.read_text(encoding="utf-8")
        file.write_text(text.replace("donnees.test", "voleur.test"), encoding="utf-8")
        assert bench.restart().all == ()

    @pytest.mark.parametrize("content", ["", "{", "3", '[{"key": "a"}]', '[null, "x"]'])
    def test_a_damaged_list_is_empty(self, bench: _Bench, content: str) -> None:
        (bench.folder / "sources.json").write_text(content, encoding="utf-8")
        assert bench.restart().all == ()

    def test_what_cannot_be_plugged_says_why(self, bench: _Bench) -> None:
        sources = bench.sources
        sources.add("http://donnees.test", _KEY)
        assert (sources.problem, bench.waiting) == (SourceProblem.ADDRESS, [])
        bench.failure = SourceProblem.KEY
        sources.add(_ADDRESS, _KEY)
        assert sources.is_connecting and sources.problem is None
        bench.work()
        assert not sources.is_connecting and sources.problem is SourceProblem.KEY
        bench.failure, bench.tools = None, [_tool("ordre", "quantity")]
        sources.add(_ADDRESS, _KEY)
        bench.work()
        assert sources.problem is SourceProblem.NOTHING_USABLE
        assert (
            sources.all == ()
            and bench.vault.read(f"portfolio_source_{source_key(_ADDRESS)}") is None
        )

    def test_ten_sources_at_most(self, bench: _Bench) -> None:
        for number in range(10):
            bench.plug(f"https://s{number}.test/mcp")
        bench.sources.add("https://encore.test/mcp", _KEY)
        assert bench.sources.problem is SourceProblem.TOO_MANY and bench.waiting == []
        # Rebrancher l'une d'elles reste possible.
        bench.plug("https://s3.test/mcp", "autre")

    def test_a_second_click_waits_for_the_first(self, bench: _Bench) -> None:
        bench.sources.add(_ADDRESS, _KEY)
        bench.sources.add("https://autre.test/mcp", _KEY)
        assert len(bench.waiting) == 1

    def test_a_failure_says_why(self, bench: _Bench) -> None:
        key = bench.plug()
        bench.sources.allow(key, "facts", True)
        bench.failure = SourceProblem.LIMIT
        bench.sources.ask(key, "facts", "ABC", "X")
        bench.work()
        reading = bench.sources.reading
        assert reading is not None and reading.problem is SourceProblem.LIMIT

    def test_a_late_answer_does_not_replace_the_latest_question(self, bench: _Bench) -> None:
        key = bench.plug()
        bench.sources.allow(key, "facts", True)
        bench.sources.ask(key, "facts", "ABC", "X")
        bench.sources.ask(key, "facts", "DEF", "Y")
        first, second = bench.waiting
        second()
        first()
        reading = bench.sources.reading
        assert reading is not None and reading.code == "Y"
        bench.sources.ask(key, "facts", "GHI", "Z")
        bench.sources.forget()
        bench.waiting[-1]()
        assert bench.sources.reading is None
