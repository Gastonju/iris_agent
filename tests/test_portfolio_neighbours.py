"""Tests des voisines d'une action : celles qui bougeaient comme elle avant sa chute."""

from __future__ import annotations

import math
import random
from collections.abc import Mapping
from datetime import date, timedelta

import pytest

from modules.portfolio.entities.idea import (
    OWN_FALL,
    Argument,
    Candidate,
    ChangeRange,
    Doubt,
    Idea,
    Listing,
    TradedPrice,
)
from modules.portfolio.use_cases import find_neighbours
from modules.portfolio.use_cases.find_doubts import find_doubts
from modules.portfolio.use_cases.find_ideas import find_ideas
from modules.portfolio.use_cases.find_neighbours import NEIGHBOURS, measure_neighbours
from modules.portfolio.use_cases.follow_prices import STEP_DAYS, SharePrices
from modules.portfolio.use_cases.identify_business import identify_business
from tests._ideas import APPLE, LAST_DAY, candidate, foreign, idea, quarters
from tests._statements import TODAY

_HIGH_DAY = date(2026, 9, 30)
_FIRST_DAY = _HIGH_DAY - timedelta(300)
_SUBJECT = 1
# Un même nombre fait bouger ensemble ; les autres sociétés ont chacune le leur.
_TOGETHER, _APART = 7, 1_000
_ENOUGH = 60


def _moves(seed: int) -> list[float]:
    noise = random.Random(seed)  # noqa: S311
    return [noise.gauss(0, 0.02) for _ in range((LAST_DAY - _FIRST_DAY).days + 1)]


def _prices(seed: int, own: int, change: float) -> Mapping[date, TradedPrice]:
    """Des cours qui suivent un hasard commun jusqu'au plus haut, puis filent droit au dernier."""
    common, alone = _moves(seed), _moves(own)
    found = {}
    for rank, (shared, single) in enumerate(zip(common, alone, strict=True)):
        day = _FIRST_DAY + timedelta(rank)
        if day.weekday() >= 5:
            continue
        since = (day - _HIGH_DAY).days
        if since < -2:
            level = 85 * math.exp(shared + single / 10)
        else:
            level = 100 * (1 + change) ** (max(since, 0) / (LAST_DAY - _HIGH_DAY).days)
        found[day] = TradedPrice(level, 5_000.0)
    return found


def _company(number: int, seed: int, change: float) -> Candidate:
    listing = Listing(f"T{number}", APPLE, _prices(seed, number + 50, change))
    # Un code différent pour chacune : seuls les cours peuvent dire qui sont les voisines.
    return candidate(str(number), listings=(listing,), sic=str(3000 + 10 * number))


def _search(fall: float, neighbours: float, everyone: float, close: int = NEIGHBOURS) -> Idea:
    companies = [_company(_SUBJECT, _TOGETHER, fall)]
    companies += [_company(2 + n, _TOGETHER, neighbours) for n in range(close)]
    companies += [_company(100 + n, _APART + n, everyone) for n in range(_ENOUGH)]
    ideas = {idea.company: idea for idea in find_ideas(companies, TODAY).ideas}
    return ideas[str(_SUBJECT)]


def _range(low: float, high: float | None = None) -> ChangeRange:
    """À un demi-point près : `0.4` pour les trois découpages, `-0.4, 0.1` s'ils s'opposent."""
    high = low if high is None else high
    return ChangeRange(pytest.approx(low, abs=0.005), pytest.approx(high, abs=0.005))


def _share(seed: int, own: int, change: float) -> SharePrices:
    return {day: price.close for day, price in _prices(seed, own, change).items()}, ()


def _walk(before: int, after: int, own: int, change: float) -> SharePrices:
    """Des cours qui suivent un hasard jusqu'au plus haut, et un autre ensuite."""
    calm, falling, alone = _moves(before), _moves(after), _moves(own)
    prices = {}
    for rank, single in enumerate(alone):
        day = _FIRST_DAY + timedelta(rank)
        since = max((day - _HIGH_DAY).days, 0) / (LAST_DAY - _HIGH_DAY).days
        # Trois fois plus fort ensuite : lu par erreur, il choisirait à lui seul.
        noise = (3 * falling[rank] if since else calm[rank]) + single / 10
        # Aucun hasard aux deux bouts : l'évolution mesurée est exactement celle voulue.
        prices[day] = 100 * (1 + change) ** since * math.exp(noise if 0 < since < 1 else 0)
        if day < _HIGH_DAY:
            prices[day] = 100 * math.exp(noise)
    return prices, ()


