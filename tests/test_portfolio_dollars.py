"""Tests du passage des cours en dollars : un choix d'affichage, qui ne change aucune idée."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from modules.portfolio.entities.idea import IdeaBook
from modules.portfolio.use_cases.convert_ideas import MissingRate, convert_to_dollars
from modules.portfolio.use_cases.follow_prices import known_day
from tests._ideas import DOLLARS, LAST_DAY, book, idea, tracked

# Les taux de `DOLLARS` : 1,20 au plus haut, 1,10 à la sortie de l'idée suivie, 1,05 à la fin.


def _converted(**changes: object) -> IdeaBook:
    return convert_to_dollars(book(dollars=DOLLARS, **changes))


def test_each_price_has_the_rate_of_its_own_day() -> None:
    (found,) = _converted().ideas
    assert (found.price, found.high) == (pytest.approx(63.0), pytest.approx(120.0))
    # Le dollar a monté depuis le plus haut : la baisse est plus forte qu'en euros.
    assert found.fall == pytest.approx(-0.475)


def test_gains_follow_the_dollar_and_the_winner_stays_the_same() -> None:
    (found,) = _converted().tracked
    change = 1.05 / 1.10
    assert found.price == pytest.approx(77.0)
    assert found.gain == pytest.approx(0.9 * change - 1)
    assert found.fund_gain == pytest.approx(1.02 * change - 1)
    before = tracked().lead
    assert before is not None and found.lead is not None
    assert found.lead == pytest.approx(before * change)


def test_unknown_fund_stays_unknown() -> None:
    assert _converted(tracked=(tracked(fund_gain=None),)).tracked[0].fund_gain is None


def test_nothing_else_changes() -> None:
    before, after = book(dollars=DOLLARS), _converted()
    assert (after.searched_on, after.steps, after.dollars) == (
        before.searched_on,
        before.steps,
        before.dollars,
    )
    # Les ventes doivent se retrouver dans le document officiel.
    assert (after.ideas[0].revenue, after.ideas[0].currency) == (160e6, "USD")
    assert after.ideas[0].arguments == before.ideas[0].arguments


@pytest.mark.parametrize("missing", sorted(DOLLARS))
def test_one_missing_rate_stops_everything(missing: date) -> None:
    known = {day: rate for day, rate in DOLLARS.items() if day != missing}
    with pytest.raises(MissingRate):
        convert_to_dollars(book(dollars=known))


def test_closed_day_takes_the_rate_before_it() -> None:
    sunday = date(2026, 12, 20)
    dollars = {**DOLLARS, date(2026, 12, 18): 1.06, date(2026, 12, 21): 9.0}
    (found,) = convert_to_dollars(book(ideas=(idea(price_day=sunday),), dollars=dollars)).ideas
    assert found.price == pytest.approx(60 * 1.06)


@pytest.mark.parametrize(("late", "is_known"), [(0, True), (7, True), (8, False), (-1, False)])
def test_a_known_day_is_never_old_nor_to_come(late: int, is_known: bool) -> None:
    found = known_day({LAST_DAY: 1.0}, LAST_DAY + timedelta(late))
    assert found == (LAST_DAY if is_known else None)
