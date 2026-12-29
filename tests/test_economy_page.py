"""Tests de l'onglet « Économie » : des chiffres datés, et jamais une annonce."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Callable, Iterator
from dataclasses import fields, replace
from datetime import date
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QLabel

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.economy import (
    Crowd,
    Direction,
    EconomyBook,
    Inflation,
    Storage,
    Zone,
)
from modules.portfolio.entities.trend import Topic
from modules.portfolio.portfolio import Portfolio
from scripts.market_data.living_costs import COUNTRIES, EURO_PLACES
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import economy_page
from shared.launcher.charts import Bar, Columns
from shared.launcher.economy_page import (
    CROWD_LABELS,
    GAP_TEXTS,
    PLACE_LABELS,
    RATE_TEXTS,
    STORAGE_LABELS,
    ZONE_LABELS,
    EconomyPage,
    RankTrack,
    points,
)
from shared.launcher.trends_page import TrendsPage
from shared.ui_theme.theme import THEMES, theme_manager
from tests._economy import MONTH, STORAGE_DAY, economy_book, euro_rates, level, position, rates
from tests._ideas import book, edition, idea
from tests._portfolio import shown_button, shown_text, started_portfolio, told_text
from tests._trends import trend, trend_book

Make = Callable[..., Portfolio]


@pytest.fixture
def make(qt_app: QApplication, tmp_path: Path) -> Iterator[Make]:
    """Construit un vrai module, avec les chiffres demandés déjà reçus."""
    del qt_app
    made: list[Portfolio] = []

    def _make(economy: EconomyBook | None, received: bool = True) -> Portfolio:
        trends = dict.fromkeys(Currency, trend_book(trend(Topic.GAS), trend(Topic.OIL)))
        files = edition(
            tmp_path / f"robot{len(made)}", book(ideas=(idea(),)), trends=trends, economy=economy
        )
        module = started_portfolio(tmp_path / f"pc{len(made)}", files if received else None)
        made.append(module)
        return module

    yield _make
    for module in made:
        module.stop()
    translator.set_language(DEFAULT_LANGUAGE)


def _page(module: Portfolio, today: date = date(2026, 12, 27)) -> EconomyPage:
    return EconomyPage(theme_manager.current, module, lambda: today)


class TestRates:
    def test_each_zone_says_what_its_rates_usually_change(self, make: Make) -> None:
        page = _page(make(economy_book()))
        said, told = shown_text(page), told_text(page)
        for text in (
            "Taux à 10 ans · Zone euro\n3,30 %\n+0,3 point en un an",
            "Taux à 10 ans · États-Unis\n5,04 %\n+0,9 point en un an",
            "La banque centrale paie 2,75 % à l'argent que les banques lui laissent.",
            "Sous chaque barre : son évolution en un an.",
        ):
            assert text in said, text
        for text in (
            "C'est le minimum à battre",
            "3 mois 2,79 % +0,8 point, 2 ans 3,03 % +0,9 point",
            "À dix ans, le taux a monté de 0,9 point en un an.",
            "Sur dix ans, une fois retirée la hausse des prix qu'attendent les marchés, il reste "
            "2,9 % par an",
            "Placé trois mois, l'argent rapporte 1,7 point de plus en dollars qu'en euros.",
            "si le dollar baisse, il peut tout reprendre",
        ):
            assert text in told, text
        assert "Prêter deux ans rapporte plus" not in said

    def test_the_gap_can_favour_the_euro(self, make: Make) -> None:
        zones = (euro_rates(), rates(short=level(0.01, 0.01)))
        said = told_text(_page(make(replace(economy_book(), rates=zones))))
        assert "1,8 point de plus en euros qu'en dollars" in said

    def test_one_zone_alone_is_compared_with_nothing(self, make: Make) -> None:
        only = replace(economy_book(), rates=(rates(two_years=level(0.055, 0.03)),))
        said = told_text(_page(make(only)))
        assert "Placé trois mois" not in said
        assert "sans jamais dire quand" in said

    def test_an_unknown_past_is_said(self, make: Make) -> None:
        zone = rates(ten_years=level(0.05), short=level(0.04), two_years=level(0.045))
        said = told_text(_page(make(EconomyBook(rates=(zone,)))))
        assert "Iris ne connaît pas le taux à dix ans d'il y a un an." in said
        assert "point en un an" not in said

    @pytest.mark.parametrize(
        ("change", "expected"),
        [(0.0089, "0,9 point"), (0.0196, "2,0 points"), (0.025, "2,5 points"), (0.0, "0,0 point")],
    )
    def test_points(self, change: float, expected: str) -> None:
        assert points(change).replace("\xa0", " ").replace("\u202f", " ") == expected


class TestDates:
    """Un chiffre sans date ferait croire qu'il est du jour."""

    def test_every_rate_and_every_bet_has_its_date(self, make: Make) -> None:
        zones = (euro_rates(), rates(real=level(0.0287, 0.0191, date(2026, 12, 22))))
        page = _page(make(replace(economy_book(), rates=zones)))
        shown_button(page, "Voir les 3 sujets").click()
        said = shown_text(page)
        # Les chiffres américains n'ont pas tous la même date : la plus ancienne est écrite.
        euro, dollar = (said.index(f"prêté · {zone}") for zone in ("Zone euro", "États-Unis"))
        assert euro < said.index("Au 24 décembre 2026") < dollar < said.index("Au 22 décembre 2026")
        # Une seule date pour les trois paris : ils sont du même jour.
        assert said.count("Relevé du 21 décembre 2026") == 1
        assert "plus récent" not in said

    def test_bets_counted_on_different_days_each_say_theirs(self, make: Make) -> None:
        older = replace(position(Topic.REAL, 0.16, 0.94), day=date(2026, 12, 14))
        said = shown_text(_page(make(EconomyBook(positions=(position(), older)))))
        assert "Relevé du 21 décembre 2026" in said and "Relevé du 14 décembre 2026" in said

    @pytest.mark.parametrize(
        ("today", "late"),
        # Sept jours pour les deux zones de taux, dix pour les paris, qui ont la même date.
        [(date(2026, 12, 31), 0), (date(2027, 1, 1), 3)],
    )
    def test_old_figures_are_pointed_out(self, make: Make, today: date, late: int) -> None:
        said = shown_text(_page(make(economy_book()), today))
        assert said.count("Iris n'a rien reçu de plus récent.") == late


