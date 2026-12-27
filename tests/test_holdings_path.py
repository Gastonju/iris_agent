"""La valeur d'un portefeuille semaine après semaine, refaite à la main."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.holding import Purchase
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.entities.risk import Review
from modules.portfolio.use_cases.review_holdings import review_holdings
from modules.portfolio.use_cases.value_holdings import value_holdings
from tests._holdings import APPLE, LVMH, UNTIL, WORLD, price_book, purchase, rate_book

_WEEK = timedelta(weeks=1)
_LVMH = [100.0, 110.0, 120.0, 130.0, 140.0]
_WORLD = [50.0, 50.0, 55.0, 60.0, 50.0]


def _review(
    purchases: list[Purchase], prices: HistoryBook, rates: RateBook | None = None
) -> Review:
    return review_holdings(purchases, prices, rates or rate_book(), Currency.EURO, None)


def test_each_purchase_joins_the_curve_the_week_it_was_made() -> None:
    first = purchase(LVMH, 2, 100.0, day=UNTIL - 4 * _WEEK)
    second = purchase(LVMH, 1, 125.0, day=UNTIL - 2 * _WEEK)
    path = _review([first, second], price_book({LVMH: _LVMH, WORLD: _WORLD})).path
    assert path is not None
    assert path.days == tuple(UNTIL - n * _WEEK for n in (4, 3, 2, 1, 0))
    assert path.paid == (200, 200, 325, 325, 325)
    assert path.own == (200, 220, 360, 390, 420)
    # 200 € font 4 parts à 50 €. 125 € en font 2,27 de plus, à 55 €.
    assert path.world == pytest.approx((200, 200, 345, 6.2727 * 60, 6.2727 * 50), rel=1e-4)


def test_the_curve_ends_on_the_figures_written_next_to_it() -> None:
    prices = price_book({LVMH: _LVMH, WORLD: _WORLD}, until=UNTIL - timedelta(days=2))
    review = _review([purchase(LVMH, 3, 90.0, day=UNTIL - 4 * _WEEK)], prices)
    world = review.valuation.world
    assert review.path is not None and world is not None
    assert review.path.days[-1] == prices.until
    assert (review.path.paid[-1], review.path.own[-1]) == (world.cost, world.value)
    assert review.path.world[-1] == pytest.approx(world.world_value)


def test_a_purchase_made_after_the_last_session_is_in_the_last_point() -> None:
    bought = [
        purchase(LVMH, 2, 100.0, day=UNTIL - 4 * _WEEK),
        purchase(LVMH, 1, 140.0, day=UNTIL + timedelta(days=2)),
    ]
    review = _review(bought, price_book({LVMH: _LVMH, WORLD: _WORLD}))
    assert review.path is not None
    assert review.path.own == (200, 220, 240, 260, 420)
    assert review.path.own[-1] == review.valuation.value
    assert review.path.paid[-1] == review.valuation.cost


def test_the_curve_follows_the_chosen_currency() -> None:
    dollars = rate_book(USD=lambda day: 1.0 if day <= UNTIL - _WEEK else 1.2)
    prices = price_book({LVMH: _LVMH, WORLD: _WORLD})
    bought = purchase(LVMH, 1, 100.0, day=UNTIL - 4 * _WEEK)
    review = review_holdings([bought], prices, dollars, Currency.DOLLAR, None)
    assert review.path is not None
    assert review.path.own == pytest.approx((100, 110, 120, 130, 140 * 1.2))
    assert review.trails[LVMH] == review.path.own


def test_the_curve_starts_where_every_price_is_known() -> None:
    # Un saut inexpliqué a fait retirer les deux premiers cours : rien n'est deviné à leur place.
    prices = price_book({LVMH: [None, None, *_LVMH], WORLD: [50.0, 50.0, *_WORLD]})
    review = _review([purchase(LVMH, 1, 90.0, day=UNTIL - 6 * _WEEK)], prices)
    # Sans cours le jour de l'achat, le fonds Monde se compare quand même : lui en a un.
    assert review.path is not None
    assert review.path.days[0] == UNTIL - 4 * _WEEK
    assert review.path.own == tuple(_LVMH)


@pytest.mark.parametrize(
    "bought",
    [
        purchase(LVMH, 1, 100.0, day=None),
        purchase(LVMH, 1, 100.0, day=UNTIL - _WEEK),
        purchase(APPLE, 1, 100.0, day=UNTIL - 4 * _WEEK),
    ],
    ids=["sans date", "trop récent", "sans cours"],
)
def test_there_is_no_curve_when_it_would_show_nothing(bought: Purchase) -> None:
    assert _review([bought], price_book({LVMH: _LVMH, WORLD: _WORLD})).path is None


def test_a_new_security_has_no_small_curve_yet() -> None:
    review = _review(
        [purchase(LVMH), purchase(APPLE)], price_book({LVMH: _LVMH, APPLE: [1.0, 2.0]})
    )
    assert set(review.trails) == {LVMH}


def test_the_week_of_the_whole_adds_up_what_each_line_did() -> None:
    # 120 € devenus 130 €, et deux fois 50 € restés à 50 € : 220 € devenus 230 €.
    prices = price_book({LVMH: _LVMH[:4], APPLE: [50.0, 50.0]})
    held = [purchase(LVMH, 1), purchase(APPLE, 2)]
    valuation = value_holdings(held, prices, rate_book(), Currency.EURO)
    assert valuation.week_change == pytest.approx(230 / 220 - 1)
    # Le jour d'où part cette évolution : il est écrit à côté.
    assert valuation.week_start == UNTIL - _WEEK


def test_the_week_of_the_whole_is_unknown_when_a_large_part_was_not_traded() -> None:
    prices = price_book({LVMH: _LVMH, APPLE: [50.0, 50.0, None]})
    held = [purchase(LVMH, 1), purchase(APPLE, 2, day=date(2026, 12, 1))]
    assert value_holdings(held, prices, rate_book(), Currency.EURO).week_change is None
    small = [purchase(LVMH, 10), purchase(APPLE, 1)]
    known = value_holdings(small, prices, rate_book(), Currency.EURO).week_change
    assert known == pytest.approx(140 / 130 - 1)
