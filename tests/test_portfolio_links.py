"""Tests des liens entre deux prix : ce qu'on lit partout doit résister à plusieurs mesures."""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date, timedelta

import numpy as np
import pytest

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.trend import KnownLink, LinkCheck, LinkState, Topic
from modules.portfolio.use_cases import measure_links
from modules.portfolio.use_cases.follow_prices import common_steps
from modules.portfolio.use_cases.measure_links import (
    KNOWN_LINKS,
    check_known_links,
    find_clear_links,
)
from modules.portfolio.use_cases.measure_trends import measure_trends
from modules.portfolio.use_cases.track_ideas import WORLD_FUND
from modules.portfolio.use_cases.trend_recipes import RECIPES
from tests._ideas import LAST_DAY
from tests._trends import BRENT, rates, walk

_Prices = Mapping[date, float]
_WORLD = walk(1, 0.008, 0.0005)
_OIL = walk(2, 0.02)
_TURN = LAST_DAY - timedelta(182)


def _check(
    oil: _Prices, canadian: _Prices, elsewhere: tuple[_Prices, _Prices] | None = None
) -> LinkCheck:
    """Vérifie le lien entre le pétrole et le dollar canadien."""
    there = elsewhere or (oil, canadian)
    (found,) = check_known_links(
        {Topic.OIL: oil, Topic.CANADIAN_DOLLAR: canadian},
        _WORLD,
        ({Topic.OIL: there[0], Topic.CANADIAN_DOLLAR: there[1]}, _WORLD),
    )
    return found


def _then(first: _Prices, second: _Prices) -> dict[date, float]:
    """Suit un prix pendant la première moitié de l'année, puis les mouvements d'un autre."""
    turn = max(day for day in first if day < _TURN)
    return {d: first[d] if d <= turn else second[d] * first[turn] / second[turn] for d in first}


class TestStates:
    """Ce qu'Iris retient d'un lien, selon ce qui lui est arrivé."""

    def test_a_link_seen_all_year_and_in_two_currencies_holds(self) -> None:
        found = _check(_OIL, walk(3, 0.004, follows=_OIL, share=0.3))
        assert found.state is LinkState.HOLDS
        assert found.low < found.strength < found.high and found.low > 0.4
        assert found.link is KnownLink.OIL_AND_CANADIAN_DOLLAR and found.is_same_way

    def test_a_link_that_broke_is_not_called_a_link_any_more(self) -> None:
        """Le pétrole et le dollar canadien se séparent au milieu de l'année."""
        together, alone = walk(3, 0.004, follows=_OIL, share=0.3), walk(9, 0.007)
        found = _check(_OIL, _then(together, alone))
        assert found.state is LinkState.BROKEN
        assert found.before > 0.6 > 0.3 > found.half_year
        # La mesure sur un an, seule, laisserait croire que le lien existe encore.
        assert found.strength > 0.3

    def test_a_link_that_just_appeared_is_called_recent(self) -> None:
        together, alone = walk(3, 0.004, follows=_OIL, share=0.3), walk(9, 0.007)
        found = _check(_OIL, _then(alone, together))
        assert found.state is LinkState.RECENT and found.before < 0.3 < found.quarter

    def test_a_link_that_grows_stronger_still_holds(self) -> None:
        loose = walk(3, 0.007, follows=_OIL, share=0.3)
        tight = walk(4, 0.001, follows=_OIL, share=0.3)
        found = _check(_OIL, _then(loose, tight))
        assert found.state is LinkState.HOLDS and found.half_year > found.before + 0.2

    def test_the_chosen_currency_alone_can_make_two_prices_move_together(self) -> None:
        """Une monnaie qui s'effondre fait monter tout ce qui est compté avec elle."""
        canadian, falling = walk(3, 0.004), walk(5, 0.03)
        oil = walk(6, 0.01)
        seen = tuple(
            {day: price * falling[day] for day, price in known.items()} for known in (oil, canadian)
        )
        found = _check(seen[0], seen[1], elsewhere=(oil, canadian))
        assert found.strength > 0.7 and found.elsewhere is not None and abs(found.elsewhere) < 0.25
        assert found.state is LinkState.ONE_CURRENCY

    def test_the_opposite_of_what_people_say_is_said(self) -> None:
        found = _check(_OIL, walk(3, 0.004, follows=_OIL, share=-0.3))
        assert found.state is LinkState.OPPOSITE and found.high < 0

    def test_two_prices_without_any_link(self) -> None:
        found = _check(_OIL, walk(11, 0.005))
        assert found.state is LinkState.ABSENT and found.low < 0 < found.high

    def test_a_link_too_weak_to_rely_on(self) -> None:
        found = _check(_OIL, walk(3, 0.011, follows=_OIL, share=0.12))
        assert found.state is LinkState.WEAK and 0 < found.low < found.strength < 0.45

    def test_one_extreme_day_does_not_make_a_link(self) -> None:
        """Deux prix sans rapport, sauf un krach commun."""
        crash = sorted(_OIL)[100]
        oil, canadian = (
            {day: price * (0.5 if day >= crash else 1) for day, price in known.items()}
            for known in (walk(2, 0.004), walk(11, 0.004))
        )
        found = _check(oil, canadian)
        assert found.strength > 0.8 and abs(found.by_rank) < 0.4
        assert found.state is not LinkState.HOLDS
        assert find_clear_links({Topic.OIL: oil, Topic.CANADIAN_DOLLAR: canadian}, _WORLD) == {}

    def test_a_link_said_to_be_opposite_holds_when_it_is(self) -> None:
        dollar = walk(3, 0.005)
        emerging = walk(4, 0.003, follows=dollar, share=-0.9)
        series = {Topic.DOLLAR: dollar, Topic.EMERGING: emerging}
        (found,) = check_known_links(series, _WORLD, (series, _WORLD))
        assert found.link is KnownLink.DOLLAR_AND_EMERGING and not found.is_same_way
        assert found.state is LinkState.HOLDS and found.strength < -0.7