class TestPricesAndGrowth:
    def test_prices_with_their_month_and_countries_by_growth(self, make: Make) -> None:
        page = _page(make(economy_book()))
        said, told = shown_text(page), told_text(page)
        assert "Hausse des prix · Zone euro\n3,7 %\n+1,6 point en un an" in said
        assert "Zone euro 3,7 % avant 2,1 %, États-Unis 3,7 % avant 2,7 %" in told
        assert "Derniers chiffres connus : novembre 2026." in said
        assert said.index("Inde") < said.index("Chine") < said.index("+2,2 %")
        # Les prix américains datent d'un an de plus que la croissance : c'est écrit.
        assert "2025 · prix +2,9 % en 2024" in said or "2025 · prix +3,0 % en 2024" in said
        assert "Un pays qui grandit vite n'a pas forcément une bourse qui monte." in said

    def test_months_that_differ_are_both_said(self, make: Make) -> None:
        both = (
            Inflation("FR", level(0.031, None, MONTH)),
            Inflation("US", level(0.03, None, date(2026, 10, 31))),
        )
        said = shown_text(_page(make(EconomyBook(inflation=both))))
        assert "Derniers chiffres connus : novembre 2026, sauf États-Unis (octobre 2026)." in said

    def test_two_zones_are_drawn_on_the_same_scale_even_below_zero(self, make: Make) -> None:
        zones = (rates(short=level(-0.005, 0.01)), euro_rates())
        page = _page(make(replace(economy_book(), rates=zones)))
        drawn = [
            found for found in page.findChildren(Columns) if "3 mois" in found.accessibleName()
        ]
        assert len(drawn) == 2
        assert {(found._highest, found._lowest) for found in drawn} == {(0.0504, -0.005)}

    def test_an_unknown_past_is_left_out_not_a_zero(self, make: Make) -> None:
        only = EconomyBook(inflation=(Inflation("FR", level(0.031, None, MONTH)),))
        said = told_text(_page(make(only)))
        assert "France 3,1 %" in said and "avant " not in said
        assert "novembre 2026" in said
        assert "Ce que rapporte l'argent" not in said and "La croissance des pays" not in said


