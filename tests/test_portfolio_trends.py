"""Tests des tendances : un lien se mesure, il ne se suppose pas."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from typing import Any

import pytest

from modules.portfolio.adapters.published_trends import (
    UnreadableTrends,
    read_trends,
    write_trends,
)
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.trend import Caveat, Link, Topic, Trend, TrendBook, TrendKind
from modules.portfolio.use_cases.measure_trends import measure_trends
from modules.portfolio.use_cases.track_ideas import WORLD_FUND
from modules.portfolio.use_cases.trend_recipes import RECIPES
from tests._ideas import LAST_DAY
from tests._statements import TODAY
from tests._trends import (
    BRENT,
    currency_trend,
    days,
    link_check,
    rates,
    trend,
    trend_book,
    walk,
)

_WTI, _ENERGY, _GOLD = "GB00B15KXV33", "LU1834988278", "FR0013416716"
_OTHER_BRENT = "IE00BVFZGD11"
_SP500 = "IE00BFMXXD54"
_WORLD = walk(1, 0.008, 0.0005)
# Un point de moins en un an qu'un fonds Monde qui monte de 0,05 % par jour.
_ALMOST_THE_WORLD = {
    day: 100 * 1.00047**rank * (1 + (rank % 7) / 1_000) for rank, day in enumerate(sorted(_WORLD))
}
_Prices = Mapping[date, float]


def _measure(
    prices: Mapping[str, _Prices],
    currency: Currency = Currency.EURO,
    fees: Mapping[str, float] | None = None,
    **moved: _Prices,
) -> dict[Topic, Trend]:
    book = measure_trends({WORLD_FUND: _WORLD, **prices}, rates(**moved), fees or {}, currency)
    return {found.topic: found for found in book.trends}


class TestLinks:
    """Seuls comptent les mouvements que la bourse entière n'explique pas."""

    def test_two_prices_moved_by_the_same_thing_are_linked(self) -> None:
        oil = walk(2, 0.02)
        found = _measure({BRENT: oil, _ENERGY: walk(3, 0.01, follows=oil, share=0.8)})
        (link,) = found[Topic.OIL].links
        assert link.topic is Topic.ENERGY and link.strength > 0.7
        (back,) = found[Topic.ENERGY].links
        assert back.topic is Topic.OIL and back.strength == link.strength

    def test_a_price_that_moves_the_other_way_is_linked_too(self) -> None:
        oil = walk(2, 0.02)
        found = _measure({BRENT: oil, _ENERGY: walk(3, 0.01, follows=oil, share=-0.8)})
        (link,) = found[Topic.OIL].links
        assert link.strength < -0.7

    def test_following_the_whole_market_is_not_a_link(self) -> None:
        followers = {
            BRENT: walk(2, 0.004, follows=_WORLD),
            _ENERGY: walk(3, 0.004, follows=_WORLD),
        }
        assert _measure(followers)[Topic.OIL].links == ()

    def test_a_link_of_a_few_months_is_not_shown(self) -> None:
        """Fort sur l'année entière, mais disparu dans une de ses moitiés."""
        oil, alone = walk(2, 0.02), walk(8, 0.02)
        together = walk(3, 0.001, follows=oil)
        turning = LAST_DAY - timedelta(182)
        scale = (
            together[max(d for d in together if d < turning)]
            / (alone[max(d for d in alone if d < turning)])
        )
        mixed = {d: together[d] if d < turning else alone[d] * scale for d in together}
        assert _measure({BRENT: oil, _ENERGY: together})[Topic.OIL].links
        assert _measure({BRENT: oil, _ENERGY: mixed})[Topic.OIL].links == ()

    def test_a_currency_is_linked_to_a_raw_material(self) -> None:
        oil = walk(2, 0.02)
        # Pour un euro, il faut moins de dollars canadiens quand ils valent plus cher.
        canadian = walk(5, 0.002, follows=oil, share=-0.2)
        found = _measure({BRENT: oil}, CAD=canadian)
        assert [link.topic for link in found[Topic.OIL].links] == [Topic.CANADIAN_DOLLAR]
        assert found[Topic.OIL].links[0].strength > 0.7

    def test_the_united_states_are_never_linked(self) -> None:
        """Le fonds Monde en est fait aux deux tiers : le lien serait faux par construction."""
        american = walk(6, 0.004, follows=_WORLD)
        found = _measure({_SP500: american, BRENT: walk(7, 0.001, follows=american)})
        assert found[Topic.UNITED_STATES].links == found[Topic.OIL].links == ()

    def test_five_links_at_most_the_strongest_first(self) -> None:
        oil = walk(2, 0.02)
        followers = {
            next(iter(RECIPES[topic].products)): walk(20 + rank, 0.004 * rank, follows=oil)
            for rank, topic in enumerate(
                (Topic.ENERGY, Topic.INDIA, Topic.LUXURY, Topic.WATER, Topic.BANKS, Topic.SPACE), 1
            )
        }
        links = _measure({BRENT: oil, **followers})[Topic.OIL].links
        strengths = [abs(link.strength) for link in links]
        assert len(links) == 5 and strengths == sorted(strengths, reverse=True)
        assert links[0].topic is Topic.ENERGY


