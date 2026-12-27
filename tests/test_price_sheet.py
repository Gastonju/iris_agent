"""Fiche d'un titre d'après ses cours : ce qu'elle calcule, et ce que la page en dit."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Callable, Iterator, Mapping
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QWidget

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.holding import Place
from modules.portfolio.entities.index_fund import IndexFund, IndexFundBook, Likeness
from modules.portfolio.entities.price_history import HistoryBook, PriceHistory
from modules.portfolio.entities.price_sheet import PriceSheet
from modules.portfolio.entities.security import Income, SecurityKind
from modules.portfolio.portfolio import Portfolio
from modules.portfolio.use_cases.read_prices import read_prices
from shared.i18n import DEFAULT_LANGUAGE, long_date, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import fund_cards, live_price, price_chart, price_page
from shared.launcher.charts import scale_step
from shared.launcher.company_page import CompanyPage
from shared.launcher.holdings_page import HoldingsPage
from shared.launcher.live_price import build_live_link
from shared.launcher.price_chart import PriceChart
from shared.launcher.price_page import PricePage, Title
from shared.launcher.securities_page import SecuritiesPage
from shared.launcher.trends_page import TrendsPage
from shared.ui_theme.theme import THEMES, theme_manager
from tests._funds import FUND_PAGE, code, contents_book, index_fund, index_fund_book
from tests._holdings import (
    LVMH,
    SP500,
    SP500_HEDGED,
    SP500_HEDGED_NAME,
    SP500_NAME,
    UNTIL,
    WORLD,
    WORLD_NAME,
    closes,
    price_book,
    purchase,
    rate_book,
    wave,
)
from tests._ideas import book, edition
from tests._portfolio import shown_button, shown_text, started_portfolio
from tests._securities import TOTAL, securities_edition
from tests._trends import trend, trend_book

Make = Callable[..., Portfolio]
_YEAR = 52


def _read(
    prices: HistoryBook,
    isin: str = SP500,
    name: str = SP500_NAME,
    kind: SecurityKind = SecurityKind.FUND,
    currency: Currency = Currency.EURO,
    **rates: object,
) -> PriceSheet | None:
    return read_prices(isin, name, kind, prices, rate_book(**rates), currency, 0.02)  # type: ignore[arg-type]


def _sheet(prices: HistoryBook, **changes: object) -> PriceSheet:
    found = _read(prices, **changes)  # type: ignore[arg-type]
    assert found is not None
    return found


def _steady(step: float, weeks: int = 64) -> list[float]:
    return closes([step] * weeks)


# ─── Le calcul ────────────────────────────────────────────────────────────────


class TestSheet:
    def test_each_stretch_is_compared_with_the_world_on_the_same_weeks(self) -> None:
        sheet = _sheet(price_book({SP500: _steady(0.01), WORLD: _steady(0.005)}))
        assert [known.weeks for known in sheet.stretches] == [4, 26, 52]
        for known in sheet.stretches:
            assert known.own == pytest.approx(1.01**known.weeks - 1)
            assert known.world == pytest.approx(1.005**known.weeks - 1)

    def test_the_curves_start_from_zero_and_cover_one_year(self) -> None:
        sheet = _sheet(price_book({SP500: _steady(0.01), WORLD: _steady(0.005)}))
        assert len(sheet.weeks) == len(sheet.own_path) == len(sheet.world_path) == _YEAR + 1
        assert (sheet.weeks[0], sheet.weeks[-1]) == (UNTIL - timedelta(weeks=_YEAR), UNTIL)
        assert (sheet.own_path[0], sheet.world_path[0]) == (0, 0)
        assert sheet.own_path[-1] == pytest.approx(sheet.stretches[-1].own)
        assert sheet.world_path[-1] == pytest.approx(sheet.stretches[-1].world)

    def test_a_fund_that_moves_twice_as_much(self) -> None:
        sheet = _sheet(price_book({SP500: closes(wave(1, 0.02)), WORLD: closes(wave(1, 0.01))}))
        assert sheet.shake == pytest.approx(2)
        assert sheet.risk is not None
        assert sheet.risk.beta == pytest.approx(2)
        assert sheet.risk.world_share == pytest.approx(1)

    def test_a_recent_title_has_no_year_and_no_risk(self) -> None:
        young = closes(wave(1, weeks=10))
        sheet = _sheet(price_book({SP500: young, WORLD: closes(wave(1))}))
        month, half_year, year = sheet.stretches
        assert month.own is not None
        assert (half_year.own, year.own, sheet.risk, sheet.shake) == (None, None, None, None)
        assert half_year.world is not None and year.world is not None
        assert len(sheet.own_path) == len(sheet.world_path) == 11
        assert (sheet.own_path[0], sheet.world_path[0]) == (0, 0)

    def test_the_dollar_that_falls_is_in_the_price_of_an_american_fund(self) -> None:
        """Le fonds ne bouge pas en dollars, et le dollar perd 10 % : en euros, il perd autant."""
        fallen = UNTIL - timedelta(weeks=20)

        def dollars(day: date) -> float:
            return 1.0 if day < fallen else 1.0 / 0.9

        prices = price_book({SP500: [100.0] * 44 + [90.0] * 21, WORLD: _steady(0)})
        in_euros = _sheet(prices, USD=dollars)
        in_dollars = _sheet(prices, currency=Currency.DOLLAR, USD=dollars)
        assert in_euros.stretches[-1].own == pytest.approx(-0.1)
        assert in_dollars.stretches[-1].own == pytest.approx(0)
        assert (in_dollars.price, in_dollars.currency) == (pytest.approx(100), "USD")
        assert in_euros.exposure.currency == "USD"

    def test_a_protected_fund_no_longer_depends_on_the_dollar(self) -> None:
        prices = price_book({SP500_HEDGED: closes(wave(1)), WORLD: closes(wave(2))})
        sheet = _sheet(prices, isin=SP500_HEDGED, name=SP500_HEDGED_NAME)
        assert sheet.exposure.is_hedged
        assert (sheet.exposure.currency, sheet.exposure.place) == ("EUR", Place.UNITED_STATES)

    def test_the_world_fund_is_not_compared_with_itself_as_if_it_were_another(self) -> None:
        sheet = _sheet(price_book({WORLD: closes(wave(1))}), isin=WORLD, name=WORLD_NAME)
        assert sheet.is_world and sheet.shake == pytest.approx(1)

    @pytest.mark.parametrize("missing", [SP500, WORLD])
    def test_without_a_recent_price_there_is_no_sheet(self, missing: str) -> None:
        known = price_book({SP500: closes(wave(1)), WORLD: closes(wave(2))})
        old = PriceHistory(UNTIL - timedelta(days=15), 100.0, known.histories[missing].closes)
        for histories in (
            {**known.histories, missing: old},
            {isin: found for isin, found in known.histories.items() if isin != missing},
        ):
            assert _read(HistoryBook(known.until, known.weeks, histories)) is None

    def test_a_world_that_does_not_move_measures_nothing(self) -> None:
        sheet = _sheet(price_book({SP500: closes(wave(1)), WORLD: _steady(0)}))
        assert sheet.shake is None

    def test_the_week_in_progress_is_not_a_full_week(self) -> None:
        """Un mercredi : le dernier cours est celui du jour, les évolutions s'arrêtent vendredi."""
        prices = price_book({SP500: _steady(0.01), WORLD: _steady(0.01)}, UNTIL - timedelta(days=2))
        sheet = _sheet(prices)
        assert sheet.price == pytest.approx(100 * 1.01**64)
        assert sheet.weeks[-1] == UNTIL - timedelta(weeks=1)
        assert sheet.own_path[-1] == pytest.approx(1.01**_YEAR - 1)


