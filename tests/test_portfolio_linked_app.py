"""Porte « Claude lit Iris » : le protocole, les accords, et ce qui ne sort jamais du PC."""

from __future__ import annotations

import io
import json
import re
import sys
import zipfile
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

import iris_mcp
from modules.portfolio.adapters.claude_bundle import link_command, settings_text, write_bundle
from modules.portfolio.adapters.company_feed import CompanyFeed
from modules.portfolio.adapters.holdings_feeds import HoldingsFeeds
from modules.portfolio.adapters.holdings_file import HoldingsFile
from modules.portfolio.adapters.mcp_server import (
    CAPABILITIES_KEY,
    MODERN_VERSION,
    VERSION_KEY,
    McpServer,
    Tool,
    ToolRefusal,
)
from modules.portfolio.adapters.securities_feed import SecuritiesFeed
from modules.portfolio.claude_link import ClaudeLink, LinkPermissions
from modules.portfolio.entities.currency import Currency
from modules.portfolio.iris_tools import INSTRUCTIONS, NOT_ALLOWED, IrisTools, Sources, Writers
from modules.portfolio.iris_tools import Permission as Access
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher.company_brief import write_company_brief
from shared.launcher.holdings_brief import write_shares
from shared.web_file import WebFile
from tests._companies import APPLE_ISIN, companies_edition, market_feeds
from tests._holdings import WORLD, WORLD_NAME, FakeVault, fund, purchase
from tests._securities import securities_edition
from tests._statements import TODAY

_META = {VERSION_KEY: MODERN_VERSION, CAPABILITIES_KEY: {}}
# Des nombres qu'on ne peut pas confondre avec un pourcentage de la réponse.
_QUANTITY, _PRICE, _DAY = 7319.0, 217.43, date(2025, 11, 14)


def _echo(given: Any) -> str:
    if given["text"] == "refuse":
        raise ToolRefusal("Pas maintenant.")
    if given["text"] == "casse":
        raise RuntimeError("quantité 7319")
    return f"« {given['text']} »"


def _server() -> McpServer:
    tool = Tool("echo", "Répéter", "Répète un texte.", {"text": "Le texte."}, _echo)
    return McpServer("1.0", "Mode d'emploi.", [tool])


def _ask(server: McpServer, method: str, **params: Any) -> Any:
    line = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    return server.answer(line.encode())


# ─── Le protocole ─────────────────────────────────────────────────────────────