class TestMeasures:
    """Les formules, refaites autrement."""

    def test_the_market_is_taken_out_like_a_regression_would(self) -> None:
        """Corrélation partielle : celle de ce qui reste une fois la bourse retirée."""
        oil, energy = walk(2, 0.01, follows=_WORLD), walk(3, 0.01, follows=_WORLD, share=0.7)
        steps = np.array(common_steps((oil, energy, _WORLD)))
        market = np.column_stack((np.ones(len(steps)), steps[:, 2]))
        left = [
            steps[:, n] - market @ np.linalg.lstsq(market, steps[:, n], rcond=None)[0]
            for n in (0, 1)
        ]
        expected = float(np.corrcoef(*left)[0, 1])
        assert _check(oil, energy).strength == pytest.approx(expected, abs=1e-12)

    def test_ranks_share_equal_values(self) -> None:
        assert measure_links._places((3.0, 1.0, 3.0, 2.0)) == [2.5, 0.0, 2.5, 1.0]

    def test_the_margin_is_the_published_one(self) -> None:
        """Fisher : pour 0,5 sur 53 observations dont une perdue, de 0,263 à 0,680."""
        low, high = measure_links._interval(0.5, 53)
        assert low == pytest.approx(math.tanh(math.atanh(0.5) - 1.96 / 7))
        assert (round(low, 3), round(high, 3)) == (0.263, 0.680)

    def test_the_margin_holds_ninety_five_times_in_a_hundred(self) -> None:
        """Mille paires sans aucun lien : zéro sort de la marge dans environ 5 % des cas."""
        moves = np.random.default_rng(7).normal(size=(1_000, 84, 3))
        outside = 0
        for steps in moves:
            low, high = measure_links._interval(
                measure_links._strength([tuple(step) for step in steps]), len(steps)
            )
            outside += not low < 0 < high
        assert 0.03 < outside / len(moves) < 0.07

    def test_a_price_that_never_moves_is_linked_to_nothing(self) -> None:
        found = _check(_OIL, dict.fromkeys(_OIL, 1.0))
        assert found.strength == 0 and found.state is LinkState.ABSENT

    def test_a_copy_of_the_world_fund_is_linked_to_nothing(self) -> None:
        assert _check(_WORLD, _WORLD).strength == 0