def _doubts(idea: Idea) -> dict[Doubt, float | None]:
    return {argument.doubt: argument.value for argument in idea.arguments}


@pytest.mark.parametrize(
    ("fall", "neighbours", "everyone", "own"),
    [
        (-0.49, -0.28, -0.03, -0.29),
        (-0.56, -0.51, -0.03, -0.10),
        (-0.32, -0.34, -0.01, 0.03),
        (-0.52, -0.15, -0.03, -0.44),
        (-0.32, -0.03, 0.0, -0.30),
    ],
    ids=["ALGM", "AMAT", "MTSI", "AGX", "DDOG"],
)
def test_the_table_of_the_plan(fall: float, neighbours: float, everyone: float, own: float) -> None:
    """Relevé le 28 décembre 2026 sur les vrais cours, refait ici avec des cours inventés."""
    found = _search(fall, neighbours, everyone)
    assert _HIGH_DAY - timedelta(2) <= found.high_day <= _HIGH_DAY
    assert (found.fall, found.market_change) == pytest.approx((fall, everyone), abs=0.005)
    assert found.neighbours == _range(neighbours)
    doubts = _doubts(found)
    assert Doubt.WHOLE_SECTOR not in doubts
    assert (Doubt.NEIGHBOURS_FELL in doubts) is (neighbours <= -0.25)
    # Bien plus que ses voisines : la cause inconnue porte alors ce chiffre.
    assert doubts[Doubt.UNKNOWN_CAUSE] == (pytest.approx(own, abs=0.03) if own < -0.25 else None)
    assert found.fell_like_neighbours is (own >= -0.25)


