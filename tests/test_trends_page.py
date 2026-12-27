"""Tests de l'onglet « Tendances » : ce qui se voit sans cliquer, le détail et les choix."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.trend import Caveat, Gains, Topic, Trend, TrendBook, TrendKind
from modules.portfolio.portfolio import Portfolio
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import trends_page
from shared.launcher.portfolio_screen import PortfolioScreen
from shared.launcher.trends_page import (
    AGAINST_LABELS,
    CAVEAT_TEXTS,
    KIND_LABELS,
    TOPIC_LABELS,
    TrendsPage,
    caveat_text,
    first_of_each_kind,
    most_unusual_first,
)
from shared.ui_theme.theme import THEMES, theme_manager
from tests._ideas import book, edition
from tests._portfolio import pick, shown_button, shown_text, started_portfolio
from tests._statements import TODAY
from tests._trends import currency_trend, trend, trend_book

Make = Callable[..., Portfolio]
_CALM = Gains(0.01, 0.02, 0.03)


@pytest.fixture
def make(qt_app: QApplication, tmp_path: Path) -> Iterator[Make]:
    """Construit un vrai module, avec les tendances demandées déjà reçues."""
    del qt_app
    made: list[Portfolio] = []

    def _make(
        *trends: Trend,
        in_dollars: TrendBook | None = None,
        today: date = TODAY,
        received: bool = True,
        **changes: object,
    ) -> Portfolio:
        in_euros = trend_book(*trends, **changes)
        books = {**dict.fromkeys(Currency, in_euros), Currency.DOLLAR: in_dollars or in_euros}
        files = edition(tmp_path / f"robot{len(made)}", book(), trends=books)
        module = started_portfolio(
            tmp_path / f"pc{len(made)}", files if received else None, today=today
        )
        made.append(module)
        return module

    yield _make
    for module in made:
        module.stop()
    translator.set_language(DEFAULT_LANGUAGE)


def _page(module: Portfolio) -> TrendsPage:
    return TrendsPage(theme_manager.current, module, on_product=print)


def _names(page: TrendsPage) -> list[str]:
    """Sujets affichés, de haut en bas."""
    known = set(TOPIC_LABELS.values())
    labels = [found for found in page.findChildren(QLabel) if found.isVisibleTo(page)]
    return [label.text() for label in labels if label.text() in known]


class TestCard:
    """Un sujet se juge sans cliquer, et son détail dit d'où viennent les chiffres."""

    def test_what_contradicts_it_is_there_without_a_click(self, make: Make) -> None:
        said = shown_text(_page(make()))
        assert "Pétrole" in said and "+122 %" in said and "+46 %" in said and "+6 %" in said
        assert "Déjà +122 % en un an : une grande partie de la hausse est peut-être passée." in said
        assert "Une devise ne rapporte rien toute seule." in said
        assert "Pour comparer : le fonds Monde" in said and "+18 %" in said

    def test_the_detail_opens_and_closes(self, make: Make) -> None:
        page = _page(make(trend()))
        assert "Produits à étudier" not in shown_text(page)
        shown_button(page, "Détail").click()
        said = shown_text(page)
        for text in (
            "Son prix bouge 3,5 fois plus que le fonds Monde, à la hausse comme à la baisse.",
            "Ces produits suivent des contrats à terme, pas la matière elle-même",
            "Dans le même sens : Sociétés de l'énergie (0,65).",
            "En sens inverse : Inde (0,62).",
            "On lit souvent qu'il y a un lien avec « Dollar canadien ». Il se voit en EUR (0,54), "
            "presque plus en USD (0,22) : c'est surtout la monnaie qui bouge.",
            "WisdomTree Brent Crude Oil",
            "JE00B78CGV99",
            "0,49 % de frais par an",
            "frais à vérifier",
            "Frais annoncés, sans le coût de l'échange avec la banque",
            "Mesuré avec WisdomTree Brent Crude Oil, sans les dividendes versés, "
            "jusqu'au 24 décembre 2026.",
        ):
            assert text in said, text
        shown_button(page, "Fermer").click()
        assert "Produits à étudier" not in shown_text(page)

    def test_a_currency_has_no_product(self, make: Make) -> None:
        page = _page(make(currency_trend()))
        assert "face à l'euro" in shown_text(page)
        shown_button(page, "Détail").click()
        said = shown_text(page)
        assert "Dans le même sens : Pétrole (0,54)." in said
        assert "D'après les taux de la Banque centrale européenne" in said
        assert "Produits à étudier" not in said and "À savoir aussi" not in said

    def test_no_link_is_said_rather_than_hidden(self, make: Make) -> None:
        page = _page(make(trend(links=()), checks=()))
        shown_button(page, "Détail").click()
        said = shown_text(page)
        assert "Rien de net sur un an" in said
        assert "0 : aucun lien" not in said and "On lit souvent" not in said

    def test_the_study_behind_fashionable_themes_is_one_click_away(self, make: Make) -> None:
        page = _page(make(trend(Topic.CYBERSECURITY, caveats=(Caveat.FASHION,))))
        shown_button(page, "Détail").click()
        links = [found.text() for found in page.findChildren(QLabel) if "<a href" in found.text()]
        assert len(links) == 1 and 'href="https://www.nber.org/papers/w28369"' in links[0]

    def test_an_unknown_change_is_a_dash_not_a_zero(self, make: Make) -> None:
        page = _page(make(trend(gains=Gains(0.06, 0.46, None), caveats=(Caveat.SHAKY,))))
        said = shown_text(page)
        assert "–" in said.splitlines() and "+0 %" not in said

    def test_a_name_cannot_change_the_page(self, make: Make) -> None:
        (first, *_) = trend().products
        bad = type(first)(first.isin, "<b>Or</b> gratuit", None)
        page = _page(make(trend(products=(bad,))))
        shown_button(page, "Détail").click()
        labels = [found for found in page.findChildren(QLabel) if "gratuit" in found.text()]
        assert {found.textFormat() for found in labels} == {Qt.TextFormat.PlainText}
        assert "<b>Or</b> gratuit" in {found.text() for found in labels}


