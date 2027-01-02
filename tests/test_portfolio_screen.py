"""Tests de l'écran du Portfolio : où il s'ouvre, et ses onglets."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QWidget

from modules.portfolio.portfolio import Portfolio
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import holdings_page, overview_page, portfolio_screen
from shared.launcher.economy_page import EconomyPage
from shared.launcher.holdings_page import HoldingsPage
from shared.launcher.home_window import SCREEN_MODULES, SCREEN_PORTFOLIO_DETAIL, HomeWindow
from shared.launcher.ideas_page import DISCLAIMER, IdeasPage
from shared.launcher.module_catalog import PORTFOLIO_KEY
from shared.launcher.news_page import NewsPage
from shared.launcher.overview_page import SECURITIES, OverviewPage
from shared.launcher.portfolio_screen import TABS, UPDATE_NOTICE, PortfolioScreen
from shared.launcher.qml_sidebar_widget import SidebarQmlWidget
from shared.launcher.securities_page import SecuritiesPage
from shared.launcher.trends_page import TrendsPage
from shared.launcher.widgets import ToggleSwitch
from shared.launcher.young_page import YoungPage
from shared.ui_theme.theme import theme_manager
from tests._ideas import book, edition, idea
from tests._portfolio import shown_button, shown_text, started_portfolio


@pytest.fixture
def module(qt_app: QApplication, tmp_path: Path) -> Iterator[Portfolio]:
    del qt_app
    made = started_portfolio(tmp_path / "pc", edition(tmp_path / "robot", book()))
    yield made
    made.stop()


def _shown(screen: QWidget, kind: type[QWidget]) -> bool:
    return any(page.isVisibleTo(screen) for page in screen.findChildren(kind))


class TestWhereItIs:
    """Dans le module, comme les pages des autres modules."""

    def test_the_sidebar_does_not_name_its_pages(self, module: Portfolio) -> None:
        window = HomeWindow(portfolio=module)
        sidebar = window.findChild(SidebarQmlWidget)
        assert sidebar is not None
        root = sidebar.rootObject()
        assert root is not None
        entries = root.property("navItems")
        entries = entries.toVariant() if hasattr(entries, "toVariant") else entries
        labels = {entry["label"] for entry in entries}
        assert {"Accueil", "Bilan", "Modules"} <= labels
        assert not labels & {*TABS, "Portfolio"}

    def test_it_opens_from_the_modules_screen_and_goes_back_there(self, module: Portfolio) -> None:
        window = HomeWindow(portfolio=module)
        window._navigate(SCREEN_MODULES)
        shown_button(window, "Ouvrir").click()
        assert window._active_screen == SCREEN_PORTFOLIO_DETAIL
        shown_button(window, "Modules").click()
        assert window._active_screen == SCREEN_MODULES

    def test_it_can_ask_to_be_opened(self, module: Portfolio) -> None:
        window = HomeWindow(portfolio=module)
        window.open_module_settings(PORTFOLIO_KEY)
        assert window.findChildren(PortfolioScreen)


class TestNeedsUpdate:
    """Des données trop récentes pour cet Iris : attendre ne sert à rien, il faut le dire."""

    def test_it_is_said_above_the_tabs_as_soon_as_it_is_known(
        self, module: Portfolio, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        screen = PortfolioScreen(theme_manager.current, module, lambda: None)
        assert UPDATE_NOTICE not in shown_text(screen)
        monkeypatch.setattr(Portfolio, "needs_update", property(lambda module: True))
        module.changed.emit()
        assert UPDATE_NOTICE in shown_text(screen)
        shown_button(screen, "Tendances").click()
        assert UPDATE_NOTICE in shown_text(screen)


class TestTabs:
    """Une page à la fois, et toujours le même rappel au-dessus."""

    def test_each_tab_shows_its_page_under_the_disclaimer(self, module: Portfolio) -> None:
        screen = PortfolioScreen(theme_manager.current, module, lambda: None)
        assert _shown(screen, OverviewPage) and not _shown(screen, SecuritiesPage)
        pages = (
            OverviewPage,
            HoldingsPage,
            IdeasPage,
            TrendsPage,
            NewsPage,
            EconomyPage,
            YoungPage,
            SecuritiesPage,
        )
        for title, page in zip(TABS, pages, strict=True):
            shown_button(screen, title).click()
            assert shown_button(screen, title).isChecked()
            assert [other for other in pages if _shown(screen, other)] == [page]
            said = shown_text(screen)
            # Le portefeuille parle de la personne : il a sa propre phrase, et jamais l'autre.
            own = page is HoldingsPage
            assert (DISCLAIMER in said, holdings_page.DISCLAIMER in said) == (not own, own)
            assert "Iris n'est pas un conseiller financier." in said

    def test_the_overview_leads_to_each_page(self, module: Portfolio) -> None:
        screen = PortfolioScreen(theme_manager.current, module, lambda: None)
        see_all = [
            found
            for found in screen.findChildren(QPushButton)
            if found.text() == "Tout voir →" and found.isVisibleTo(screen)
        ]
        assert [button.accessibleName() for button in see_all] == [
            "Tout voir : Ton portefeuille",
            "Tout voir : Tendances",
            "Tout voir : Actualité",
            "Tout voir : Sociétés à étudier",
        ]
        see_all[1].click()
        assert _shown(screen, TrendsPage) and shown_button(screen, "Tendances").isChecked()

    def test_a_search_continues_where_the_securities_are(self, module: Portfolio) -> None:
        screen = PortfolioScreen(theme_manager.current, module, lambda: None)
        screen.findChildren(QLineEdit)[0].setText("msci world")
        shown_button(screen, "Chercher").click()
        assert _shown(screen, SecuritiesPage) and shown_button(screen, SECURITIES).isChecked()
        fields = [field for field in screen.findChildren(QLineEdit) if field.isVisibleTo(screen)]
        assert [field.text() for field in fields] == ["msci world"]

    def test_ideas_that_arrive_behind_another_tab_are_still_new(
        self, module: Portfolio, tmp_path: Path
    ) -> None:
        screen = PortfolioScreen(theme_manager.current, module, lambda: None)
        assert module.new_ideas == 0
        shown_button(screen, "Actions et ETF").click()
        # Ce que fait l'application au tour de boucle suivant.
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        fresh = edition(tmp_path / "next", book(ideas=(idea("2"),)), "20261227T041755Z")
        for old in (tmp_path / "robot" / "20261226T041755Z").iterdir():
            old.unlink()
        for new in fresh.iterdir():
            new.replace(tmp_path / "robot" / "20261226T041755Z" / new.name)
        module._ask()
        assert module.new_ideas == 1
        shown_button(screen, "Sociétés à étudier").click()
        shown_button(screen, "Voir la liste").click()
        assert module.new_ideas == 0

    def test_the_state_of_the_module_follows_what_it_does(self, module: Portfolio) -> None:
        screen = PortfolioScreen(theme_manager.current, module, lambda: None)
        assert "Actif" in shown_text(screen)
        screen.findChildren(ToggleSwitch)[0].toggled.emit(False)
        said = shown_text(screen)
        assert "En pause" in said and "Actif" not in said
        assert said.count("Portfolio est en pause") == 1
        assert "Devise" not in {
            found.accessibleName()
            for found in screen.findChildren(QPushButton)
            if found.isVisibleTo(screen)
        }
        shown_button(screen, "Activer").click()
        assert "Actif" in shown_text(screen)


def test_everything_is_translated() -> None:
    texts = {*TABS, DISCLAIMER}
    for source in (portfolio_screen, overview_page):
        for node in ast.walk(ast.parse(inspect.getsource(source))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
                (argument,) = node.args
                if isinstance(argument, ast.Constant):
                    texts.add(argument.value)
    assert texts - set(_EN_TRANSLATIONS) == set()
