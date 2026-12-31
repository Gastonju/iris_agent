"""Tests de la vue d'ensemble du Portfolio : court, mais jamais sans ce qui contredit."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from datetime import date, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.idea import Argument, ChangeRange, Doubt
from modules.portfolio.entities.trend import Gains, Topic, TrendBook, TrendKind
from modules.portfolio.portfolio import Portfolio
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.launcher.overview_page import IDEAS, TRENDS, OverviewPage
from shared.ui_theme.theme import THEMES, theme_manager
from tests._ideas import FILING, book, edition, idea
from tests._portfolio import shown_button, shown_text, started_portfolio, told_text
from tests._statements import TODAY
from tests._trends import currency_trend, trend, trend_book

Make = Callable[..., Portfolio]


@pytest.fixture
def make(qt_app: QApplication, tmp_path: Path) -> Iterator[Make]:
    """Construit un vrai module, avec les idées et les tendances demandées déjà reçues."""
    del qt_app
    made: list[Portfolio] = []

    def _make(
        trends: Mapping[Currency, TrendBook] | None = None,
        *,
        today: date = TODAY,
        received: bool = True,
        **changes: object,
    ) -> Portfolio:
        every = trends or dict.fromkeys(Currency, trend_book())
        files = edition(tmp_path / f"robot{len(made)}", book(**changes), trends=every)
        folder = tmp_path / f"pc{len(made)}"
        module = started_portfolio(folder, files if received else None, today)
        made.append(module)
        return module

    yield _make
    for module in made:
        module.stop()
    translator.set_language(DEFAULT_LANGUAGE)


def _page(module: Portfolio) -> OverviewPage:
    return OverviewPage(
        theme_manager.current, module, on_open=lambda tab: None, on_search=lambda text: None
    )


class TestIdeas:
    def test_an_idea_comes_with_its_doubt_its_dates_and_its_sources(self, make: Make) -> None:
        doubts = (Argument(Doubt.UNPAID_SALES, 0.9), Argument(Doubt.UNKNOWN_CAUSE))
        page = _page(make(ideas=(idea(arguments=doubts),)))
        said = shown_text(page)
        for text in (
            "Company Inc. (ABC)\nÉtats-Unis\n+60 %\nventes sur un an",
            "−40 %\ndepuis son plus haut, au 24 décembre 2026",
            "Ce que ses clients lui doivent monte plus vite que ses ventes : +90 % sur un an.",
            "ses comptes du 5 novembre 2026",
            "Market data by Sparcero.",
        ):
            assert text in said, text
        assert any(FILING in label.text() for label in page.findChildren(QLabel))

    def test_a_fall_of_its_own_is_not_hidden_by_its_neighbours(self, make: Make) -> None:
        """Ici, seul le premier argument est dit : son début seul rassurerait à tort."""
        told = idea(
            neighbours=ChangeRange(-0.3, -0.28),
            price=40.0,
            arguments=(
                Argument(Doubt.NEIGHBOURS_FELL, -0.28),
                Argument(Doubt.UNKNOWN_CAUSE, -0.43),
            ),
        )
        said = shown_text(_page(make(ideas=(told,))))
        assert "ont chuté aussi : la moitié ont perdu au moins 28 %. Elle a chuté bien plus" in said

    def test_seeing_them_here_is_enough(self, make: Make) -> None:
        module = make(ideas=(idea("1"), idea("2")))
        assert module.new_ideas == 2
        _page(module)
        assert module.new_ideas == 0

    def test_a_few_are_enough_here(self, make: Make) -> None:
        many = tuple(idea(str(n), name=f"Company {n}") for n in range(1, 6))
        said = shown_text(_page(make(ideas=many)))
        assert "Company 3 (ABC)" in said and "Company 4" not in said
        assert "Et 2 autres. Les sociétés sont par ordre alphabétique" in said
        assert "autres. Les sociétés" not in shown_text(_page(make(ideas=many[:3])))

    def test_no_idea_is_explained(self, make: Make) -> None:
        said = shown_text(_page(make(ideas=())))
        assert "Rien à étudier cette semaine" in said and "Pétrole" in said


class TestTrends:
    def test_one_topic_of_each_kind_with_what_to_beware_of(self, make: Make) -> None:
        gold = trend(Topic.GOLD, gains=Gains(0.001, 0.1, 0.1))
        falling = trend(
            Topic.CHINA, kind=TrendKind.COUNTRY, gains=Gains(-0.09, -0.1, 0.5), links=()
        )
        same = trend_book(trend(), gold, falling, currency_trend())
        page = _page(make(dict.fromkeys(Currency, same)))
        said = shown_text(page)
        for text in ("Pétrole", "+6 %", "Chine", "−9 %", "Dollar canadien", "face à l'euro"):
            assert text in said, text
        assert "Or" not in said.splitlines()
        assert "déjà +122 % en un an" in said and "ne rapporte rien toute seule" in said
        assert "Fonds Monde\npour comparer\n+5 %" in said
        assert "Cours jusqu'au 24 décembre 2026." in said

    def test_old_prices_hide_both_and_say_it(self, make: Make) -> None:
        said = shown_text(_page(make(today=TODAY + timedelta(days=30))))
        assert said.count("Des cours trop vieux") == 2
        assert "Pétrole" not in said and "Company Inc." not in said


class TestPage:
    def test_every_supplier_is_named_once(self, make: Make) -> None:
        said = shown_text(_page(make()))
        for notice in ("Market data by Sparcero.", "ETF data by Sparcero.", "Source: ECB"):
            assert said.count(notice) == 1, notice

    def test_nothing_received(self, make: Make) -> None:
        said = shown_text(_page(make(received=False)))
        assert "Rien à étudier pour l'instant" in said and "Pas encore de tendances" in said

    def test_paused_then_switched_on_from_the_page(self, make: Make) -> None:
        module = make()
        page = _page(module)
        (field,) = page.findChildren(QLineEdit)
        module.set_enabled(False)
        assert shown_text(page).count("Portfolio est en pause") == 1
        assert not field.isVisibleTo(page)
        shown_button(page, "Activer").click()
        assert "Pétrole" in shown_text(page) and field.isVisibleTo(page)

    def test_new_data_does_not_erase_what_is_being_typed(self, make: Make) -> None:
        module = make()
        page = _page(module)
        (field,) = page.findChildren(QLineEdit)
        field.setText("total")
        module.changed.emit()
        assert page.findChildren(QLineEdit) == [field] and field.text() == "total"

    def test_its_buttons_say_where_to_go(self, make: Make) -> None:
        opened: list[str] = []
        searched: list[str] = []
        page = OverviewPage(
            theme_manager.current, make(), on_open=opened.append, on_search=searched.append
        )
        for name in ("Tout voir : Sociétés à étudier", "Tout voir : Tendances"):
            next(
                b
                for b in page.findChildren(type(shown_button(page, "Chercher")))
                if b.accessibleName() == name
            ).click()
        assert opened == [IDEAS, TRENDS]
        (field,) = page.findChildren(QLineEdit)
        field.setText("total")
        QTest.keyClick(field, Qt.Key.Key_Return)
        shown_button(page, "Chercher").click()
        assert searched == ["total", "total"]


@pytest.mark.parametrize("theme_name", sorted(THEMES))
def test_in_english_in_every_theme(make: Make, theme_name: str) -> None:
    translator.set_language("en")
    page = OverviewPage(
        THEMES[theme_name], make(), on_open=lambda tab: None, on_search=lambda text: None
    )
    said = told_text(page)
    for text in (
        "−40%\nsince its high, on 24 December 2026",
        "already +122% in a year",
        "Prices up to 24 December 2026.",
    ):
        assert text in said, text