class TestPrices:
    """Le prix suivi est lisible d'un bout à l'autre de l'année, ou il n'est pas suivi."""

    def test_what_the_price_did(self) -> None:
        steady = {day: 100.0 + rank for rank, day in enumerate(days())}
        found = _measure({BRENT: steady})[Topic.OIL]
        last = steady[LAST_DAY]
        assert found.gains.year == pytest.approx(last / steady[date(2025, 12, 24)] - 1)
        assert found.gains.half_year == pytest.approx(last / steady[date(2026, 6, 25)] - 1)
        assert found.gains.month == pytest.approx(last / steady[date(2026, 11, 24)] - 1)
        assert (found.fall, found.price_day, found.measured_with) == (0, LAST_DAY, BRENT)

    @pytest.mark.parametrize("problem", ["split", "rare", "old", "absent"])
    def test_an_unusable_price_gives_way_to_the_next_product(self, problem: str) -> None:
        prices = walk(2, 0.02)
        spoiled: dict[date, float] = {
            "split": {d: p / 100 if d > date(2026, 10, 27) else p for d, p in prices.items()},
            "rare": {d: p for d, p in prices.items() if d.weekday() == 1},
            "old": walk(2, 0.02, last=LAST_DAY - timedelta(8)),
            "absent": {},
        }[problem]
        found = _measure({BRENT: spoiled, _OTHER_BRENT: walk(3, 0.02)})[Topic.OIL]
        assert found.measured_with == _OTHER_BRENT
        assert Topic.OIL not in _measure({BRENT: spoiled})

    def test_a_subject_never_changes_market_without_saying_so(self) -> None:
        """Sans le Brent, pas de pétrole : le remplacer par celui du Texas tromperait."""
        assert Topic.OIL not in _measure({_WTI: walk(3, 0.02)})
        found = _measure({BRENT: walk(2, 0.02), _WTI: walk(3, 0.02)})[Topic.OIL]
        assert {product.isin for product in found.products} == {BRENT, _WTI}

    def test_a_product_nobody_trades_any_more_is_not_shown(self) -> None:
        gone = walk(3, 0.02, last=LAST_DAY - timedelta(8))
        found = _measure({BRENT: walk(2, 0.02), _WTI: gone})[Topic.OIL]
        assert [product.isin for product in found.products] == [BRENT]

    def test_the_cheapest_product_comes_first_and_unknown_fees_last(self) -> None:
        prices = {isin: walk(2, 0.02) for isin in RECIPES[Topic.OIL].products}
        found = _measure(prices, fees={BRENT: 0.0049, _WTI: 0.002})[Topic.OIL]
        assert [product.fee for product in found.products] == [0.002, 0.0049, None]

    def test_everything_is_measured_in_the_chosen_currency(self) -> None:
        """Un prix immobile en euros monte en dollars quand le dollar baisse."""
        dollars = {day: 1 + rank / 1_000 for rank, day in enumerate(days())}
        gold = {day: 100.0 + (rank % 2) / 100 for rank, day in enumerate(days())}
        euros = _measure({_GOLD: gold}, USD=dollars)
        in_dollars = _measure({_GOLD: gold}, Currency.DOLLAR, USD=dollars)
        assert euros[Topic.GOLD].gains.year == pytest.approx(0, abs=0.001)
        year = in_dollars[Topic.GOLD].gains.year
        assert year is not None and year > 0.2
        assert Topic.EURO not in euros and Topic.DOLLAR not in in_dollars
        assert (euros[Topic.DOLLAR].gains.year or 0) < 0
        assert (in_dollars[Topic.EURO].gains.year or 0) > 0

    @pytest.mark.parametrize("prices", [{}, {LAST_DAY: 100.0}])
    def test_nothing_without_the_world_fund(self, prices: _Prices) -> None:
        with pytest.raises(ValueError, match="fonds Monde"):
            measure_trends({WORLD_FUND: prices, BRENT: walk(2)}, rates(), {}, Currency.EURO)