class TestAhead:
    """Annoncer l'autre est rare : il faut le montrer deux fois."""

    @staticmethod
    def _steps(
        count: int = 84, *, is_late: bool = True, turns: bool = False
    ) -> list[tuple[float, ...]]:
        noise = np.random.default_rng(3)
        early, market = noise.normal(size=count + 1), noise.normal(size=count)
        late = np.roll(early, 1) if is_late else noise.normal(size=count + 1)
        if turns:
            late[count // 2 :] *= -1
        late = late + 0.5 * noise.normal(size=count + 1)
        return list(zip(early[1:], late[1:], market, strict=True))

    def test_the_first_to_move_is_named(self) -> None:
        steps = self._steps()
        assert measure_links._ahead(steps, Topic.OIL, Topic.CANADIAN_DOLLAR) is Topic.OIL
        swapped = [(theirs, ours, market) for ours, theirs, market in steps]
        found = measure_links._ahead(swapped, Topic.OIL, Topic.CANADIAN_DOLLAR)
        assert found is Topic.CANADIAN_DOLLAR

    def test_what_worked_only_once_is_not_believed(self) -> None:
        """Trouvé sur une moitié de l'année, démenti par l'autre."""
        steps = self._steps(turns=True)
        assert measure_links._ahead(steps, Topic.OIL, Topic.CANADIAN_DOLLAR) is None

    def test_chance_is_not_taken_for_a_forecast(self) -> None:
        assert measure_links._ahead(self._steps(is_late=False), Topic.OIL, Topic.GOLD) is None

    def test_moving_together_is_not_moving_first(self) -> None:
        assert _check(_OIL, walk(3, 0.004, follows=_OIL, share=0.3)).ahead is None


class TestBook:
    """Les liens vérifiés arrivent dans le fichier de chaque devise."""

    def test_links_join_two_followed_topics(self) -> None:
        assert KNOWN_LINKS.keys() == set(KnownLink)
        for first, second, _ in KNOWN_LINKS.values():
            assert first in RECIPES and second in RECIPES and first is not second

    def test_a_link_with_the_chosen_currency_is_left_out(self) -> None:
        prices = {WORLD_FUND: _WORLD, BRENT: _OIL}
        books = {c: measure_trends(prices, rates(), {}, c) for c in Currency}
        found = {currency: {c.link for c in book.checks} for currency, book in books.items()}
        both = {KnownLink.OIL_AND_CANADIAN_DOLLAR, KnownLink.OIL_AND_NORWEGIAN_KRONE}
        assert found[Currency.EURO] == found[Currency.DOLLAR] == both
        assert found[Currency.CANADIAN_DOLLAR] == {KnownLink.OIL_AND_NORWEGIAN_KRONE}
        assert books[Currency.EURO].other_currency is Currency.DOLLAR
        assert books[Currency.DOLLAR].other_currency is Currency.EURO

    def test_a_link_measured_too_little_is_left_out(self) -> None:
        few = {day: _OIL[day] for day in sorted(_OIL)[-150:]}
        series = {Topic.OIL: few, Topic.CANADIAN_DOLLAR: walk(3)}
        assert check_known_links(series, _WORLD, (series, _WORLD)) == ()

    def test_the_other_currency_can_miss_a_topic(self) -> None:
        series = {Topic.OIL: _OIL, Topic.CANADIAN_DOLLAR: walk(3, 0.004, follows=_OIL, share=0.3)}
        (found,) = check_known_links(series, _WORLD, ({Topic.OIL: _OIL}, _WORLD))
        assert found.elsewhere is None and found.state is LinkState.HOLDS

    def test_an_agitated_market_is_measured(self) -> None:
        def unrest(world: _Prices) -> float:
            return measure_trends({WORLD_FUND: world}, rates(), {}, Currency.EURO).unrest

        turn = max(d for d in _WORLD if d < LAST_DAY - timedelta(91))
        wild = walk(4, 0.03)
        shaken = {
            d: p if d <= turn else _WORLD[turn] * wild[d] / wild[turn] for d, p in _WORLD.items()
        }
        assert 0.7 < unrest(_WORLD) < 1.3 < 1.5 < unrest(shaken)
