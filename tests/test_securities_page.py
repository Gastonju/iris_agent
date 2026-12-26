"""Tests de la page « Actions et ETF » : la liste téléchargée, sa relecture, et ce qu'on y voit."""

from __future__ import annotations

import ast
import gzip
import inspect
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from modules.portfolio.adapters.company_feed import CompanyFeed
from modules.portfolio.adapters.ideas_feed import IdeasFeed
from modules.portfolio.adapters.published_securities import UnreadableSecurities, read_securities
from modules.portfolio.adapters.securities_feed import SecuritiesFeed, SecurityList
from modules.portfolio.adapters.shared_feeds import SharedFeeds
from modules.portfolio.company_sheets import CompanySheets
from modules.portfolio.entities.isin import isin_from_national_code
from modules.portfolio.entities.security import Income, SecurityKind
from modules.portfolio.portfolio import Portfolio
from modules.portfolio.security_catalog import SecurityCatalog
from shared.app_settings import SettingsStore
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import securities_page
from shared.launcher.home_window import SCREEN_PORTFOLIO_DETAIL, HomeWindow
from shared.launcher.securities_page import INCOME_LABELS, KIND_LABELS, SecuritiesPage
from shared.module_status import ModuleStatus
from shared.ui_theme.theme import theme_manager
from shared.web_file import WebFile
from tests._securities import (
    ALL,
    LISTED_ON,
    LOREAL,
    SP500_DOUBLE,
    TOTAL,
    WORLD_UNSURE,
    fund,
    securities_edition,
)

_HEADER = "isin,name,aliases,kind,income,places,listed_on"
_LINE = "FR0000120271,TotalEnergies SE,total tte,share,,46,2026-12-26"
# Un signe invisible qui fait lire la suite à l'envers.
_REVERSED = "Total\u202eEnergies"
_FUND = "IE00B5BMR087,iShares Core S&P 500 UCITS ETF,,fund,kept,44,2026-12-26"


class TestReading:
    """Une seule ligne impossible, et la liste est refusée en entier."""

    def test_good_list(self) -> None:
        day, (total, sp500) = read_securities(f"{_HEADER}\n{_LINE}\n{_FUND}\n")
        assert day == LISTED_ON
        assert (total.name, total.aliases, total.income) == (
            "TotalEnergies SE",
            ("total", "tte"),
            None,
        )
        assert (sp500.kind, sp500.income, sp500.places) == (SecurityKind.FUND, Income.KEPT, 44)

    @pytest.mark.parametrize(
        "text",
        [
            "",
            _HEADER,
            f"{_LINE}\n{_FUND}",
            f"{_HEADER},more\n{_LINE},1",
            f"{_HEADER}\n{_LINE},1",
            f"{_HEADER}\nFR0000120271,TotalEnergies SE",
            f"{_HEADER}\n{_LINE}\n{_LINE}",
            f"{_HEADER}\n{_LINE}\n{_FUND.replace('2026-12-26', '2026-12-19')}",
            f"{_HEADER}\n{_LINE.replace('2026-12-26', '26/12/2026')}",
            f"{_HEADER}\n{_LINE.replace('0271', '0272')}",
            f"{_HEADER}\n{_LINE.replace('TotalEnergies SE', '')}",
            f"{_HEADER}\n{_LINE.replace('TotalEnergies SE', 'x' * 351)}",
            f"{_HEADER}\n{_LINE.replace('TotalEnergies SE', _REVERSED)}",
            f"{_HEADER}\n{_LINE.replace('total tte', '<b>')}",
            f"{_HEADER}\n{_LINE.replace('total tte', 'x' * 351)}",
            f"{_HEADER}\n{_LINE.replace('share', 'bond')}",
            f"{_HEADER}\n{_LINE.replace('share,', 'share,kept')}",
            f"{_HEADER}\n{_FUND.replace('kept', '')}",
            f"{_HEADER}\n{_FUND.replace('kept', 'given')}",
            f"{_HEADER}\n{_LINE.replace(',46,', ',0,')}",
            f"{_HEADER}\n{_LINE.replace(',46,', ',-4,')}",
            f"{_HEADER}\n{_LINE.replace(',46,', ',many,')}",
            f'{_HEADER}\n"{_LINE}',
        ],
    )
    def test_wrong_list(self, text: str) -> None:
        with pytest.raises(UnreadableSecurities):
            read_securities(text)


