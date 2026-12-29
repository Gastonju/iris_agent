"""Tests des voisines d'une action : celles qui bougeaient comme elle avant sa chute."""

from __future__ import annotations

import math
import random
from collections.abc import Mapping
from datetime import date, timedelta

import pytest

from modules.portfolio.entities.idea import Argument, Candidate, Doubt, Idea, Listing, TradedPrice
from modules.portfolio.use_cases.find_doubts import find_doubts
from modules.portfolio.use_cases.find_ideas import find_ideas
from modules.portfolio.use_cases.find_neighbours import NEIGHBOURS, measure_neighbours
from modules.portfolio.use_cases.identify_business import identify_business
from tests._ideas import APPLE, LAST_DAY, candidate, foreign, quarters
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
    assert (found.fall, found.neighbours_change, found.market_change) == pytest.approx(
        (fall, neighbours, everyone), abs=0.005
    )
    assert found.own_fall == pytest.approx(own, abs=0.03)
    doubts = _doubts(found)
    assert (Doubt.WHOLE_SECTOR in doubts) is (neighbours <= -0.25)
    # Bien plus que ses voisines : la cause inconnue porte alors ce chiffre.
    assert doubts[Doubt.UNKNOWN_CAUSE] == (found.own_fall if own < -0.25 else None)


class TestChoice:
    """Les voisines sont choisies avant la chute, jamais parce qu'elles ont chuté aussi."""

    def test_those_that_only_fell_with_it_are_not_neighbours(self) -> None:
        subject = _company(_SUBJECT, _TOGETHER, -0.5)
        steady = [_company(2 + n, _TOGETHER, 0.02) for n in range(NEIGHBOURS)]
        fallen = [_company(100 + n, _APART + n, -0.5) for n in range(30)]
        found = {i.company: i for i in find_ideas([subject, *fallen, *steady], TODAY).ideas}
        assert found[str(_SUBJECT)].neighbours_change == pytest.approx(0.02, abs=0.005)

    def test_the_days_after_the_high_change_nothing(self) -> None:
        def shares(change: float) -> list[tuple[dict[date, float], tuple[()]]]:
            return [
                ({d: p.close for d, p in _prices(seed, 50 + n, change).items()}, ())
                for n, seed in enumerate([_TOGETHER] * 15 + [_APART + n for n in range(15)])
            ]

        own, *others = shares(-0.4)
        until = LAST_DAY
        known = measure_neighbours(own, [*others, own], _HIGH_DAY, until)
        # Les mêmes cours jusqu'au plus haut, et des suites qui s'opposent.
        flipped = [
            (
                {d: p if d <= _HIGH_DAY else 200 - p for d, p in prices.items()},
                jumps,
            )
            for prices, jumps in [*others, own]
        ]
        assert known == pytest.approx(-0.4, abs=0.005)
        assert measure_neighbours(own, flipped, _HIGH_DAY, until) == pytest.approx(0.4, abs=0.01)

    def test_too_few_to_compare(self) -> None:
        """Avec quatorze actions, « la moitié » ne dirait plus la même chose : c'est inconnu."""
        own = ({d: p.close for d, p in _prices(_TOGETHER, 1, -0.4).items()}, ())
        for count in (NEIGHBOURS - 1, NEIGHBOURS):
            others = [
                ({d: p.close for d, p in _prices(_TOGETHER, 60 + n, -0.3).items()}, ())
                for n in range(count)
            ]
            found = measure_neighbours(own, others, _HIGH_DAY, LAST_DAY)
            assert (found is None) is (count < NEIGHBOURS)

    def test_an_action_without_a_past_does_not_count(self) -> None:
        """Entrée en bourse après le plus haut : rien ne dit avec qui elle bougeait."""
        own = ({d: p.close for d, p in _prices(_TOGETHER, 1, -0.4).items()}, ())
        young = {d: p.close for d, p in _prices(_TOGETHER, 2, -0.4).items() if d >= _HIGH_DAY}
        assert measure_neighbours(own, [(young, ())] * 40, _HIGH_DAY, LAST_DAY) is None


class TestArguments:
    """Les voisines remplacent le code du métier, qui ne sert que si elles manquent."""

    def test_the_code_of_the_business_is_used_without_neighbours(self) -> None:
        same = [candidate(str(n), n) for n in range(1, 7)]
        (first, *_) = find_ideas(same, TODAY).ideas
        assert first.neighbours_change is None and first.own_fall is None
        sector = _doubts(first)[Doubt.WHOLE_SECTOR]
        assert sector is not None and sector <= -0.25

    def test_the_neighbours_win_over_the_code_of_the_business(self) -> None:
        """Le cas de MKSI : son code la range avec des métiers qui n'ont pas bougé."""
        found = _search(-0.54, -0.49, -0.03)
        assert _doubts(found)[Doubt.WHOLE_SECTOR] == found.neighbours_change

    def test_abroad_the_unread_news_carry_the_figure(self) -> None:
        companies = [
            foreign(
                str(n),
                listings=(Listing(f"T{n}", APPLE, _prices(_TOGETHER, n + 50, change)),),
            )
            for n, change in enumerate([-0.5, *[0.0] * NEIGHBOURS], start=1)
        ]
        (found,) = find_ideas(companies, TODAY, {"EUR": 1.0}).ideas
        assert found.own_fall == pytest.approx(-0.5, abs=0.01)
        assert _doubts(found)[Doubt.UNREAD_NEWS] == found.own_fall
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