class TestProtocol:
    def test_an_app_of_today_asks_without_introducing_itself(self) -> None:
        found = _ask(_server(), "server/discover", _meta=_META)["result"]
        assert found["supportedVersions"] == [MODERN_VERSION]
        assert (found["resultType"], found["cacheScope"]) == ("complete", "private")
        assert found["instructions"] == "Mode d'emploi."

    @pytest.mark.parametrize("version", ["2025-11-25", "2025-06-18", "2024-11-05"])
    def test_an_older_app_keeps_its_own_version(self, version: str) -> None:
        found = _ask(_server(), "initialize", protocolVersion=version)["result"]
        assert found["protocolVersion"] == version

    def test_an_unknown_old_version_gets_the_latest_of_its_generation(self) -> None:
        found = _ask(_server(), "initialize", protocolVersion="2023-01-01")["result"]
        assert found["protocolVersion"] == "2025-11-25"

    def test_a_newer_app_is_told_which_versions_exist(self) -> None:
        meta = {VERSION_KEY: "2031-01-01", CAPABILITIES_KEY: {}}
        error = _ask(_server(), "tools/list", _meta=meta)["error"]
        assert (error["code"], error["data"]["requested"]) == (-32022, "2031-01-01")
        assert MODERN_VERSION in error["data"]["supported"]

    def test_every_tool_says_it_only_reads(self) -> None:
        (tool,) = _ask(_server(), "tools/list")["result"]["tools"]
        assert tool["annotations"] == {
            "readOnlyHint": True,
            "destructiveHint": False,
            "openWorldHint": False,
        }
        assert tool["inputSchema"]["required"] == ["text"]
        assert tool["inputSchema"]["additionalProperties"] is False

    @pytest.mark.parametrize("meta", [{}, {"_meta": _META}])
    def test_a_tool_answers_in_both_generations(self, meta: Any) -> None:
        found = _ask(_server(), "tools/call", name="echo", arguments={"text": "été"}, **meta)
        assert found["result"]["content"] == [{"type": "text", "text": "« été »"}]
        assert found["result"]["isError"] is False

    @pytest.mark.parametrize(
        ("name", "arguments"),
        [
            ("autre", {"text": "a"}),
            ("echo", {}),
            ("echo", {"text": "a", "de trop": "b"}),
            ("echo", {"text": 3}),
            ("echo", {"text": "a" * 201}),
            ("echo", ["a"]),
        ],
    )
    def test_a_question_badly_asked_never_reaches_the_tool(self, name: str, arguments: Any) -> None:
        assert _ask(_server(), "tools/call", name=name, arguments=arguments)["error"]["code"] == (
            -32602
        )

    def test_a_refusal_is_written_for_the_person(self) -> None:
        found = _ask(_server(), "tools/call", name="echo", arguments={"text": "refuse"})["result"]
        assert (found["isError"], found["content"][0]["text"]) == (True, "Pas maintenant.")

    def test_a_crash_says_nothing_of_what_was_read(self, caplog: pytest.LogCaptureFixture) -> None:
        found = _ask(_server(), "tools/call", name="echo", arguments={"text": "casse"})["result"]
        assert found["isError"] is True
        assert "7319" not in json.dumps(found) + caplog.text
        assert "RuntimeError" in caplog.text

    @pytest.mark.parametrize(
        ("line", "code"),
        [(b"{", -32700), (b"[]", -32600), (b'{"id": true, "method": "ping"}', -32600)],
    )
    def test_a_broken_message_gets_an_error(self, line: bytes, code: int) -> None:
        answer = _server().answer(line)
        assert answer is not None and answer["error"]["code"] == code

    def test_news_and_answers_get_no_reply(self) -> None:
        server = _server()
        assert server.answer(b'{"jsonrpc": "2.0", "method": "notifications/initialized"}') is None
        assert server.answer(b'{"jsonrpc": "2.0", "id": 4, "result": {}}') is None

    def test_one_line_in_one_line_out_until_the_app_leaves(self) -> None:
        question = {"id": 1, "method": "tools/call"}
        question["params"] = {"name": "echo", "arguments": {"text": "a\u2028b\nc"}}
        lines = [b" " * 200_001, b"", json.dumps(question).encode(), b'{"id": 2, "method": "ping"}']
        sink = io.BytesIO()
        _server().serve(io.BytesIO(b"\n".join(lines) + b"\n"), sink)
        answers = [json.loads(line) for line in sink.getvalue().splitlines()]
        assert [answer["id"] for answer in answers] == [None, 1, 2]
        assert answers[1]["result"]["content"][0]["text"] == "« a\u2028b\nc »"
        assert sink.getvalue().isascii()


# ─── Ce que l'app peut lire ───────────────────────────────────────────────────


class _Bench:
    """Les outils d'Iris, devant de vrais comptes et un portefeuille inventé."""

    def __init__(self, folder: Path) -> None:
        listed = securities_edition(folder / "liste")
        accounts = companies_edition(folder / "comptes")
        self.allowed: set[Access] = {Access.COMPANIES}
        self.asked: list[str] = []
        self.holdings = HoldingsFile(folder / "holdings", FakeVault())
        self.today = TODAY
        self.is_online = True

        def download(known: dict[str, bytes]) -> Callable[[str, int], WebFile | None]:
            def get(address: str, max_bytes: int) -> WebFile | None:
                del max_bytes
                name = address.rpartition("/")[2]
                self.asked.append(name)
                data = known.get(name) if self.is_online else None
                return None if data is None else WebFile(address, data)

            return get

        self.sources = Sources(
            CompanyFeed(folder / "pc", download(accounts)),
            SecuritiesFeed(folder / "pc", download(listed)),
            market_feeds(),
            self.holdings,
        )
        self.tools = {tool.name: tool for tool in self.start().all()}

    def start(self) -> IrisTools:
        """Relance le programme que l'app appelle."""
        return IrisTools(
            self.sources,
            Writers(write_company_brief, write_shares),
            self.allowed.__contains__,
            lambda: Currency.EURO,
            lambda: self.today,
        )

    def ask(self, name: str, **arguments: str) -> str:
        """Emploie un outil."""
        return self.tools[name].run(arguments)