class _Bench:
    """Le module, avec un site en mémoire. Les travaux lents attendent `work()`."""

    def __init__(self, folder: Path) -> None:
        self.files: dict[str, bytes] = {}
        self.asked: list[str] = []
        self.waiting: list[Callable[[], None]] = []
        self.today = LISTED_ON
        self.changes = 0
        self.settings = SettingsStore(folder / "settings.json")
        self._folder = folder
        self.catalog = self.restart()

    def restart(self) -> SecurityCatalog:
        feed = SecuritiesFeed(self._folder / "pc", self._download)
        self.catalog = SecurityCatalog(feed, run=self.waiting.append, today=lambda: self.today)
        self.catalog.changed.connect(self._count)
        return self.catalog

    def portfolio(self) -> Portfolio:
        ideas = IdeasFeed(self._folder / "ideas", lambda *_: None)
        shared = SharedFeeds(self._folder / "shared", lambda *_: None)
        module = Portfolio(
            self.settings,
            ideas,
            run=lambda _: None,
            securities=self.catalog,
            shared_feeds=shared,
            companies=CompanySheets(
                CompanyFeed(self._folder / "companies", self._offline), run=lambda work: work()
            ),
        )
        module.start()
        return module

    @staticmethod
    def _offline(address: str, max_bytes: int) -> None:
        del address, max_bytes

    def _download(self, address: str, max_bytes: int) -> WebFile | None:
        name = address.rpartition("/")[2]
        self.asked.append(name)
        data = self.files.get(name)
        return None if data is None or len(data) > max_bytes else WebFile(address, data)

    def _count(self) -> None:
        self.changes += 1

    def publish(self, **changes: object) -> None:
        self.files = securities_edition(self._folder / "robot", **changes)  # type: ignore[arg-type]

    def work(self) -> None:
        while self.waiting:
            self.waiting.pop(0)()


@pytest.fixture
def bench(qt_app: QApplication, tmp_path: Path) -> Iterator[_Bench]:
    del qt_app
    yield _Bench(tmp_path)
    translator.set_language(DEFAULT_LANGUAGE)