class TestBets:
    def test_the_unusual_ones_first_then_all_on_demand(self, make: Make) -> None:
        page = _page(make(economy_book()))
        said = shown_text(page)
        assert "Bien moins acheteurs que d'habitude" in said
        assert "Moins acheteurs que 97 % des semaines depuis trois ans." in said
        assert "Bien plus acheteurs que d'habitude" in said and "Or\n" not in said
        shown_button(page, "Voir les 3 sujets").click()
        said = shown_text(page)
        assert "Or\n" in said and "Comme d'habitude" in said
        assert "Voir les" not in said

    @pytest.mark.parametrize(
        ("rank", "expected"),
        [
            (1.0, "Jamais aussi acheteurs depuis trois ans."),
            (0.994, "Plus acheteurs que 99 % des semaines"),
            (0.006, "Moins acheteurs que 99 % des semaines"),
            (0.0, "Jamais aussi peu acheteurs depuis trois ans."),
        ],
    )
    def test_a_record_is_said_without_a_hundred_per_cent(
        self, make: Make, rank: float, expected: str
    ) -> None:
        said = shown_text(_page(make(EconomyBook(positions=(position(rank=rank),)))))
        assert expected in said and "100 %" not in said

    def test_a_calm_week_is_said(self, make: Make) -> None:
        calm = EconomyBook(positions=(position(Topic.GOLD, 0.28, 0.46),))
        said = shown_text(_page(make(calm)))
        assert "Cette semaine, ils ne penchent nulle part beaucoup plus que d'habitude." in said

    def test_the_drawing_follows_the_rank(self, qt_app: QApplication) -> None:
        del qt_app

        def left_edge(rank: float) -> int:
            track = RankTrack(theme_manager.current, rank)
            picture = track.grab().toImage()
            middle, teal = picture.height() // 2, theme_manager.current.teal.lower()
            return next(
                x for x in range(picture.width()) if picture.pixelColor(x, middle).name() == teal
            )

        assert left_edge(0.0) < left_edge(0.5) < left_edge(1.0) == left_edge(3.0)

    def test_the_trend_of_the_topic_repeats_it(self, make: Make) -> None:
        page = TrendsPage(theme_manager.current, make(economy_book()), on_product=print)
        for _ in range(2):
            shown_button(page, "Détail").click()
        said = shown_text(page)
        assert said.count("Les paris des fonds spéculatifs") == 1
        assert "Moins acheteurs que 97 % des semaines depuis trois ans." in said


_BETS, _ENERGY = "Où sont les fonds qui parient", "L'énergie en réserve aux États-Unis"