@pytest.fixture
def bench(tmp_path: Path, qt_app: QApplication) -> _Bench:
    return _Bench(tmp_path)


class TestTools:
    def test_a_company_is_found_then_read(self, bench: _Bench) -> None:
        rows = [
            json.loads(line) for line in bench.ask("search_securities", query="apple").split("\n")
        ]
        assert (rows[0]["isin"], rows[0]["comptes"]) == (APPLE_ISIN, "oui")
        sheet = bench.ask("company_dossier", isin=APPLE_ISIN.lower())
        assert sheet.startswith("## Apple Inc.")
        assert "Iris n'est pas un conseiller financier" in sheet
        assert "Source: U.S. Securities and Exchange Commission (EDGAR)." in sheet
        assert "https://www.sec.gov/" in sheet
        assert "## Ce que font ses dirigeants\nDu 1er octobre 2026 au 23 décembre 2026" in sheet
        assert "## Ce que font les grands fonds\nAu 30 septembre 2026" in sheet

    def test_an_inexact_name_says_it_is_a_guess(self, bench: _Bench) -> None:
        assert "Rien ne correspond exactement" in bench.ask("search_securities", query="aple")
        assert bench.ask("search_securities", query="zzzzqqq") == "Aucun titre trouvé."

    def test_a_figure_comes_with_its_amounts_and_its_report(self, bench: _Bench) -> None:
        proof, *notices = bench.ask("figure_proof", isin=APPLE_ISIN, figure=" marge brute ").split(
            "\n"
        )
        assert "sec.gov" in proof and notices

    def test_an_unknown_figure_lists_the_known_ones(self, bench: _Bench) -> None:
        with pytest.raises(ToolRefusal, match="Marge brute"):
            bench.ask("figure_proof", isin=APPLE_ISIN, figure="Bonheur")

    def test_a_security_without_accounts_says_so(self, bench: _Bench) -> None:
        with pytest.raises(ToolRefusal, match="pas les comptes"):
            bench.ask("company_dossier", isin="DK0010244508")

    def test_nothing_is_read_without_permission(self, bench: _Bench) -> None:
        bench.allowed.clear()
        for name, arguments in (
            ("search_securities", {"query": "apple"}),
            ("company_dossier", {"isin": APPLE_ISIN}),
            ("figure_proof", {"isin": APPLE_ISIN, "figure": "Marge brute"}),
            ("portfolio_shares", {}),
        ):
            with pytest.raises(ToolRefusal, match=re.escape(NOT_ALLOWED)):
                bench.ask(name, **arguments)
        assert bench.asked == []

    def test_a_permission_removed_counts_from_the_next_question(self, bench: _Bench) -> None:
        bench.ask("company_dossier", isin=APPLE_ISIN)
        bench.allowed.clear()
        with pytest.raises(ToolRefusal):
            bench.ask("company_dossier", isin=APPLE_ISIN)

    def test_files_are_asked_for_once_a_day(self, bench: _Bench) -> None:
        bench.ask("search_securities", query="apple")
        count = len(bench.asked)
        bench.ask("search_securities", query="total")
        assert len(bench.asked) == count
        bench.today = date(2026, 12, 28)
        bench.ask("search_securities", query="total")
        assert len(bench.asked) > count

    def test_without_internet_nor_copy_it_says_so(self, bench: _Bench) -> None:
        bench.is_online = False
        with pytest.raises(ToolRefusal, match="n'arrive pas à les télécharger"):
            bench.ask("company_dossier", isin=APPLE_ISIN)