class TestCatalog:
    """Rien n'est lu avant d'être utile, et une panne ne retire pas la liste déjà là."""

    def test_the_file_of_the_night_job_is_read(self, bench: _Bench) -> None:
        bench.publish()
        assert SecuritiesFeed(bench._folder / "pc", bench._download).refresh() == SecurityList(
            LISTED_ON, ALL, "Source: ESMA, FIRDS register. List selected and simplified by Iris."
        )

    def test_nothing_is_downloaded_before_the_page_is_opened(self, bench: _Bench) -> None:
        bench.publish()
        module = bench.portfolio()
        assert not bench.waiting and not bench.asked
        assert module.securities.status is ModuleStatus.STARTING
        assert module.securities.find("total").total == 0
        assert (bench.catalog.count, bench.catalog.listed_on, bench.catalog.notice) == (0, None, "")

    def test_first_opening(self, bench: _Bench) -> None:
        bench.publish()
        bench.catalog.open()
        bench.catalog.open()
        assert len(bench.waiting) == 1
        bench.work()
        assert bench.catalog.status is ModuleStatus.RUNNING
        assert (bench.catalog.count, bench.catalog.listed_on) == (len(ALL), LISTED_ON)
        assert "ESMA" in bench.catalog.notice
        assert bench.catalog.find("loreal").securities == (LOREAL,)
        assert bench.changes == 1

    def test_the_copy_is_ready_before_the_answer_of_the_site(self, bench: _Bench) -> None:
        bench.publish()
        bench.catalog.open()
        bench.work()
        catalog = bench.restart()
        bench.files.clear()
        catalog.open()
        bench.work()
        assert catalog.find("loreal").securities == (LOREAL,)

    def test_a_new_list_replaces_the_old_one(self, bench: _Bench) -> None:
        bench.publish()
        bench.catalog.open()
        bench.work()
        next_week = LISTED_ON + timedelta(days=7)
        bench.publish(securities=(TOTAL,), day=next_week, generation="20270102T041755Z")
        bench.today = next_week
        bench.catalog.open()
        bench.work()
        assert (bench.catalog.count, bench.catalog.listed_on) == (1, next_week)
        assert bench.catalog.find("loreal").total == 0

    def test_the_site_is_asked_once_a_day(self, bench: _Bench) -> None:
        bench.publish()
        for _ in range(3):
            bench.catalog.open()
            bench.work()
        assert bench.asked.count("manifest.json") == 1
        bench.today += timedelta(days=1)
        bench.catalog.open()
        bench.work()
        # Même liste : elle n'est ni reprise, ni préparée une deuxième fois.
        assert len(bench.asked) == 3
        assert bench.changes == 1

    def test_a_failure_is_said_and_can_be_tried_again(self, bench: _Bench) -> None:
        bench.catalog.open()
        bench.work()
        assert bench.catalog.status is ModuleStatus.UNAVAILABLE
        bench.publish()
        bench.catalog.open()
        assert bench.catalog.status is ModuleStatus.STARTING
        bench.work()
        assert bench.catalog.status is ModuleStatus.RUNNING

    def test_a_damaged_list_leaves_the_last_good_one(self, bench: _Bench) -> None:
        bench.publish()
        bench.catalog.open()
        bench.work()
        name = next(name for name in bench.files if name.startswith("securities"))
        bench.files[name] = gzip.compress(b"isin")
        bench.today += timedelta(days=1)
        (bench._folder / "pc" / name).unlink()
        bench.catalog.open()
        bench.work()
        assert bench.catalog.status is ModuleStatus.RUNNING
        assert bench.catalog.find("loreal").securities == (LOREAL,)

    def test_an_unexpected_error_does_not_block_it_for_good(
        self, bench: _Bench, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fail(_: SecuritiesFeed) -> SecurityList | None:
            raise RuntimeError

        with monkeypatch.context() as broken:
            broken.setattr(SecuritiesFeed, "refresh", fail)
            bench.catalog.open()
            with pytest.raises(RuntimeError):
                bench.work()
        assert bench.catalog.status is ModuleStatus.UNAVAILABLE
        bench.publish()
        bench.catalog.open()
        bench.work()
        assert bench.catalog.status is ModuleStatus.RUNNING


def _open(bench: _Bench, **published: object) -> SecuritiesPage:
    """La page, avec une liste déjà reçue."""
    bench.publish(**published)
    page = SecuritiesPage(
        theme_manager.current, bench.portfolio(), on_company=print, on_title=print
    )
    bench.work()
    return page


def _type(page: SecuritiesPage, text: str) -> None:
    page._field.setText(text)
    page._field.returnPressed.emit()


def _said(page: QWidget) -> str:
    labels = (label for label in page.findChildren(QLabel) if label.isVisibleTo(page))
    return "\n".join(label.text() for label in labels).replace("\u202f", " ")


def _buttons(page: QWidget, text: str) -> list[QPushButton]:
    buttons = page.findChildren(QPushButton)
    return [button for button in buttons if button.text() == text and button.isVisibleTo(page)]


class TestPage:
    """Le code et les dividendes sont toujours là : le nom ne suffit pas pour un ETF."""

    def test_before_typing_it_explains_the_code(self, bench: _Bench) -> None:
        said = _said(_open(bench))
        for text in (
            "Chaque action et chaque ETF a un code de 12 signes, unique au monde.",
            "Ajoute « acc » ou « dist » à ta recherche",
            "Iris n'est pas un conseiller financier",
            f"Liste du 26 décembre 2026 : {len(ALL)} titres échangés en Europe.",
            "Source: ESMA, FIRDS register.",
        ):
            assert text in said, text

    def test_each_result_shows_what_tells_it_apart(self, bench: _Bench) -> None:
        page = _open(bench)
        _type(page, "sp500")
        said = _said(page)
        assert "4 titres trouvés" in said
        assert "iShares Core S&P 500 UCITS ETF\nETF · garde ses dividendes\nIE00B5BMR087" in said
        assert "Dist (EUR)\nETF · verse ses dividendes\nLU0496786574" in said
        assert "Source: ESMA, FIRDS register." in said

    def test_the_page_follows_the_typing(self, bench: _Bench) -> None:
        page = _open(bench)
        page._field.setText("loreal")
        assert page._delay.isActive()
        page._delay.timeout.emit()
        assert "1 titre trouvé\nL'Oréal S.A.\nAction d'une société\nFR0000120321" in _said(page)
        page._field.setText("")
        page._delay.timeout.emit()
        assert "Le code ISIN" in _said(page)

    def test_same_name_is_not_same_security(self, bench: _Bench) -> None:
        page = _open(bench)
        _type(page, "total")
        said = _said(page)
        assert "TotalEnergies SE\nCertificat qui représente une action\nCA89157V1058" in said
        assert "Plusieurs titres portent le même nom" in said
        _type(page, "loreal")
        assert "Plusieurs titres portent le même nom" not in _said(page)

    @pytest.mark.parametrize(
        ("name", "is_risky"),
        [
            ("Xtrackers S&P 500 2x Leveraged Daily Swap", True),
            ("Amundi CAC 40 Daily (-2x) Inverse", True),
            ("Amundi CAC 40 Daily (2x) Leverage", True),
            ("BlackRock Euro Short Duration Bond", False),
            ("Amundi MSCI World 2XL", False),
        ],
    )
    def test_a_fund_that_multiplies_losses_is_pointed_out(
        self, bench: _Bench, name: str, is_risky: bool
    ) -> None:
        page = _open(bench, securities=(fund(SP500_DOUBLE.isin, name),))
        _type(page, SP500_DOUBLE.isin)
        assert ("multiplient les hausses et les pertes" in _said(page)) is is_risky

    def test_unclear_dividends_are_not_guessed(self, bench: _Bench) -> None:
        page = _open(bench)
        _type(page, WORLD_UNSURE.isin)
        said = _said(page)
        assert "ETF · dividendes à vérifier" in said
        assert "la liste officielle ne dit pas clairement" in said

    @pytest.mark.parametrize(
        ("typed", "answer"),
        [
            ("nvdia", "Rien ne s'écrit exactement comme ça. Tu cherchais peut-être :"),
            ("zzzz", "Rien trouvé"),
            ("FR0000120272", "Il y a une erreur dans ce code"),
            ("FR0000131906", "Ce titre n'est pas dans la liste"),
        ],
    )
    def test_every_dead_end_says_what_to_do(self, bench: _Bench, typed: str, answer: str) -> None:
        page = _open(bench)
        _type(page, typed)
        assert answer in _said(page)

    def test_too_many_results_say_so(self, bench: _Bench) -> None:
        many = [replace(TOTAL, isin=isin, name=f"Total {isin}") for isin in _codes(23)]
        page = _open(bench, securities=many)
        _type(page, "total")
        assert "Les 20 premiers sur 23. Ajoute un mot pour préciser." in _said(page)
        assert len(_buttons(page, "Copier")) == 20

    def test_the_code_is_copied(self, bench: _Bench) -> None:
        page = _open(bench)
        _type(page, "loreal")
        (button,) = _buttons(page, "Copier")
        button.click()
        assert QGuiApplication.clipboard().text() == LOREAL.isin
        assert _buttons(page, "Copié") == [button]

    def test_a_name_is_never_read_as_a_web_page(self, bench: _Bench) -> None:
        name = "<b>Total</b> <img src=x>"
        page = _open(bench, securities=(replace(TOTAL, name=name),))
        _type(page, TOTAL.isin)
        (label,) = (label for label in page.findChildren(QLabel) if label.text() == name)
        assert label.textFormat() is label.textFormat().PlainText

    def test_waiting_then_failing_then_trying_again(self, bench: _Bench) -> None:
        page = SecuritiesPage(
            theme_manager.current, bench.portfolio(), on_company=print, on_title=print
        )
        assert "Iris prépare la liste…" in _said(page)
        bench.work()
        assert "La liste n'est pas arrivée" in _said(page)
        bench.publish()
        (button,) = _buttons(page, "Réessayer")
        button.click()
        assert "Iris prépare la liste…" in _said(page)
        bench.work()
        assert "Le code ISIN" in _said(page)

    def test_switched_off_it_downloads_nothing(self, bench: _Bench) -> None:
        bench.publish()
        module = bench.portfolio()
        module.set_enabled(False)
        page = SecuritiesPage(theme_manager.current, module, on_company=print, on_title=print)
        assert not bench.waiting
        assert "Portfolio est en pause" in _said(page)
        assert not page._field.isVisibleTo(page)
        (button,) = _buttons(page, "Activer")
        button.click()
        bench.work()
        assert page._field.isVisibleTo(page)
        assert "Le code ISIN" in _said(page)

    def test_it_is_in_the_window_and_keeps_what_is_typed(self, bench: _Bench) -> None:
        bench.publish()
        window = HomeWindow(portfolio=bench.portfolio())
        window._navigate(SCREEN_PORTFOLIO_DETAIL)
        _buttons(window, "Actions et ETF")[0].click()
        bench.work()
        (page,) = window.findChildren(SecuritiesPage)
        _type(page, "loreal")
        window._refresh_live_data()
        assert window.findChildren(SecuritiesPage) == [page]
        assert page._field.text() == "loreal"

    def test_without_the_module_there_is_no_page(self, qt_app: QApplication) -> None:
        del qt_app
        window = HomeWindow()
        window._navigate(SCREEN_PORTFOLIO_DETAIL)
        assert window.findChildren(SecuritiesPage) == []


def test_every_kind_of_security_has_its_words() -> None:
    assert set(KIND_LABELS) == set(SecurityKind)
    assert set(INCOME_LABELS) == set(Income)


def test_everything_is_translated() -> None:
    texts = {*KIND_LABELS.values(), *INCOME_LABELS.values()}
    for node in ast.walk(ast.parse(inspect.getsource(securities_page))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
            (argument,) = node.args
            if isinstance(argument, ast.Constant):
                texts.add(argument.value)
    assert len(texts) > 20
    assert texts - set(_EN_TRANSLATIONS) == set()


def _codes(count: int) -> list[str]:
    """Codes ISIN corrects et tous différents."""
    return [isin_from_national_code("FR", f"{number:09}") for number in range(count)]