class TestEnergy:
    """Une barre par réserve : le dessin dit tout, l'explication est derrière le « i »."""

    @pytest.mark.parametrize("name", STORAGE_LABELS)
    @pytest.mark.parametrize(
        ("gap", "expected"),
        [(0.0662, "+6,6 %"), (-0.3921, "−39,2 %"), (-0.0004, "0,0 %")],
    )
    def test_each_one_alone(self, make: Make, name: str, gap: float, expected: str) -> None:
        """La carte s'affiche même si rien d'autre n'est connu, et sans parler des fonds."""
        alone = EconomyBook(**{name: Storage(STORAGE_DAY, gap)})  # type: ignore[arg-type]
        said = shown_text(_page(make(alone)))
        assert f"{STORAGE_LABELS[name]}\n{expected}\nAu 18 décembre 2026\n" in said
        assert "Comparée à la moyenne des cinq années d'avant, à la même date." in said
        assert [label for label in STORAGE_LABELS.values() if label in said] == [
            STORAGE_LABELS[name]
        ]
        assert _ENERGY in said and _BETS not in said and "ne penchent nulle part" not in said

    def test_bars_go_right_for_more_and_left_for_less(self, make: Make) -> None:
        page = _page(make(replace(economy_book(), countries=())))
        drawn = [(bar._is_left, round(bar._share, 2)) for bar in page.findChildren(Bar)]
        assert drawn == [(False, 0.13), (True, 0.05), (True, 0.78)]
        assert all(bar._is_signed for bar in page.findChildren(Bar))

    def test_a_gap_keeps_its_length_whatever_is_around_it(self, make: Make) -> None:
        """Seul, un petit écart ne remplit pas la barre."""
        (alone,) = _page(make(EconomyBook(gas=Storage(STORAGE_DAY, 0.0662)))).findChildren(Bar)
        assert round(alone._share, 2) == 0.13

    def test_the_order_and_the_price_only_as_a_habit(self, make: Make) -> None:
        page = _page(make(replace(economy_book(), positions=())))
        said, told = shown_text(page), told_text(page)
        places = [said.index(label) for label in STORAGE_LABELS.values()]
        assert places == sorted(places)
        assert "C'est une habitude, pas une annonce." in told and "tendance à baisser" not in said
        assert "La réserve d'urgence est à part" in told

    def test_without_any_storage_the_card_is_gone(self, make: Make) -> None:
        nothing = replace(economy_book(), gas=None, oil=None, oil_emergency=None)
        said = shown_text(_page(make(nothing)))
        assert _BETS in said and _ENERGY not in said

    def test_weeks_that_differ_are_each_said(self, make: Make) -> None:
        """Le gaz sort le jeudi, le pétrole le mercredi : une nuit par semaine, ils diffèrent."""
        newer = Storage(date(2026, 12, 25), 0.01)
        said = shown_text(_page(make(replace(economy_book(), oil=newer, countries=()))))
        assert f"{STORAGE_LABELS['gas']}\n18 décembre 2026\n" in said
        assert f"{STORAGE_LABELS['oil']}\n25 décembre 2026\n" in said
        assert "Au 18 décembre 2026" not in said

    @pytest.mark.parametrize(
        ("today", "is_late"), [(date(2027, 1, 7), False), (date(2027, 1, 8), True)]
    )
    def test_an_old_week_is_pointed_out(self, make: Make, today: date, is_late: bool) -> None:
        week = Storage(STORAGE_DAY, 0.1)
        said = shown_text(_page(make(EconomyBook(gas=week, oil=week)), today))
        late = "Au 18 décembre 2026. Iris n'a rien reçu de plus récent."
        assert (late in said) is is_late

    def test_only_what_is_late_is_pointed_out(self, make: Make) -> None:
        """Le gaz et le pétrole viennent de deux fichiers : l'un peut s'arrêter sans l'autre."""
        newer, older = Storage(date(2026, 12, 25), 0.1), Storage(STORAGE_DAY, 0.1)
        book = EconomyBook(gas=newer, oil=older, oil_emergency=older)
        page = _page(make(book), date(2027, 1, 8))
        said = shown_text(page)
        assert f"{STORAGE_LABELS['gas']}\n25 décembre 2026\n" in said
        late = "18 décembre 2026, rien de plus récent"
        for name in ("oil", "oil_emergency"):
            assert f"{STORAGE_LABELS[name]}\n{late}\n" in said
        assert "Iris n'a rien reçu de plus récent" not in said
        styles = [label.styleSheet() for label in page.findChildren(QLabel) if label.text() == late]
        assert len(styles) == 2
        assert all(theme_manager.current.amber_dark in style for style in styles)

    def test_in_english(self, make: Make) -> None:
        translator.set_language("en")
        said = shown_text(_page(make(economy_book())))
        for text in (
            "Energy in storage in the United States",
            "Compared with the average of the five previous years, at the same time of year.",
            "Natural gas\n+6.6%\n",
            "Crude oil, outside the government reserve\n−2.5%\n",
            "Crude oil, government emergency reserve\n−39.2%\nAs of 18 December 2026\n",
        ):
            assert text in said, text