class TestShares:
    """La répartition du portefeuille : des parts, jamais un montant."""

    @pytest.fixture
    def holder(self, bench: _Bench) -> _Bench:
        bench.allowed.add(Access.PORTFOLIO_SHARES)
        bench.holdings.save(
            (
                purchase(APPLE_ISIN, _QUANTITY, _PRICE, name="Apple", day=_DAY),
                fund(WORLD, WORLD_NAME, quantity=8123.0, price=93.17, day=_DAY),
            )
        )
        return bench

    def test_the_sheets_alone_do_not_open_the_portfolio(self, holder: _Bench) -> None:
        holder.allowed.discard(Access.PORTFOLIO_SHARES)
        with pytest.raises(ToolRefusal, match="autorisé"):
            holder.ask("portfolio_shares")

    def test_each_line_is_a_share_of_the_whole(self, holder: _Bench) -> None:
        text = _plain(holder.ask("portfolio_shares"))
        value = _QUANTITY * 300 + 8123 * 100
        assert f"{_QUANTITY * 300 / value * 100:.1f} % de l'argent".replace(".", ",") in text
        assert "## Risque" in text and "Iris n'est pas un conseiller financier" in text

    def test_no_quantity_amount_price_or_date_of_purchase_ever_leaves(self, holder: _Bench) -> None:
        text = _plain(holder.ask("portfolio_shares"))
        value = _QUANTITY * 300 + 8123 * 100
        secrets = [_QUANTITY, _PRICE, 8123, 93.17, value, _QUANTITY * 300, _QUANTITY * _PRICE]
        for secret in secrets:
            for written in (f"{secret:.0f}", f"{secret:,.0f}".replace(",", " "), f"{secret:.2f}"):
                assert written not in text and written.replace(".", ",") not in text
        assert "14 novembre 2025" not in text and "2025-11-14" not in text
        assert "€" not in text and "EUR" not in text

    def test_everything_shown_is_a_share_a_count_or_a_date(self, holder: _Bench) -> None:
        """Un nombre sans « % » n'est qu'un comptage, une semaine, un taux connu ou une date."""
        text = _plain(holder.ask("portfolio_shares"))
        lines = [line for line in text.split("\n") if WORLD in line or APPLE_ISIN in line]
        assert len(lines) == 2
        for line in lines:
            after = line.partition(") : ")[2]
            assert re.fullmatch(r"[\d,]+ % de l'argent(, −?[\d,]+ % du risque)?", after)

    def test_an_empty_portfolio_says_so(self, bench: _Bench) -> None:
        bench.allowed.add(Access.PORTFOLIO_SHARES)
        with pytest.raises(ToolRefusal, match="rien entré"):
            bench.ask("portfolio_shares")


def _plain(text: str) -> str:
    return text.replace("\xa0", " ").replace("\u202f", " ")


# ─── Les accords ──────────────────────────────────────────────────────────────


