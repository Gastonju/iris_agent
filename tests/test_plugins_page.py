"""Tests de la page « Plug-ins », et de la carte qu'ils ajoutent sous une société."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QLineEdit, QWidget

from modules.portfolio.adapters.mcp_client import SourceError
from modules.portfolio.claude_link import ClaudeLink, LinkPermissions
from modules.portfolio.data_sources import DataSources
from modules.portfolio.entities.data_source import CompanyCode, SourceProblem
from modules.portfolio.entities.method import (
    AnswerPart,
    Method,
    MethodAnswer,
    MethodProblem,
    Refusal,
)
from modules.portfolio.methods import Methods
from modules.portfolio.plugins import Plugins
from shared.ask_ai import AiError, AiProblem
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher import company_brief, holdings_brief, plugin_card, plugins_page
from shared.launcher.company_page import CompanyPage
from shared.launcher.plugin_card import CODE_LABELS, SOURCE_PROBLEMS, build_plugin_cards
from shared.launcher.plugins_page import METHOD_PROBLEMS, PluginsPage
from shared.launcher.portfolio_screen import TABS, PortfolioScreen
from shared.launcher.widgets import ToggleSwitch
from shared.ui_theme.theme import theme_manager
from tests._companies import APPLE_ISIN, CompanyBench
from tests._holdings import FakeVault
from tests._ideas import book, edition
from tests._portfolio import shown_button, shown_text, started_portfolio

_ADDRESS, _KEY = "https://donnees.test/mcp", "cle-secrete-123"
_METHOD = "Décris l'activité de la société, puis son prix, puis ce qui reste à vérifier."
_READ_COMPANIES = "Lire les fiches des sociétés"
_READ_SHARES = "Lire la répartition de ton portefeuille"


class _Bench:
    """La page, une personne qui répond aux questions, et rien de vrai derrière."""

    def __init__(self, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.folder, self.says_yes = folder, True
        self.questions: list[str] = []
        self.opened: list[str] = []
        self.received: list[Sequence[str]] = []
        self.sent: list[dict[str, Any]] = []
        self.answer: MethodAnswer | AiProblem = MethodAnswer(
            (AnswerPart("Prix", ("Elle vaut 24 fois ses bénéfices.",)),),
            ("Le carnet de commandes.",),
            (Refusal.ADVICE, Refusal.UNKNOWN_NUMBER),
        )
        self.reply: str | SourceProblem = '{"ventes": 12}'
        self.waiting: list[Callable[[], None]] = []
        self.is_slow = False
        consents = ConsentManager(SqliteConsentRepository(folder / "consents.db"))
        self.plugins = Plugins(
            ClaudeLink(LinkPermissions(consents), folder, ("python", "iris_mcp.py")),
            Methods(folder, run=self._run, apply=self._apply),
            DataSources(
                folder, self._run, vault=FakeVault(), list_tools=self._list, call_tool=self._call
            ),
        )
        monkeypatch.setattr(plugins_page, "confirm", self._confirm)
        monkeypatch.setattr(QDesktopServices, "openUrl", self._open)

    def page(self) -> PluginsPage:
        """La page, telle que l'écran la montre."""
        return PluginsPage(theme_manager.current, self.plugins)

    def add_method(self, *, allowed: bool = False) -> str:
        """Ajoute une méthode, et rend son empreinte."""
        path = self.folder / "fiche.md"
        path.write_text(f"---\nname: Fiche <b>rapide</b>\n---\n{_METHOD}", encoding="utf-8")
        assert self.plugins.methods.add(path) is None
        key = self.plugins.methods.all[0].key
        self.plugins.methods.allow(key, allowed)
        return key

    def add_source(self, *, allowed: bool = False) -> str:
        """Branche une source, et rend son empreinte."""
        self.plugins.sources.add(_ADDRESS, _KEY)
        key = self.plugins.sources.all[0].key
        self.plugins.sources.allow(key, "facts", allowed)
        return key

    def _run(self, work: Callable[[], None]) -> None:
        if self.is_slow:
            self.waiting.append(work)
        else:
            work()

    def _confirm(self, parent: QWidget, title: str, question: str, action: str) -> bool:
        assert title and action
        self.questions.append(question)
        return self.says_yes

    def _open(self, url: QUrl) -> bool:
        self.opened.append(url.toLocalFile())
        return True

    def _apply(self, method: Method, facts: Sequence[str], language: str) -> MethodAnswer:
        assert method.allowed_on and language
        self.received.append(facts)
        if isinstance(self.answer, AiProblem):
            raise AiError(self.answer)
        return self.answer

    def _list(self, address: str, key: str) -> list[Any]:
        assert (address, key) == (_ADDRESS, _KEY)
        form = {"properties": {"ticker": {"type": "string"}}, "required": ["ticker"]}
        notes = {"readOnlyHint": True, "title": "Chiffres clés"}
        return [{"name": "facts", "inputSchema": form, "annotations": notes}]

    def _call(self, address: str, key: str, name: str, arguments: Mapping[str, Any]) -> str:
        assert (address, key, name) == (_ADDRESS, _KEY, "facts")
        self.sent.append(dict(arguments))
        if isinstance(self.reply, SourceProblem):
            raise SourceError(self.reply)
        return self.reply