class TestNothingToShow:
    def test_nothing_received(self, make: Make) -> None:
        said = shown_text(_page(make(None)))
        assert "Pas encore de chiffres" in said and "Il réessaiera tout seul" in said

    def test_still_starting(self, make: Make) -> None:
        module = make(None, received=False)
        module._has_asked = False
        assert "Iris va chercher les chiffres de l'économie…" in shown_text(_page(module))

    def test_paused_then_switched_on_from_the_page(self, make: Make) -> None:
        module = make(economy_book())
        page = _page(module)
        module.set_enabled(False)
        assert "Iris ne va plus chercher les chiffres de l'économie." in shown_text(page)
        shown_button(page, "Activer").click()
        assert "La croissance des pays" in shown_text(page)


def test_the_limits_and_the_sources_are_always_there(make: Make) -> None:
    """Le BLS impose sa phrase mot pour mot ; la BCE, de dire ce qu'Iris a calculé."""
    said = shown_text(_page(make(economy_book())))
    for text in (
        "ils servent à comprendre, pas à deviner la suite",
        "Il manque les prix à terme et les taux des autres pays",
        "Les évolutions et les écarts sont calculés par Iris.",
        "Source: ECB statistics.",
        "U.S. Department of the Treasury",
        "Source: Eurostat.",
        "BLS.gov cannot vouch for the data or analyses derived from these data after the data have"
        " been retrieved from BLS.gov.",
        "World Development Indicators, The World Bank, CC BY 4.0.",
        "U.S. Commodity Futures Trading Commission.",
        "Natural gas storage: U.S. Energy Information Administration.",
        "Petroleum stocks: U.S. Energy Information Administration.",
    ):
        assert text in said, text


def test_every_code_has_a_text() -> None:
    """Un code sans texte ferait tomber la page le jour où il apparaît."""
    assert set(ZONE_LABELS) == set(GAP_TEXTS) == set(Zone)
    assert set(RATE_TEXTS) == set(Direction)
    assert set(CROWD_LABELS) == set(Crowd)
    assert set(STORAGE_LABELS) < {field.name for field in fields(EconomyBook)}
    assert set(PLACE_LABELS) == {*COUNTRIES.values(), *EURO_PLACES}


def test_every_text_of_the_page_is_translated() -> None:
    texts = {"Économie", "Les paris des fonds spéculatifs"}
    for node in ast.walk(ast.parse(inspect.getsource(economy_page))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
            texts |= {
                part.value
                for part in ast.walk(node.args[0])
                if isinstance(part, ast.Constant) and isinstance(part.value, str)
            }
    texts -= {"zone", "place", "crowd", "topic"}
    for labels in (
        ZONE_LABELS,
        PLACE_LABELS,
        RATE_TEXTS,
        CROWD_LABELS,
        GAP_TEXTS,
        STORAGE_LABELS,
    ):
        texts |= set(labels.values())
    assert len(texts) > 50
    assert texts <= set(_EN_TRANSLATIONS), texts - set(_EN_TRANSLATIONS)


@pytest.mark.parametrize("theme_name", sorted(THEMES))
def test_the_page_in_english_in_every_theme(make: Make, theme_name: str) -> None:
    translator.set_language("en")
    said = shown_text(EconomyPage(THEMES[theme_name], make(economy_book())))
    for text in ("Euro area", "United States", "November 2026", "3.30%", "+0.9 points"):
        assert text in said, text
    assert "Zone euro" not in said