class TestChoice:
    """Les voisines sont choisies avant la chute, jamais parce qu'elles ont chuté aussi."""

    def test_those_that_only_fell_with_it_are_not_neighbours(self) -> None:
        subject = _company(_SUBJECT, _TOGETHER, -0.5)
        steady = [_company(2 + n, _TOGETHER, 0.02) for n in range(NEIGHBOURS)]
        fallen = [_company(100 + n, _APART + n, -0.5) for n in range(30)]
        found = {i.company: i for i in find_ideas([subject, *fallen, *steady], TODAY).ideas}
        assert found[str(_SUBJECT)].neighbours == _range(0.02)

    def test_those_that_only_moved_with_it_afterwards_are_not_either(self) -> None:
        """Le hasard qui les lie commence après le plus haut : il ne doit rien choisir."""
        own = _walk(1, 2, 10, -0.4)
        before = [_walk(1, 3 + n, 20 + n, -0.1) for n in range(NEIGHBOURS)]
        after = [_walk(50 + n, 2, 80 + n, -0.4) for n in range(NEIGHBOURS)]
        assert measure_neighbours(own, [*after, *before], _HIGH_DAY, LAST_DAY) == _range(-0.1)

    def test_the_one_in_the_middle_speaks_for_the_fifteen(self) -> None:
        """Une voisine rachetée au triple ne doit pas cacher que les autres ont chuté."""
        own = _share(_TOGETHER, 1, -0.4)
        changes = [2.0] * 7 + [-0.3] * 8
        others = [_share(_TOGETHER, 60 + n, change) for n, change in enumerate(changes)]
        assert measure_neighbours(own, others, _HIGH_DAY, LAST_DAY) == _range(-0.3)

    def test_the_three_ways_to_cut_the_year_all_count(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Avec une seule, le chiffre dépendrait du jour où la nuit tourne."""
        own = _share(_TOGETHER, 1, -0.4)
        others = [_share(_TOGETHER, 60 + n, -0.1 * (n % 3 + 1)) for n in range(3 * NEIGHBOURS)]
        ranks = {id(prices): n for n, (prices, _) in enumerate(others)}

        def link(_own: SharePrices, other: SharePrices, skipped: int) -> float:
            return 0.9 if ranks[id(other[0])] % STEP_DAYS == skipped else 0.5

        monkeypatch.setattr(find_neighbours, "_until", lambda share, _last: share)
        monkeypatch.setattr(find_neighbours, "moves_together", link)
        found = measure_neighbours(own, others, _HIGH_DAY, LAST_DAY)
        assert found == _range(-0.3, -0.1)

    def test_a_link_by_chance_is_not_a_neighbour(self) -> None:
        """Parmi des milliers d'actions, quinze bougent toujours un peu comme elle."""
        own = _walk(1, 1, 10, -0.4)
        strangers = [_walk(100 + n, 1, 300 + n, -0.4) for n in range(80)]
        assert measure_neighbours(own, strangers, _HIGH_DAY, LAST_DAY) is None
        close = [_walk(1, 1, 500 + n, -0.4) for n in range(8)]
        assert measure_neighbours(own, strangers + close, _HIGH_DAY, LAST_DAY) == _range(-0.4)

    def test_too_few_to_compare(self) -> None:
        """Avec quatorze actions, « la moitié » ne dirait plus la même chose : c'est inconnu."""
        own = _share(_TOGETHER, 1, -0.4)
        for count in (NEIGHBOURS - 1, NEIGHBOURS):
            others = [_share(_TOGETHER, 60 + n, -0.3) for n in range(count)]
            found = measure_neighbours(own, others, _HIGH_DAY, LAST_DAY)
            assert (found is None) is (count < NEIGHBOURS)

    def test_an_action_without_a_past_does_not_count(self) -> None:
        """Entrée en bourse après le plus haut : rien ne dit avec qui elle bougeait."""
        own = _share(_TOGETHER, 1, -0.4)
        young = {d: price for d, price in _share(_TOGETHER, 2, -0.4)[0].items() if d >= _HIGH_DAY}
        assert measure_neighbours(own, [(young, ())] * 40, _HIGH_DAY, LAST_DAY) is None


class TestArguments:
    """Les voisines remplacent le code du métier, qui ne sert que si elles manquent."""

    def test_the_code_of_the_business_is_used_without_neighbours(self) -> None:
        same = [candidate(str(n), n) for n in range(1, 7)]
        (first, *_) = find_ideas(same, TODAY).ideas
        assert first.neighbours is None and not first.fell_like_neighbours
        sector = _doubts(first)[Doubt.WHOLE_SECTOR]
        assert sector is not None and sector <= -0.25

    def test_the_neighbours_win_over_the_code_of_the_business(self) -> None:
        """Le cas de MKSI : son code la range avec des métiers qui n'ont pas bougé."""
        found = _search(-0.54, -0.49, -0.03)
        assert found.neighbours is not None
        assert _doubts(found)[Doubt.NEIGHBOURS_FELL] == found.neighbours.high
        # Et si elles n'ont pas chuté, la baisse du métier ne dit plus rien.
        history = quarters()
        business = identify_business(history.quarters[0], "3674")
        steady = find_doubts(history, business, -0.4, neighbours=ChangeRange(-0.3, -0.24))
        assert not {Doubt.WHOLE_SECTOR, Doubt.NEIGHBOURS_FELL} & {a.doubt for a in steady}

    def test_abroad_the_unread_news_carry_the_figure(self) -> None:
        companies = [
            foreign(
                str(n),
                listings=(Listing(f"T{n}", APPLE, _prices(_TOGETHER, n + 50, change)),),
            )
            for n, change in enumerate([-0.5, *[0.0] * NEIGHBOURS], start=1)
        ]
        (found,) = find_ideas(companies, TODAY, {"EUR": 1.0}).ideas
        assert _doubts(found)[Doubt.UNREAD_NEWS] == pytest.approx(-0.5, abs=0.01)
        # Ce n'est toujours pas un argument précis : il dit ce qu'Iris ignore.
        assert not found.can_be_shown

    @pytest.mark.parametrize(("own", "is_first"), [(-0.26, True), (-0.25, False), (None, False)])
    def test_a_fall_of_its_own_comes_before_the_debt(
        self, own: float | None, is_first: bool
    ) -> None:
        history = quarters({"stock_compensation": 1.0})
        business = identify_business(history.quarters[0], "3674")
        found = find_doubts(history, business, -0.3, own_fall=own, year_change=0.2)
        cause = Argument(Doubt.UNKNOWN_CAUSE, own if is_first else None)
        assert cause in found
        assert [a.doubt for a in found].count(Doubt.UNKNOWN_CAUSE) == 1

    @pytest.mark.parametrize(
        ("low", "high", "is_alone", "is_alike"),
        [(-0.20, -0.10, True, False), (-0.50, -0.10, False, False), (-0.50, -0.40, False, True)],
    )
    def test_no_conclusion_when_the_measures_disagree(
        self, low: float, high: float, is_alone: bool, is_alike: bool
    ) -> None:
        """À -50 %, ses voisines à -10 ou à -50 % disent le contraire l'une de l'autre."""
        found = idea(price=50.0, neighbours=ChangeRange(low, high))
        assert found.neighbours is not None
        least = found.neighbours.compare(found.fall).high
        assert (least < OWN_FALL) is is_alone
        assert found.fell_like_neighbours is is_alike
