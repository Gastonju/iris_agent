"""Tests de l'écran du Portfolio : où il s'ouvre, et ses onglets."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QWidget

from modules.portfolio.portfolio import Portfolio
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import portfolio_screen
from shared.launcher.home_window import SCREEN_MODULES, SCREEN_PORTFOLIO_DETAIL, HomeWindow
from shared.launcher.ideas_page import DISCLAIMER, IdeasPage
from shared.launcher.module_catalog import PORTFOLIO_KEY
from shared.launcher.portfolio_screen import TABS, PortfolioScreen
from shared.launcher.qml_sidebar_widget import SidebarQmlWidget
from shared.launcher.securities_page import SecuritiesPage
from shared.launcher.widgets import ToggleSwitch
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


class TestTabs:
    """Une page à la fois, et toujours le même rappel au-dessus."""

    def test_each_tab_shows_its_page_under_the_disclaimer(self, module: Portfolio) -> None:
        screen = PortfolioScreen(theme_manager.current, module, lambda: None)
        assert _shown(screen, IdeasPage) and not _shown(screen, SecuritiesPage)
        for title, page in TABS.items():
            shown_button(screen, title).click()
            assert shown_button(screen, title).isChecked()
            assert [other for other in TABS.values() if _shown(screen, other)] == [page]  # type: ignore[arg-type]
            assert DISCLAIMER in shown_text(screen)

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
        shown_button(screen, "Idées").click()
        assert module.new_ideas == 0

    def test_the_state_of_the_module_follows_what_it_does(self, module: Portfolio) -> None:
        screen = PortfolioScreen(theme_manager.current, module, lambda: None)
        assert "Actif" in shown_text(screen)
        screen.findChildren(ToggleSwitch)[0].toggled.emit(False)
        said = shown_text(screen)
        assert "En pause" in said and "Actif" not in said
        assert "Portfolio est en pause" in said
        shown_button(screen, "Activer").click()
        assert "Actif" in shown_text(screen)


def test_everything_is_translated() -> None:
    texts = {*TABS, DISCLAIMER}
    for node in ast.walk(ast.parse(inspect.getsource(portfolio_screen))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
            (argument,) = node.args
            if isinstance(argument, ast.Constant):
                texts.add(argument.value)
    assert texts - set(_EN_TRANSLATIONS) == set()