class TestCaveats:
    """Chaque sujet a toujours quelque chose contre lui."""

    @pytest.mark.parametrize(
        ("prices", "first"),
        [
            (walk(2, 0.02, 0.004), Caveat.ALREADY_UP),
            (walk(2, 0.02, -0.004), Caveat.TURNED),
            (walk(2, 0.001, 0.0002), Caveat.BEHIND_WORLD),
            (walk(2, 0.001, 0.0010), Caveat.CONTRACTS),
            (_ALMOST_THE_WORLD, Caveat.CONTRACTS),
        ],
        ids=[
            "déjà montée",
            "retournée",
            "moins bien que la bourse",
            "rien de mesuré",
            "presque comme la bourse",
        ],
    )
    def test_what_the_prices_say_comes_first(self, prices: _Prices, first: Caveat) -> None:
        world = {day: 100 * 1.0005**rank for rank, day in enumerate(sorted(_WORLD))}
        jitter = {
            day: price * (1 + (i % 7) / 1_000) for i, (day, price) in enumerate(world.items())
        }
        book = measure_trends({WORLD_FUND: jitter, BRENT: prices}, rates(), {}, Currency.EURO)
        (oil,) = (found for found in book.trends if found.topic is Topic.OIL)
        assert oil.caveats[0] is first
        assert oil.caveats[-2:] == (Caveat.CONTRACTS, Caveat.NO_INCOME)

    def test_a_price_that_moves_much_more_than_the_market(self) -> None:
        assert Caveat.SHAKY in _measure({BRENT: walk(2, 0.03)})[Topic.OIL].caveats
        assert Caveat.SHAKY not in _measure({BRENT: walk(2, 0.005)})[Topic.OIL].caveats

    def test_a_currency_does_not_have_to_beat_the_market(self) -> None:
        falling = walk(5, 0.001, 0.0005)
        assert _measure({}, CAD=falling)[Topic.CANADIAN_DOLLAR].caveats == (Caveat.NOT_A_PLACEMENT,)


class TestRecipes:
    """La liste des sujets et de leurs produits."""

    def test_every_topic_can_be_followed(self) -> None:
        assert set(RECIPES) == set(Topic)
        for recipe in RECIPES.values():
            assert recipe.caveats
            assert bool(recipe.currency) is (recipe.kind is TrendKind.CURRENCY)
            assert bool(recipe.products) is not bool(recipe.currency)

    def test_american_and_european_gas_are_two_subjects(self) -> None:
        american, european = RECIPES[Topic.GAS], RECIPES[Topic.EUROPEAN_GAS]
        assert not any("European" in name for name in american.products.values())
        assert all("European" in name for name in european.products.values())

    def test_a_neighbour_is_shown_but_never_measured(self) -> None:
        for recipe in RECIPES.values():
            assert recipe.neighbours <= recipe.products.keys()
            assert set(recipe.measures) == recipe.products.keys() - recipe.neighbours
            assert bool(recipe.measures) is not bool(recipe.currency)

    def test_products_are_real_codes_used_once(self) -> None:
        codes = [isin for recipe in RECIPES.values() for isin in recipe.products]
        assert all(map(is_valid_isin, codes))
        assert len(set(codes)) == len(codes) and WORLD_FUND not in codes

    def test_nothing_multiplies_a_move_or_bets_on_a_fall(self) -> None:
        names = " ".join(n for r in RECIPES.values() for n in r.products.values()).lower()
        assert not {"leveraged", "2x", "3x", "short", "inverse", "ultra"} & set(names.split())


def _both(book: TrendBook | None = None) -> dict[Currency, TrendBook]:
    return dict.fromkeys(Currency, book or trend_book())