@pytest.mark.parametrize(
    ("caveat", "expected"),
    [
        (Caveat.TURNED, "−14 % depuis son plus haut des six derniers mois"),
        (Caveat.BEHIND_WORLD, "+122 % contre +18 %"),
        (Caveat.SHAKY, "3,5 fois plus"),
    ],
)
def test_warnings_say_their_figure(caveat: Caveat, expected: str) -> None:
    said = caveat_text(caveat, trend(), trend_book().world)
    assert expected in said.replace("\xa0", " ").replace("\u202f", " ")


class TestOrderAndChoices:
    """Ce qui sort de l'ordinaire d'abord, mais rien n'est caché pour de bon."""

    def test_the_most_restless_prices_are_not_always_first(self) -> None:
        restless = trend(Topic.GAS, gains=Gains(0.10, 0.1, 0.1), shake=5.0)
        calm = trend(Topic.GOLD, gains=Gains(-0.04, 0.1, 0.1), shake=1.0)
        still = trend(Topic.COPPER, gains=Gains(None, 0.1, 0.1), shake=1.0)
        found = most_unusual_first([still, restless, calm])
        assert [one.topic for one in found] == [Topic.GOLD, Topic.GAS, Topic.COPPER]

    def test_a_price_that_never_moves_does_not_break_the_order(self) -> None:
        assert most_unusual_first([trend(shake=0.0)])

    def test_every_topic_is_one_click_away_even_those_that_fall(self, make: Make) -> None:
        raw = [topic for topic in Topic if topic not in (Topic.EURO, Topic.DOLLAR)][:12]
        module = make(
            *(
                trend(topic, gains=Gains(-0.01 * rank, -0.2, -0.3), links=())
                for rank, topic in enumerate(raw)
            )
        )
        page = _page(module)
        assert len(_names(page)) == 2
        shown_button(page, "Matières premières").click()
        assert len(_names(page)) == 8
        shown_button(page, "Voir les 12 sujets").click()
        assert len(_names(page)) == 12
        shown_button(page, "Tout").click()
        shown_button(page, "Voir les 12 sujets").click()
        assert len(_names(page)) == 12

    def test_no_family_takes_all_the_room(self) -> None:
        money = [currency_trend(topic) for topic in (Topic.YEN, Topic.YUAN, Topic.RAND)]
        ranked = [*money, trend(Topic.GOLD), trend(Topic.OIL), trend(Topic.GAS)]
        kept = [found.topic for found in first_of_each_kind(ranked, 2)]
        assert kept == [Topic.YEN, Topic.YUAN, Topic.GOLD, Topic.OIL]

    def test_one_family_at_a_time(self, make: Make) -> None:
        page = _page(make())
        assert set(_names(page)) == {"Pétrole", "Dollar canadien"}
        shown_button(page, "Devises").click()
        assert _names(page) == ["Dollar canadien"]
        assert shown_button(page, "Devises").isChecked()
        shown_button(page, "Tout").click()
        assert len(_names(page)) == 2

    def test_a_family_without_any_measure_says_so(self, make: Make) -> None:
        page = _page(make())
        shown_button(page, "Pays").click()
        assert _names(page) == []
        assert "Aucun sujet de cette famille n'a pu être mesuré cette nuit." in shown_text(page)

    def test_every_measure_changes_with_the_currency(self, make: Make) -> None:
        dollars = trend_book(
            trend(gains=Gains(0.05, 0.40, 1.40)),
            currency_trend(links=()),
            world=Gains(0.04, 0.06, 0.31),
        )
        page = PortfolioScreen(theme_manager.current, make(in_dollars=dollars), lambda: None)
        shown_button(page, "Tendances").click()
        assert "+122 %" in shown_text(page)
        pick(page, "Devise", "Dollar américain")
        said = shown_text(page)
        assert "+140 %" in said and "+31 %" in said and "face au dollar" in said
        assert "+122 %" not in said and "face à l'euro" not in said