# ─── La courbe ────────────────────────────────────────────────────────────────


class TestChart:
    @pytest.mark.parametrize(
        ("low", "high", "step"),
        [(0, 0.1, 0.05), (-0.02, 0.02, 0.01), (0, 0.4, 0.1), (0, 0, 0.005), (-0.5, 3, 1)],
    )
    def test_the_marks_are_round_and_few(self, low: float, high: float, step: float) -> None:
        assert scale_step(low, high) == pytest.approx(step)

    def test_pointing_at_a_day_gives_both_figures(self, qt_app: QApplication) -> None:
        days = [UNTIL - timedelta(weeks=n) for n in (2, 1, 0)]
        chart = PriceChart(theme_manager.current, days, (0, 0.05, -0.1), (0, 0.01, 0.02))
        chart.resize(400, 200)
        assert chart.accessibleName().startswith("18 décembre 2026")
        first = QPointF(0, 50)
        move = QMouseEvent(
            QEvent.Type.MouseMove,
            first,
            chart.mapToGlobal(first),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        qt_app.sendEvent(chart, move)
        assert chart._pointed == 0
        assert not chart.grab().isNull()
        qt_app.sendEvent(chart, QEvent(QEvent.Type.Leave))
        assert chart._pointed is None
        said = chart.text_at(1).replace("\u202f", " ")
        assert said == "11 décembre 2026 : +5,0 %, fonds Monde +1,0 %"

    def test_the_two_lines_differ_without_their_colours(self, qt_app: QApplication) -> None:
        del qt_app
        days = [UNTIL - timedelta(weeks=1), UNTIL]
        own, world = 0.037, 0.013
        chart = PriceChart(theme_manager.current, days, (own, own), (world, world))
        chart.resize(400, 200)
        image = chart.grab().toImage()

        def gaps(value: float) -> int:
            left, right = chart._at(0, value), chart._at(1, value)
            columns = range(round(left.x()) + 5, round(right.x()) - 15)
            row = [image.pixelColor(x, round(left.y())).name() for x in columns]
            return sum(before != after for before, after in pairwise(row))

        assert gaps(own) == 0
        assert gaps(world) > 20

    def test_flat_prices_can_be_drawn(self, qt_app: QApplication) -> None:
        del qt_app
        days = [UNTIL - timedelta(weeks=1), UNTIL]
        assert not PriceChart(theme_manager.current, days, (0, 0), (0, 0)).grab().isNull()


# ─── La page ──────────────────────────────────────────────────────────────────


@pytest.fixture
def make(qt_app: QApplication, tmp_path: Path) -> Iterator[Make]:
    """Construit un vrai module, avec ces cours en ligne."""
    del qt_app
    made: list[Portfolio] = []

    def _make(
        series: Mapping[str, list[float]] | None = None, received: bool = True, **files: object
    ) -> Portfolio:
        known = price_book(
            series or {WORLD: closes(wave(1)), SP500: closes(wave(1, 0.02)), LVMH: closes(wave(2))}
        )
        units = {**dict.fromkeys(Currency, 1.25), "EUR": 1.0}
        online = edition(
            tmp_path / f"robot{len(made)}",
            book(),
            prices=known,
            rates={week: units for week in known.weeks},
            **files,
        )
        module = started_portfolio(
            tmp_path / f"pc{len(made)}",
            online if received else None,
            securities=securities_edition(tmp_path / f"list{len(made)}"),
        )
        made.append(module)
        return module

    yield _make
    for module in made:
        module.stop()
    translator.set_language(DEFAULT_LANGUAGE)


def _nothing() -> None:
    return None


def _page(module: Portfolio, title: Title, theme: str = "light") -> PricePage:
    return PricePage(THEMES[theme], module, title, on_back=_nothing, on_company=_nothing)


def _beside(own: IndexFund) -> IndexFundBook:
    """Cet ETF, un autre du même indice, et un troisième qui cache quelque chose."""
    hedged = index_fund(3, likeness=Likeness.HEDGED, gap=None, margin=None)
    return index_fund_book(own, index_fund(2, gap=0.003), hedged)


_AMERICAN = Title(SP500, SP500_NAME, "fund", "kept")
_WORLD = Title(WORLD, WORLD_NAME, "fund", "kept")


class TestPage:
    def test_nothing_is_downloaded_before_a_sheet_is_asked(self, make: Make) -> None:
        module = make()
        assert not module.price_sheets.knows(SP500)
        page = _page(module, _AMERICAN)
        assert module.price_sheets.knows(SP500)
        assert SP500_NAME in shown_text(page)
        # Regarder une fiche ne crée pas un portefeuille.
        assert module.holdings.purchases == ()

    def test_a_fund_bought_in_euros_that_depends_on_the_dollar(self, make: Make) -> None:
        said = shown_text(_page(make(), _AMERICAN))
        for text in (
            "ETF · garde ses dividendes · " + SP500,
            "Endroit\nÉtats-Unis",
            "Monnaie\nDollar américain\nIl dépend de cette monnaie même s'il s'achète en euros",
            "2,0 fois",
            "ceux du fonds Monde",
            "Une semaine sur vingt\nil a perdu plus que cela\n−2,0 %",
            "Ces semaines-là\nperte moyenne\n−2,0 %",
            "Il bouge presque toujours avec le fonds Monde (100 % de ses mouvements)",
            "D'après le nom du fonds : Iris ne connaît pas son contenu.",
            "Iris ouvre seulement les fonds qui suivent un grand indice",
        ):
            assert text in said, text

    def test_the_live_price_is_a_link_and_nothing_else(self, make: Make) -> None:
        page = _page(make(), _AMERICAN)
        links = [
            label
            for label in page.findChildren(QLabel)
            if "tradegatebsx" in label.text() and label.isVisibleTo(page)
        ]
        assert len(links) == 1
        assert f"https://www.tradegatebsx.com/orderbuch.php?lang=en&amp;isin={SP500}" in (
            links[0].text()
        )
        assert "Elle verra quel titre tu regardes." in shown_text(page)
        # Une adresse ne se fabrique pas avec n'importe quoi.
        for wrong in ("320193", "US0378331005&a=b", ""):
            assert build_live_link(THEMES["light"], wrong) is None

    def test_what_is_inside_a_fund(self, make: Make) -> None:
        page = _page(make(contents=contents_book()), _WORLD)
        said = shown_text(page)
        for text in (
            "Ce qu'il y a dedans (estimation)",
            "100 sociétés. Les 3 plus grosses pèsent 60 % du fonds.",
            "Apple Inc.\n30,0 %",
            "Pays\nÉtats-Unis\n50,0 %\nJapon\n30,0 %\nFrance\n12,0 %\nPays inconnu",
            "Monnaies\nDollar américain\n60,0 %",
            "un fonds américain qui suit le même indice, MSCI World",
            "son rapport du 31 août 2026",
            "aucune source gratuite ne permet de les montrer",
            "Source: U.S. Securities and Exchange Commission (EDGAR).",
        ):
            assert text in said, text
        assert "Iris ne connaît pas son contenu" not in said and "swap" not in said
        assert any(f'href="{FUND_PAGE}"' in label.text() for label in page.findChildren(QLabel))

    def test_one_country_needs_no_list_of_countries(self, make: Make) -> None:
        said = shown_text(_page(make(contents=contents_book()), _AMERICAN))
        assert "Les plus grosses sociétés" in said
        assert "Pays\n" not in said and "Monnaies\n" not in said

    @pytest.mark.parametrize(
        ("name", "text"),
        [
            ("Amundi MSCI USA UCITS ETF", "qui suit un indice voisin de MSCI USA"),
            ("Amundi PEA S&P 500 UCITS ETF Acc", "reçoit sans doute le résultat de l'indice par"),
        ],
    )
    def test_what_the_estimate_is_worth(self, make: Make, name: str, text: str) -> None:
        module = make(contents=contents_book())
        assert text in shown_text(_page(module, Title(SP500, name, "fund", "kept")))

    def test_what_the_companies_of_an_index_cost(self, make: Make) -> None:
        module = make(contents=contents_book(), funds=index_fund_book())
        said = shown_text(_page(module, _AMERICAN))
        for text in (
            "Ce que coûtent ses sociétés",
            "sur 95 % du fonds.",
            "les sociétés du S&P 500 valent 22,6 fois leurs bénéfices d'un an",
            "Pour comparer : MSCI France 19,8.",
        ):
            assert text in said, text
        assert "indice voisin" not in said
        # Le prix du MSCI World n'est pas connu : rien, plutôt qu'un autre à sa place.
        assert "Ce que coûtent" not in shown_text(_page(module, _WORLD))

    def test_the_price_of_a_neighbouring_index_says_whose_it_is(self, make: Make) -> None:
        module = make(contents=contents_book(), funds=index_fund_book())
        said = shown_text(_page(module, Title(SP500, "Amundi MSCI USA UCITS ETF", "fund", "kept")))
        assert "les sociétés du S&P 500 valent 22,6 fois" in said
        assert "C'est un indice voisin de celui de cet ETF, MSCI USA." in said

    @pytest.mark.parametrize(
        ("changes", "text"),
        [
            ({}, "l'écart mesuré sur un an est trop petit pour être sûr."),
            (
                {"gap": 0.004},
                "Celui-ci fait 0,4 % de plus par an que le milieu des autres, à 0,2 %",
            ),
            ({"gap": -0.004}, "Celui-ci fait 0,4 % de moins par an que le milieu des autres"),
            (
                {"gap": -0.013, "likeness": Likeness.APART},
                "Celui-ci fait 1,3 % de moins par an que le milieu des autres, à 0,2 % près. "
                "C'est trop pour des frais",
            ),
            (
                {"gap": None, "margin": None, "likeness": Likeness.HEDGED},
                "Attention : celui-ci annule les mouvements du dollar",
            ),
            (
                {"gap": None, "margin": None, "likeness": Likeness.UNKNOWN},
                "Iris n'a pas assez de cours pour comparer celui-ci aux autres.",
            ),
            (
                {
                    "gap": None,
                    "margin": None,
                    "likeness": Likeness.UNKNOWN,
                    "income": Income.PAID,
                },
                "Celui-ci verse ses dividendes : ses cours seuls ne disent pas",
            ),
        ],
    )
    def test_what_sets_a_fund_apart_from_its_kind(
        self, make: Make, changes: dict[str, object], text: str
    ) -> None:
        own = index_fund(1, isin=SP500, name=SP500_NAME, **changes)
        said = shown_text(_page(make(funds=_beside(own)), _AMERICAN))
        assert text in said
        assert "S&P 500 : Iris en connaît 2 autres." in said
        assert (
            f"Fund 2 S&P 500 UCITS ETF\n{code(2)} · garde ses dividendes · échangé sur 8 marchés"
            "\n+0,3 % (± 0,2 %)"
        ) in said
        assert "échangé sur 7 marchés · annule les mouvements du dollar\n–" in said
        # Ce qu'un nom cache se lit aussi là où la page dit de quoi le fonds dépend.
        is_hidden = changes.get("likeness") is Likeness.HEDGED
        assert ("Son nom ne le dit pas : Iris l'a vu dans ses cours." in said) is is_hidden
        assert ("Monnaie\nDollar américain" in said) is not is_hidden

    def test_a_fund_alone_on_its_index_has_no_list(self, make: Make) -> None:
        own = index_fund(1, isin=SP500, name=SP500_NAME)
        assert "Les ETF du même indice" not in shown_text(
            _page(make(funds=index_fund_book(own)), _AMERICAN)
        )

    def test_the_figures_follow_the_chosen_currency(self, make: Make) -> None:
        module = make()
        page = _page(module, _AMERICAN)
        before = module.price_sheets.read(SP500, SP500_NAME, "fund")
        module.choose_currency(Currency.DOLLAR)
        after = module.price_sheets.read(SP500, SP500_NAME, "fund")
        assert before is not None and after is not None
        assert after.price == pytest.approx(before.price * 1.25)
        assert "C'est la monnaie que tu as choisie." in shown_text(page)

    def test_the_fees_are_shown_when_iris_knows_them(self, make: Make) -> None:
        topic = trend()
        product = topic.products[0]
        module = make(
            {WORLD: closes(wave(1)), product.isin: closes(wave(2))},
            trends=dict.fromkeys(Currency, trend_book(topic)),
        )
        said = shown_text(_page(module, Title(product.isin, product.name, "fund")))
        assert "Ses frais : 0,49 % par an, déjà retirés de son cours." in said
        assert "Ses frais par an. Ils sont retirés" in shown_text(_page(make(), _AMERICAN))

    @pytest.mark.parametrize(
        ("name", "is_warned"),
        [
            ("Xtrackers S&P 500 2x Leveraged Daily Swap UCITS ETF", True),
            ("Xtrackers S&P 500 Inverse Daily Swap UCITS ETF", True),
            (SP500_NAME, False),
        ],
    )
    def test_a_daily_bet_is_pointed_out(self, make: Make, name: str, is_warned: bool) -> None:
        said = shown_text(_page(make(), Title(SP500, name, "fund")))
        assert ("Il n'est pas fait pour être gardé." in said) is is_warned

    def test_one_month_says_from_which_day_to_which(self, make: Make) -> None:
        module = make()
        said = shown_text(_page(module, _AMERICAN))
        sheet = module.price_sheets.read(SP500, SP500_NAME, "fund")
        assert sheet is not None
        start, end = long_date(sheet.weeks[-5]), long_date(sheet.weeks[-1])
        assert sheet.weeks[-1] - sheet.weeks[-5] == timedelta(weeks=4)
        assert f"« Un mois » va du {start} au {end}." in said

    def test_a_company_without_accounts_says_so(self, make: Make) -> None:
        said = shown_text(_page(make(), Title(LVMH, "LVMH", "share")))
        assert "Ses ventes, ses bénéfices et ses dettes. Ils sont dans son rapport annuel" in said
        assert "D'après son pays." in said
        assert "Il ne suit presque pas la bourse mondiale : 0 % de ses mouvements" in said

    def test_a_name_that_says_nothing_is_not_guessed(self, make: Make) -> None:
        said = shown_text(_page(make(), Title(SP500, "Alpha Beta UCITS ETF", "fund")))
        assert "Iris préfère ne pas deviner." in said

    def test_too_young_for_a_risk(self, make: Make) -> None:
        module = make({WORLD: closes(wave(1)), SP500: closes(wave(2, weeks=8))})
        said = shown_text(_page(module, _AMERICAN))
        assert "Pas assez de recul pour mesurer son risque" in said
        assert "trop récent" in said and "Mouvements" not in said

    def test_an_unknown_title_and_a_missing_file_are_not_the_same(self, make: Make) -> None:
        unknown = Title("FR0000121972", "Schneider Electric SE", "share")
        assert "Pas de cours récent" in shown_text(_page(make(), unknown))
        page = _page(make(received=False), unknown)
        assert "Les cours ne sont pas arrivés" in shown_text(page)
        shown_button(page, "Réessayer").click()

    @pytest.mark.parametrize("theme_name", sorted(THEMES))
    def test_the_page_in_english_in_every_theme(self, make: Make, theme_name: str) -> None:
        translator.set_language("en")
        page = _page(make(), _AMERICAN, theme_name)
        page.resize(900, 1400)
        assert not page.grab().isNull()
        said = shown_text(page)
        for text in ("Its performance", "Against the World fund", "What it depends on", "Its risk"):
            assert text in said, text

    @pytest.mark.parametrize("module", [price_page, price_chart, fund_cards, live_price])
    def test_every_text_is_translated(self, module: object) -> None:
        source = ast.parse(inspect.getsource(module))  # type: ignore[arg-type]
        asked = {
            node.args[0].value
            for node in ast.walk(source)
            if isinstance(node, ast.Call)
            and getattr(node.func, "id", "") == "tr"
            and isinstance(node.args[0], ast.Constant)
        }
        assert asked
        labels = set(price_page.STRETCH_LABELS.values())
        missing = {text for text in asked | labels if text not in _EN_TRANSLATIONS}
        assert not missing


# ─── D'où elle s'ouvre ────────────────────────────────────────────────────────


def _screen(module: Portfolio, tab: str) -> QWidget:
    from shared.launcher.portfolio_screen import PortfolioScreen

    screen = PortfolioScreen(theme_manager.current, module, on_back=_nothing)
    shown_button(screen, tab).click()
    return screen


def _is_shown(screen: QWidget, kind: type[QWidget]) -> bool:
    return any(page.isVisibleTo(screen) for page in screen.findChildren(kind))


class TestWhereItOpens:
    def test_from_the_search_and_back_to_it(self, make: Make) -> None:
        module = make({WORLD: closes(wave(1)), TOTAL.isin: closes(wave(2))})
        screen = _screen(module, "Actions et ETF")
        field = screen.findChild(SecuritiesPage)._field
        field.setText(TOTAL.isin)
        field.returnPressed.emit()
        shown_button(screen, "Voir sa fiche").click()
        assert _is_shown(screen, PricePage) and not _is_shown(screen, CompanyPage)
        shown_button(screen, "← Retour").click()
        (page,) = [p for p in screen.findChildren(SecuritiesPage) if p.isVisibleTo(screen)]
        assert page._field.text() == TOTAL.isin

    def test_a_sheet_opens_at_its_top_and_back_finds_the_same_place(self, make: Make) -> None:
        module = make()
        assert module.holdings.add([purchase(LVMH, name="LVMH")])
        screen = _screen(module, "Ton portefeuille")
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(screen)
        area.resize(900, 400)
        area.show()
        QApplication.processEvents()
        place = area.verticalScrollBar()
        place.setValue(300)
        shown_button(screen, "Fiche").click()
        QApplication.processEvents()
        assert place.value() == 0
        place.setValue(120)
        shown_button(screen, "← Retour").click()
        QTest.qWait(50)
        assert _is_shown(screen, HoldingsPage) and place.value() == 300
        # Un autre onglet, lui, s'ouvre en haut.
        shown_button(screen, "Tendances").click()
        assert place.value() == 0

    def test_no_button_for_a_title_without_a_price(self, make: Make) -> None:
        screen = _screen(make(), "Actions et ETF")
        field = screen.findChild(SecuritiesPage)._field
        field.setText(TOTAL.isin)
        field.returnPressed.emit()
        assert "TotalEnergies SE" in shown_text(screen)
        with pytest.raises(StopIteration):
            shown_button(screen, "Voir sa fiche")

    def test_from_a_product_of_a_trend(self, make: Make) -> None:
        topic = trend()
        product = topic.products[0]
        module = make(
            {WORLD: closes(wave(1)), product.isin: closes(wave(2))},
            trends=dict.fromkeys(Currency, trend_book(topic)),
        )
        screen = _screen(module, "Tendances")
        shown_button(screen, "Détail").click()
        shown_button(screen, "Voir sa fiche").click()
        assert _is_shown(screen, PricePage) and product.name in shown_text(screen)
        shown_button(screen, "← Retour").click()
        assert _is_shown(screen, TrendsPage)

    def test_from_a_line_of_the_portfolio(self, make: Make) -> None:
        module = make()
        assert module.holdings.add([purchase(LVMH, name="LVMH")])
        screen = _screen(module, "Ton portefeuille")
        shown_button(screen, "Fiche").click()
        assert _is_shown(screen, PricePage) and "LVMH" in shown_text(screen)
        shown_button(screen, "← Retour").click()
        assert _is_shown(screen, HoldingsPage)