class TestFile:
    """Le fichier est relu comme n'importe quel fichier venu d'Internet."""

    def test_what_is_written_is_read_back(self) -> None:
        content = json.loads(json.dumps(write_trends(_both())))
        assert read_trends(content, TODAY) == _both()

    def test_what_is_measured_can_be_published(self) -> None:
        prices = {WORLD_FUND: _WORLD, BRENT: walk(2, 0.02), _GOLD: walk(3)}
        books = {c: measure_trends(prices, rates(), {BRENT: 0.0049}, c) for c in Currency}
        assert read_trends(json.loads(json.dumps(write_trends(books))), TODAY) == books

    @pytest.mark.parametrize(
        "changes",
        [
            {"caveats": ()},
            {"price_day": LAST_DAY + timedelta(1)},
            {"fall": 0.1},
            {"fall": -1.1},
            {"shake": -1.0},
            {"measured_with": _GOLD},
            {"measured_with": ""},
            {"products": ()},
            {"links": trend().links[:1] * 2},
            {"links": (Link(Topic.OIL, 0.5),)},
            {"topic": Topic.ENERGY},
        ],
        ids=str,
    )
    def test_an_impossible_trend_is_refused(self, changes: dict[str, Any]) -> None:
        content = write_trends(_both(trend_book(trend(**changes))))
        with pytest.raises(UnreadableTrends):
            read_trends(content, TODAY)

    @staticmethod
    def _set(path: str, value: object) -> Callable[[Any], None]:
        *parents, last = path.split(".")

        def change(content: Any) -> None:
            for step in parents:
                content = content[int(step) if step.isdecimal() else step]
            content[int(last) if last.isdecimal() else last] = value

        return change

    @pytest.mark.parametrize(
        ("path", "value"),
        [
            ("version", 0),
            ("books", {}),
            ("books.EUR", None),
            ("books.GBP", {}),
            ("books.EUR.trends", []),
            ("books.EUR.prices_until", "2027-01-01"),
            ("books.EUR.world.year", -1.5),
            ("books.EUR.world.year", float("nan")),
            ("books.EUR.unrest", 0),
            ("books.EUR.other_currency", "XYZ"),
            ("books.EUR.checks.0.link", 3),
            ("books.EUR.checks.0.state", None),
            ("books.EUR.checks.0.second", "oil"),
            ("books.EUR.checks.0.low", 0.6),
            ("books.EUR.checks.0.high", 0.5),
            ("books.EUR.checks.0.high", 1.1),
            ("books.EUR.checks.0.by_rank", -1.1),
            ("books.EUR.checks.0.elsewhere", 1.1),
            ("books.EUR.checks.0.steps", 0),
            ("books.EUR.checks.0.ahead", "gold"),
            ("books.EUR.trends.0.topic", 3),
            ("books.EUR.trends.0.topic", "canadian_dollar"),
            ("books.EUR.trends.0.kind", "currency"),
            ("books.EUR.trends.1.kind", "sector"),
            ("books.EUR.trends.0.caveats", []),
            ("books.EUR.trends.0.gains.month", "0.1"),
            ("books.EUR.trends.0.gains.month", -2),
            ("books.EUR.trends.0.links.0.strength", 1.01),
            ("books.EUR.trends.0.products.0.isin", "JE00B78CGV98"),
            ("books.EUR.trends.0.products.0.name", ""),
            ("books.EUR.trends.0.products.0.name", "x" * 201),
            ("books.EUR.trends.0.products.0.fee", 0.49),
            ("books.EUR.trends.0.products.0.fee", -0.01),
        ],
    )
    def test_a_wrong_value_refuses_the_whole_file(self, path: str, value: object) -> None:
        content = json.loads(json.dumps(write_trends(_both())))
        self._set(path, value)(content)
        with pytest.raises(UnreadableTrends):
            read_trends(content, TODAY)

    def test_the_same_link_is_checked_once(self) -> None:
        content = write_trends(_both(trend_book(checks=(link_check(),) * 2)))
        with pytest.raises(UnreadableTrends, match="double"):
            read_trends(content, TODAY)

    @pytest.mark.parametrize("content", [None, [], "text", 3, {}])
    def test_another_shape_is_refused(self, content: object) -> None:
        with pytest.raises(UnreadableTrends):
            read_trends(content, TODAY)

    def test_an_unknown_gain_or_fee_can_be_published(self) -> None:
        gains = currency_trend().gains
        young = currency_trend(gains=type(gains)(0.1, None, None))
        books = _both(trend_book(trend(), young))
        assert read_trends(json.loads(json.dumps(write_trends(books))), TODAY) == books
