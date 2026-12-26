"""Tests du passage des cours en dollars, chacun au taux de son propre jour."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from modules.portfolio.entities.idea import TradedPrice
from modules.portfolio.use_cases.convert_prices import convert_candidate, convert_closes
from modules.portfolio.use_cases.follow_prices import known_day
from tests._ideas import APPLE, LAST_DAY, candidate, listing

_FRIDAY, _SUNDAY, _MONDAY = date(2026, 12, 18), date(2026, 12, 20), date(2026, 12, 21)
_DOLLARS = {_FRIDAY: 1.06, _MONDAY: 1.05}


def test_each_price_has_the_rate_of_its_own_day() -> None:
    found = convert_closes({_FRIDAY: 100.0, _MONDAY: 100.0}, _DOLLARS)
    assert found == {_FRIDAY: pytest.approx(106.0), _MONDAY: pytest.approx(105.0)}


def test_a_closed_day_takes_the_rate_before_it() -> None:
    assert convert_closes({_SUNDAY: 100.0}, _DOLLARS) == {_SUNDAY: pytest.approx(106.0)}


def test_a_day_without_a_rate_has_no_price() -> None:
    """Un cours converti à un taux inventé serait faux sans que personne le voie."""
    closes = {_FRIDAY - timedelta(1): 100.0, _MONDAY + timedelta(8): 100.0, _MONDAY: 100.0}
    assert set(convert_closes(closes, _DOLLARS)) == {_MONDAY}


def test_only_the_prices_of_a_company_change() -> None:
    before = candidate(listings=(listing(APPLE), listing("DE0007164600", 2)))
    after = convert_candidate(before, {LAST_DAY: 1.05})
    for old, new in zip(before.listings, after.listings, strict=True):
        price = old.prices[LAST_DAY]
        assert new.prices == {
            LAST_DAY: TradedPrice(
                pytest.approx(price.close * 1.05), pytest.approx(price.turnover * 1.05)
            )
        }
        assert (new.ticker, new.isin, new.jumps) == (old.ticker, old.isin, old.jumps)
    assert after.history == before.history
    assert after.announcements == before.announcements


@pytest.mark.parametrize(("late", "is_known"), [(0, True), (7, True), (8, False), (-1, False)])
def test_a_known_day_is_never_old_nor_to_come(late: int, is_known: bool) -> None:
    found = known_day({LAST_DAY: 1.0}, LAST_DAY + timedelta(late))
    assert found == (LAST_DAY if is_known else None)