@pytest.fixture
def bench(qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Bench:
    del qt_app
    return _Bench(tmp_path, monkeypatch)


@pytest.fixture(autouse=True)
def _french_again() -> Iterator[None]:
    yield
    translator.set_language(DEFAULT_LANGUAGE)


def _toggle(page: QWidget, name: str) -> ToggleSwitch:
    return next(
        found
        for found in page.findChildren(ToggleSwitch)
        if found.accessibleName() == name and found.isVisibleTo(page)
    )


def _field(page: QWidget, name: str) -> QLineEdit:
    return next(
        found
        for found in page.findChildren(QLineEdit)
        if found.accessibleName() == name and found.isVisibleTo(page)
    )


def _type(field: QLineEdit, text: str) -> None:
    field.setText(text)
    field.textEdited.emit(text)


# ─── Relier Claude ────────────────────────────────────────────────────────────


class TestClaude:
    def test_nothing_is_open_before_the_person_agrees(self, bench: _Bench) -> None:
        page, claude = bench.page(), bench.plugins.claude
        assert _READ_COMPANIES not in shown_text(page)
        bench.says_yes = False
        shown_button(page, "Relier à Claude").click()
        assert "part chez Anthropic" in bench.questions[0]
        assert not claude.reads_companies and bench.opened == []
        assert not list(bench.folder.glob("*.mcpb"))

    def test_linking_opens_the_file_and_leaves_the_portfolio_out(self, bench: _Bench) -> None:
        page, claude = bench.page(), bench.plugins.claude
        shown_button(page, "Relier à Claude").click()
        assert claude.reads_companies and not claude.reads_shares
        assert [Path(one).name for one in bench.opened] == ["Iris.mcpb"]
        assert "Claude s'ouvre" in shown_text(page) and "Iris.mcpb" in shown_text(page)
        assert _toggle(page, _READ_COMPANIES).isChecked()
        assert not _toggle(page, _READ_SHARES).isChecked()

    def test_the_shares_need_their_own_agreement(self, bench: _Bench) -> None:
        bench.plugins.claude.allow_companies(True)
        page = bench.page()
        bench.says_yes = False
        _toggle(page, _READ_SHARES).toggled.emit(True)
        assert not bench.plugins.claude.reads_shares
        assert not _toggle(page, _READ_SHARES).isChecked()
        bench.says_yes = True
        _toggle(page, _READ_SHARES).toggled.emit(True)
        assert bench.plugins.claude.reads_shares and len(bench.questions) == 2
        # Retirer un accord ne pose aucune question.
        _toggle(page, _READ_SHARES).toggled.emit(False)
        assert not bench.plugins.claude.reads_shares and len(bench.questions) == 2

    def test_one_click_cuts_everything(self, bench: _Bench) -> None:
        claude = bench.plugins.claude
        claude.allow_companies(True)
        claude.allow_shares(True)
        page = bench.page()
        _toggle(page, _READ_COMPANIES).toggled.emit(False)
        assert not claude.reads_companies and not claude.reads_shares
        assert "Accès coupé" in shown_text(page) and shown_button(page, "Relier à Claude")

    def test_another_app_gets_settings_to_paste(self, bench: _Bench) -> None:
        bench.plugins.claude.allow_companies(True)
        page = bench.page()
        shown_button(page, "Copier pour une autre app").click()
        assert QGuiApplication.clipboard().text() == bench.plugins.claude.settings_text
        assert "Réglages copiés" in shown_text(page)

    def test_a_copy_that_cannot_be_linked_says_so(self, bench: _Bench) -> None:
        bench.plugins.claude._command = None
        assert "ne peut pas être reliée" in shown_text(bench.page())

    def test_a_file_that_cannot_be_written_is_reported(
        self, bench: _Bench, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(ClaudeLink, "prepare", lambda _: None)
        page = bench.page()
        shown_button(page, "Relier à Claude").click()
        assert "n'a pas pu écrire" in shown_text(page) and bench.opened == []


# ─── Les méthodes ─────────────────────────────────────────────────────────────


class TestMethods:
    def _choose(self, monkeypatch: pytest.MonkeyPatch, path: str) -> None:
        monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (path, ""))

    def test_a_chosen_file_arrives_turned_off(
        self, bench: _Bench, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        path = bench.folder / "SKILL.md"
        path.write_text(f"---\nname: dcf\n---\n{_METHOD}", encoding="utf-8")
        page = bench.page()
        self._choose(monkeypatch, "")
        shown_button(page, "Ajouter une méthode").click()
        assert bench.plugins.methods.all == ()
        self._choose(monkeypatch, str(path))
        shown_button(page, "Ajouter une méthode").click()
        assert "Son auteur ne dit pas sous quelle licence." in shown_text(page)
        assert not _toggle(page, "dcf").isChecked()
        shown_button(page, "Ajouter une méthode").click()
        assert METHOD_PROBLEMS["already_there"] in shown_text(page)

    def test_it_is_allowed_only_after_the_question(self, bench: _Bench) -> None:
        bench.add_method()
        page, (method,) = bench.page(), bench.plugins.methods.all
        bench.says_yes = False
        _toggle(page, method.name).toggled.emit(True)
        assert bench.plugins.methods.allowed == ()
        assert "Ton portefeuille n'est jamais envoyé" in bench.questions[0]
        bench.says_yes = True
        _toggle(page, method.name).toggled.emit(True)
        assert len(bench.plugins.methods.allowed) == 1
        shown_button(page, "Retirer").click()
        assert bench.plugins.methods.all == ()

    def test_a_name_written_by_someone_else_is_not_a_page(self, bench: _Bench) -> None:
        """Un nom avec des balises s'affiche tel quel : il ne peut ni imiter Iris, ni ouvrir."""
        bench.add_method()
        page, name = bench.page(), bench.plugins.methods.all[0].name
        (label,) = [found for found in page.findChildren(QLabel) if found.text() == name]
        assert "<b>" in name and label.textFormat() is Qt.TextFormat.PlainText


# ─── Les sources ──────────────────────────────────────────────────────────────


class TestSources:
    def test_the_key_is_hidden_then_leaves_the_screen(self, bench: _Bench) -> None:
        page, bench.is_slow = bench.page(), True
        _type(_field(page, "Adresse de la source"), _ADDRESS)
        _type(_field(page, "Ta clé"), _KEY)
        assert _field(page, "Ta clé").echoMode() is QLineEdit.EchoMode.Password
        shown_button(page, "Brancher").click()
        assert not shown_button(page, "Connexion…").isEnabled()
        assert _field(page, "Ta clé").text() == _KEY
        bench.waiting.pop()()
        assert "donnees.test" in shown_text(page) and shown_button(page, "Brancher").isEnabled()
        assert _field(page, "Ta clé").text() == _field(page, "Adresse de la source").text() == ""
        assert not _toggle(page, "Chiffres clés").isChecked()

    def test_a_refused_address_stays_to_be_corrected(self, bench: _Bench) -> None:
        page = bench.page()
        _type(_field(page, "Adresse de la source"), "http://donnees.test")
        shown_button(page, "Brancher").click()
        assert SOURCE_PROBLEMS["address"] in shown_text(page)
        assert _field(page, "Adresse de la source").text() == "http://donnees.test"

    def test_each_tool_is_allowed_apart_and_the_source_leaves_in_one_click(
        self, bench: _Bench
    ) -> None:
        bench.add_source()
        page = bench.page()
        _toggle(page, "Chiffres clés").toggled.emit(True)
        assert len(bench.plugins.sources.allowed) == 1
        shown_button(page, "Débrancher").click()
        assert bench.plugins.sources.all == ()
        assert "donnees.test" not in shown_text(page)


# ─── Sous une société ─────────────────────────────────────────────────────────


class TestCard:
    _NAMES = {"name": "Exemple SA", "ticker": "EXA", "isin": "FR0000000001"}

    def _card(self, bench: _Bench, facts: Sequence[str] | None = ("fiche",)) -> list[QWidget]:
        give = None if facts is None else lambda: facts
        return build_plugin_cards(theme_manager.current, bench.plugins, "X", self._NAMES, give)

    def test_there_is_no_card_without_an_allowed_plugin(self, bench: _Bench) -> None:
        bench.add_method()
        bench.add_source()
        assert self._card(bench) == []

    def test_a_method_reads_the_sheet_and_says_who_wrote_the_answer(self, bench: _Bench) -> None:
        bench.add_method(allowed=True)
        assert self._card(bench, None) == []
        (card,) = self._card(bench)
        shown_button(card, "Appliquer").click()
        assert bench.received == [("fiche",)]
        said = shown_text(card)
        assert "Ce qui suit n'est pas écrit par Iris." in said
        assert "Écrit par une IA d'après la fiche d'Iris" in said
        assert "Elle vaut 24 fois ses bénéfices." in said
        assert "la fiche ne dit pas : Le carnet de commandes." in said
        assert "Phrases retirées par Iris : 2." in said

    def test_a_failure_of_the_ai_is_said(self, bench: _Bench) -> None:
        bench.add_method(allowed=True)
        bench.answer, bench.is_slow = AiProblem.LIMIT_REACHED, True
        (card,) = self._card(bench)
        shown_button(card, "Appliquer").click()
        assert "L'IA lit la fiche…" in shown_text(card)
        bench.waiting.pop()()
        assert plugin_card.PROBLEM_MESSAGES[AiProblem.LIMIT_REACHED] in shown_text(card)

    def test_a_source_receives_what_the_person_sees(self, bench: _Bench) -> None:
        bench.add_source(allowed=True)
        (card,) = self._card(bench, None)
        field = _field(card, CODE_LABELS["ticker"])
        assert field.text() == "EXA"
        _type(field, "EXB")
        shown_button(card, "Demander").click()
        assert bench.sent == [{"ticker": "EXB"}]
        said = shown_text(card)
        assert "Chiffres clés : « EXB » envoyé à donnees.test." in said
        assert "Iris ne l'a pas vérifiée" in said and "ventes : 12" in said
        assert _field(card, CODE_LABELS["ticker"]).text() == "EXB"
        bench.reply = SourceProblem.LIMIT
        shown_button(card, "Demander").click()
        assert SOURCE_PROBLEMS["limit"] in shown_text(card)

    def test_an_answer_about_another_company_is_not_shown(self, bench: _Bench) -> None:
        key = bench.add_source(allowed=True)
        bench.plugins.sources.ask(key, "facts", "AUTRE", "Y")
        (card,) = self._card(bench)
        assert "AUTRE" not in shown_text(card) and "ventes : 12" not in shown_text(card)

    def test_a_removed_permission_empties_the_card(self, bench: _Bench) -> None:
        key = bench.add_source(allowed=True)
        (card,) = self._card(bench)
        bench.plugins.sources.allow(key, "facts", False)
        assert "Demander à une de tes sources" not in shown_text(card)


class TestInThePortfolio:
    def test_the_page_opens_from_the_top_and_each_tab_goes_back(
        self, qt_app: QApplication, tmp_path: Path
    ) -> None:
        del qt_app
        module = started_portfolio(tmp_path / "pc", edition(tmp_path / "robot", book()))
        screen = PortfolioScreen(theme_manager.current, module, lambda: None)
        shown_button(screen, "Plug-ins").click()
        assert "Iris marche sans aucun plug-in." in shown_text(screen)
        assert not any(shown_button(screen, title).isChecked() for title in TABS)
        shown_button(screen, "Tendances").click()
        assert "Iris marche sans aucun plug-in." not in shown_text(screen)
        module.stop()

    def test_the_sheet_of_a_company_goes_to_the_method(self, bench: _Bench, tmp_path: Path) -> None:
        companies = CompanyBench(tmp_path / "societes")
        sheets = companies.opened()
        bench.add_method(allowed=True)
        bench.add_source(allowed=True)
        page = CompanyPage(
            theme_manager.current, sheets, APPLE_ISIN, lambda: None, plugins=bench.plugins
        )
        companies.work()
        assert _field(page, CODE_LABELS["ticker"]).text() == "AAPL"
        shown_button(page, "Appliquer").click()
        ((first, *others),) = bench.received
        assert "Apple Inc." in first and others
        assert "Elle vaut 24 fois ses bénéfices." in shown_text(page)


# ─── Les textes ───────────────────────────────────────────────────────────────


def test_every_problem_has_its_sentence() -> None:
    assert set(SOURCE_PROBLEMS) == {str(one) for one in SourceProblem}
    assert set(METHOD_PROBLEMS) == {str(one) for one in MethodProblem}
    assert set(CODE_LABELS) == {str(one) for one in CompanyCode}


def test_everything_is_translated(bench: _Bench) -> None:
    texts = {*SOURCE_PROBLEMS.values(), *METHOD_PROBLEMS.values(), *CODE_LABELS.values()}
    for source in (plugins_page, plugin_card, company_brief, holdings_brief):
        for node in ast.walk(ast.parse(inspect.getsource(source))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
                if isinstance(node.args[0], ast.Constant):
                    texts.add(node.args[0].value)
    assert texts - set(_EN_TRANSLATIONS) == set()
    translator.set_language("en")
    bench.add_source()
    page = bench.page()
    assert "Link Iris to Claude" in shown_text(page) and shown_button(page, "Disconnect")