class TestLink:
    @pytest.fixture
    def permissions(self, tmp_path: Path) -> LinkPermissions:
        return LinkPermissions(ConsentManager(SqliteConsentRepository(tmp_path / "c.db")))

    def test_everything_is_refused_at_first(self, permissions: LinkPermissions) -> None:
        assert not any(map(permissions.allows, Access))

    def test_the_shares_need_their_own_permission(self, permissions: LinkPermissions) -> None:
        permissions.set(Access.COMPANIES, granted=True)
        assert permissions.allows(Access.COMPANIES)
        assert not permissions.allows(Access.PORTFOLIO_SHARES)

    def test_one_click_removes_everything(self, permissions: LinkPermissions) -> None:
        for access in Access:
            permissions.set(access, granted=True)
        permissions.set(Access.COMPANIES, granted=False)
        permissions.set(Access.COMPANIES, granted=True)
        assert not permissions.allows(Access.PORTFOLIO_SHARES)

    def test_the_program_claude_talks_to_sees_the_change(self, tmp_path: Path) -> None:
        """Deux programmes séparés lisent le même fichier d'accords."""
        screen, program = (
            LinkPermissions(ConsentManager(SqliteConsentRepository(tmp_path / "c.db")))
            for _ in range(2)
        )
        screen.set(Access.COMPANIES, granted=True)
        assert program.allows(Access.COMPANIES)
        screen.set(Access.COMPANIES, granted=False)
        assert not program.allows(Access.COMPANIES)

    def test_the_file_to_install_contains_no_program(
        self, tmp_path: Path, permissions: LinkPermissions
    ) -> None:
        link = ClaudeLink(permissions, tmp_path, ("C:/Iris/iris-mcp.exe",))
        path = link.prepare()
        assert path is not None
        with zipfile.ZipFile(path) as bundle:
            assert sorted(bundle.namelist()) == ["icon.png", "iris.txt", "manifest.json"]
            manifest = json.loads(bundle.read("manifest.json"))
            note = bundle.read("iris.txt").decode()
        assert manifest["server"]["entry_point"] == "iris.txt"
        assert manifest["server"]["mcp_config"]["command"] == "C:/Iris/iris-mcp.exe"
        assert "aucun programme" in note and "C:/Iris/iris-mcp.exe" in note

    def test_another_app_gets_the_same_command(self) -> None:
        found = json.loads(settings_text(("python", "iris_mcp.py")))
        assert found == {"mcpServers": {"iris": {"command": "python", "args": ["iris_mcp.py"]}}}

    def test_a_disk_that_refuses_is_reported(self, tmp_path: Path) -> None:
        (tmp_path / "file").write_text("", encoding="utf-8")
        assert not write_bundle(tmp_path / "file" / "Iris.mcpb", ("iris-mcp",))

    def test_an_app_image_cannot_be_linked(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        program = tmp_path / "Iris.exe"
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(program))
        assert link_command() is None
        (tmp_path / "iris-mcp.exe").touch()
        assert link_command() == (str(tmp_path / "iris-mcp.exe"),)
        monkeypatch.setenv("APPIMAGE", "/home/iris.AppImage")
        assert link_command() is None


class TestProgram:
    """Le vrai programme, de son entrée à sa sortie."""

    @pytest.fixture
    def said(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, qt_app: QApplication) -> Any:
        consents = ConsentManager(SqliteConsentRepository(tmp_path / "linked_app.db"))
        consents.set_consent(ConsentFeature.LINKED_APP_COMPANIES, granted=True)
        for name in ("CompanyFeed", "SecuritiesFeed", "HoldingsFeeds"):
            kind = {
                "CompanyFeed": CompanyFeed,
                "SecuritiesFeed": SecuritiesFeed,
                "HoldingsFeeds": HoldingsFeeds,
            }[name]
            monkeypatch.setattr(iris_mcp, name, lambda kind=kind, name=name: kind(tmp_path / name))

        def run(*questions: Any) -> list[Any]:
            source, sink = io.BytesIO(), io.BytesIO()
            source.write(b"\n".join(json.dumps(one).encode() for one in questions) + b"\n")
            source.seek(0)
            monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(source))
            monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(sink))
            iris_mcp.main()
            return [json.loads(line) for line in sink.getvalue().splitlines()]

        yield run
        translator.set_language(DEFAULT_LANGUAGE)

    def test_it_offers_four_tools_and_refuses_what_was_not_accepted(self, said: Any) -> None:
        about, tools, shares, search = said(
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
            {"id": 2, "method": "tools/list"},
            {"id": 3, "method": "tools/call", "params": {"name": "portfolio_shares"}},
            {
                "id": 4,
                "method": "tools/call",
                "params": {"name": "search_securities", "arguments": {"query": "apple"}},
            },
        )
        assert about["result"]["instructions"] == INSTRUCTIONS
        assert [tool["name"] for tool in tools["result"]["tools"]] == [
            "search_securities",
            "company_dossier",
            "figure_proof",
            "portfolio_shares",
        ]
        assert shares["result"]["content"][0]["text"] == NOT_ALLOWED
        # L'accord est là, mais ce PC n'a encore rien reçu.
        assert "n'arrive pas à les télécharger" in search["result"]["content"][0]["text"]