class TestNothingToShow:
    def test_old_prices(self, make: Make) -> None:
        page = _page(make(today=TODAY + timedelta(days=15)))
        said = shown_text(page)
        assert "Des cours trop vieux" in said and "24 décembre 2026" in said
        assert _names(page) == []

    def test_nothing_received(self, make: Make) -> None:
        said = shown_text(_page(make(received=False)))
        assert "Pas encore de tendances" in said and "Il réessaiera tout seul" in said

    def test_still_starting(self, make: Make) -> None:
        module = make(received=False)
        module._has_asked = False
        assert "Iris va chercher les tendances…" in shown_text(_page(module))

    def test_paused_then_switched_on_from_the_page(self, make: Make) -> None:
        module = make()
        page = _page(module)
        module.set_enabled(False)
        assert "Iris ne va plus chercher les tendances." in shown_text(page)
        assert _names(page) == []
        shown_button(page, "Activer").click()
        assert len(_names(page)) == 2


def test_the_limits_and_the_sources_are_always_there(make: Make) -> None:
    said = shown_text(_page(make()))
    for text in (
        "Iris ne sait pas pourquoi un prix bouge",
        "Un lien mesuré n'est pas une cause",
        "aucun n'est retiré quand il baisse",
        "Market data by Sparcero",
        "ETF data by Sparcero",
        "Source: ECB statistics.",
        "Euronext",
    ):
        assert text in said, text


def test_every_code_has_a_text() -> None:
    """Un code sans texte ferait tomber la page le jour où il apparaît."""
    assert set(TOPIC_LABELS) == set(Topic)
    assert set(KIND_LABELS) == set(TrendKind)
    assert set(CAVEAT_TEXTS) == set(Caveat)
    assert set(AGAINST_LABELS) == set(Currency)
    assert len(set(TOPIC_LABELS.values())) == len(Topic)


def test_every_text_of_the_page_is_translated() -> None:
    texts = {"Tendances", "Tout"}
    for node in ast.walk(ast.parse(inspect.getsource(trends_page))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
            if isinstance(node.args[0], ast.Constant):
                texts.add(node.args[0].value)
    for labels in (TOPIC_LABELS, KIND_LABELS, CAVEAT_TEXTS, AGAINST_LABELS):
        texts |= set(labels.values())
    assert len(texts) > 90
    assert texts <= set(_EN_TRANSLATIONS), texts - set(_EN_TRANSLATIONS)


@pytest.mark.parametrize("theme_name", sorted(THEMES))
def test_the_page_in_english_in_every_theme(make: Make, theme_name: str) -> None:
    translator.set_language("en")
    page = TrendsPage(THEMES[theme_name], make(trend()), on_product=print)
    shown_button(page, "Details").click()
    said = shown_text(page)
    for text in (
        "Already +122% in a year: much of the rise may be over.",
        "In the same direction: Energy companies (0.65).",
        "0.49% in fees a year",
        "runs from 24 November 2026 to 24 December 2026",
    ):
        assert text in said, text
