"""Ce que vaut un portefeuille, ce qu'il a gagné, et la part qui vient des monnaies.

Chaque chiffre attendu est refait à la main dans le test, sans passer par le code vérifié.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.holding import Slice, Valuation
from modules.portfolio.entities.price_history import HistoryBook, Split
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.use_cases.value_holdings import value_holdings
from tests._holdings import (
    APPLE,
    LVMH,
    MICROSOFT,
    SP500,
    SP500_HEDGED,
    SP500_HEDGED_NAME,
    SP500_NAME,
    UNTIL,
    WORLD,
    fund,
    price_book,
    purchase,
    rate_book,
)

_EURO, _DOLLAR = Currency.EURO, Currency.DOLLAR
_LAST_YEAR = date(2025, 12, 19)
# Le dollar perd 10 % : un euro en valait 1, il en vaut 1,10 depuis janvier.
_WEAKER_DOLLAR = rate_book(USD=lambda day: 1.0 if day < date(2026, 1, 1) else 1.1)


def _only(valuation: Valuation):  # type: ignore[no-untyped-def]
    (line,) = valuation.lines
    return line


def test_an_unhedged_american_fund_bought_in_euros_loses_with_the_dollar() -> None:
    # Bourse américaine : +21 % en dollars (100 $ devenus 121 $). En euros, 121 / 1,10 = 110 €.
    prices = price_book({SP500: [100.0, 110.0]})
    bought = fund(SP500, SP500_NAME, price=100.0)
    line = _only(value_holdings([bought], prices, _WEAKER_DOLLAR, _EURO))
    assert line.value == 110
    assert line.exposure.currency == "USD"
    assert line.gain.amount == pytest.approx(10)
    assert line.gain.from_price == pytest.approx(21)
    assert line.gain.from_exchange == pytest.approx(-11)


def test_the_hedged_version_of_the_same_fund_owes_nothing_to_the_dollar() -> None:
    prices = price_book({SP500_HEDGED: [100.0, 121.0]})
    bought = fund(SP500_HEDGED, SP500_HEDGED_NAME, price=100.0)
    line = _only(value_holdings([bought], prices, _WEAKER_DOLLAR, _EURO))
    assert (line.exposure.currency, line.exposure.is_hedged) == ("EUR", True)
    assert (line.gain.from_price, line.gain.from_exchange) == (pytest.approx(21), pytest.approx(0))


def test_the_same_purchase_seen_in_dollars_shows_the_local_gain_only() -> None:
    prices = price_book({SP500: [100.0, 110.0]})
    bought = fund(SP500, SP500_NAME, price=100.0)
    line = _only(value_holdings([bought], prices, _WEAKER_DOLLAR, _DOLLAR))
    assert line.value == pytest.approx(121)
    assert line.cost == pytest.approx(100)
    assert line.gain.currency == "USD"
    assert (line.gain.from_price, line.gain.from_exchange) == (pytest.approx(21), pytest.approx(0))


def test_a_european_share_seen_in_dollars_gains_when_the_dollar_falls() -> None:
    # 100 € restent 100 €, mais valaient 100 $ et en valent 110.
    prices = price_book({LVMH: [100.0, 100.0]})
    line = _only(value_holdings([purchase(LVMH)], prices, _WEAKER_DOLLAR, _DOLLAR))
    assert line.gain.amount == pytest.approx(10)
    assert (line.gain.from_price, line.gain.from_exchange) == (pytest.approx(0), pytest.approx(10))


def test_each_purchase_is_converted_at_the_rate_of_its_own_day() -> None:
    prices = price_book({APPLE: [100.0, 100.0]})
    bought = [
        purchase(APPLE, 2, 110.0, currency="USD", day=_LAST_YEAR),  # 220 € quand 1 € = 1 $.
        purchase(APPLE, 1, 110.0, currency="USD", day=date(2026, 6, 1)),  # 100 € à 1,10 $.
    ]
    line = _only(value_holdings(bought, prices, _WEAKER_DOLLAR, _EURO))
    assert (line.quantity, line.value) == (3, 300)
    assert line.cost == pytest.approx(320)
    assert line.gain.amount == pytest.approx(-20)


def test_a_price_paid_in_pounds_goes_through_the_euro() -> None:
    prices = price_book({LVMH: [100.0, 100.0]})
    # 80 £ à 0,80 £ pour 1 € font 100 €, puis 100 $ au jour de l'achat.
    bought = purchase(LVMH, price=80.0, currency="GBP")
    valuation = value_holdings([bought], prices, _WEAKER_DOLLAR, _DOLLAR)
    assert valuation.cost == pytest.approx(100)
    assert valuation.value == pytest.approx(110)


def test_a_gain_without_a_date_stays_in_the_currency_that_was_paid() -> None:
    prices = price_book({APPLE: [100.0, 100.0], LVMH: [100.0, 120.0]})
    bought = [
        purchase(APPLE, price=100.0, currency="USD", day=None),
        purchase(LVMH, price=100.0, day=None),
    ]
    valuation = value_holdings(bought, prices, _WEAKER_DOLLAR, _EURO)
    lvmh, apple = valuation.lines
    # 100 € valent 110 $ aujourd'hui, et 100 $ ont été payés. Le prix payé en euros est inconnu.
    assert apple.cost is None
    assert (apple.gain.currency, apple.gain.amount) == ("USD", pytest.approx(10))  # type: ignore[union-attr]
    # Payée en euros : son gain est sûr, même sans date.
    assert lvmh.gain is not None and lvmh.gain.amount == pytest.approx(20)
    # Le total ne mélange pas les devises, et ne compte que ce qui est sûr.
    assert (valuation.value, valuation.cost, valuation.gain) == (220, 100, pytest.approx(20))


def test_two_currencies_paid_without_a_date_give_no_gain_at_all() -> None:
    prices = price_book({APPLE: [100.0, 100.0]})
    bought = [
        purchase(APPLE, currency="USD", day=None),
        purchase(APPLE, currency="GBP", day=None),
    ]
    assert _only(value_holdings(bought, prices, _WEAKER_DOLLAR, _EURO)).gain is None


def test_a_rate_from_before_the_known_ones_is_never_guessed() -> None:
    prices = price_book({APPLE: [100.0, 100.0]})
    bought = purchase(APPLE, currency="USD", day=date(2010, 1, 4))
    line = _only(value_holdings([bought], prices, _WEAKER_DOLLAR, _EURO))
    assert line.cost is None
    assert line.gain.currency == "USD"


def test_a_security_without_a_recent_price_is_left_out_of_the_total() -> None:
    prices = price_book({LVMH: [100.0] * 4, APPLE: [50.0, None, None, None]})
    bought = [purchase(LVMH), purchase(APPLE), purchase(MICROSOFT)]
    valuation = value_holdings(bought, prices, rate_book(), _EURO)
    values = {line.isin: (line.value, line.weight) for line in valuation.lines}
    # Le cours d'Apple a trois semaines, celui de Microsoft n'existe pas.
    assert values == {LVMH: (100, 1), APPLE: (None, None), MICROSOFT: (None, None)}
    assert (valuation.value, valuation.gain) == (100, 0)


def test_the_same_money_in_a_world_fund_is_placed_on_the_same_days() -> None:
    # Vendredis 4, 11 et 18 décembre 2026.
    prices = price_book({LVMH: [100.0, 100.0, 90.0], WORLD: [50.0, 80.0, 100.0]})
    bought = [
        purchase(LVMH, 1, 100.0, day=date(2026, 12, 8)),  # Dernier vendredi connu : le 4.
        purchase(LVMH, 2, 100.0, day=date(2026, 12, 11)),
        purchase(LVMH, 5, 100.0, day=None),
        purchase(LVMH, 5, 100.0, day=date(2026, 11, 20)),  # Avant les premiers cours.
    ]
    world = value_holdings(bought, prices, rate_book(), _EURO).world
    assert world is not None
    assert (world.cost, world.value) == (300, 270)
    # 100 € doublent, 200 € gagnent un quart.
    assert world.world_value == pytest.approx(200 + 250)
    assert world.since == date(2026, 12, 8)


def test_the_world_comparison_follows_the_chosen_currency() -> None:
    dollar = rate_book(USD=lambda day: 1.0 if day <= date(2026, 12, 11) else 1.25)
    prices = price_book({LVMH: [100.0, 100.0], WORLD: [50.0, 60.0]})
    bought = purchase(LVMH, day=date(2026, 12, 11))
    world = value_holdings([bought], prices, dollar, _DOLLAR).world
    assert world is not None
    assert (world.cost, world.value) == (100, 125)
    assert world.world_value == pytest.approx(100 * 1.2 * 1.25)


def test_the_week_is_measured_from_the_friday_before() -> None:
    dollar = rate_book(USD=lambda day: 1.0 if day <= date(2026, 12, 11) else 1.1)
    prices = price_book({LVMH: [100.0, 105.0], APPLE: [100.0, None]})
    bought = [purchase(LVMH), purchase(APPLE)]
    changes = [
        {line.isin: line.week_change for line in value_holdings(bought, prices, dollar, c).lines}
        for c in (_EURO, _DOLLAR)
    ]
    assert changes[0] == {LVMH: pytest.approx(0.05), APPLE: None}
    assert changes[1][LVMH] == pytest.approx(1.05 * 1.1 - 1)


def _with_split(day: date, ratio: float = 10) -> HistoryBook:
    prices = price_book({APPLE: [100.0] * 60})
    known = replace(prices.histories[APPLE], splits=(Split(day, ratio),))
    return replace(prices, histories={APPLE: known})


@pytest.mark.parametrize(
    ("price", "entered_on", "expected"),
    [
        # Divisée depuis la saisie : la quantité entrée date d'avant.
        (1_000.0, date(2026, 1, 5), 10),
        # Entrée après, avec le prix d'avant : la personne a recopié son vieil avis d'opéré.
        (1_000.0, UNTIL, 10),
        # Entrée après, avec le prix corrigé que montre son courtier : rien ne manque.
        (100.0, UNTIL, 1),
    ],
)
def test_a_split_is_pointed_out_only_when_the_quantity_misses_it(
    price: float, entered_on: date, expected: float
) -> None:
    prices = _with_split(date(2026, 6, 10))
    bought = purchase(APPLE, 1, price, day=_LAST_YEAR, entered_on=entered_on)
    line = _only(value_holdings([bought], prices, rate_book(), _EURO))
    assert line.split_ratio == expected
    # La quantité n'est jamais changée à la place de la personne.
    assert line.quantity == 1


def test_a_price_jump_is_pointed_out_only_if_it_came_after_the_purchase() -> None:
    prices = price_book({APPLE: [100.0] * 60})
    known = replace(prices.histories[APPLE], broken_on=date(2026, 6, 10))
    prices = replace(prices, histories={APPLE: known})
    days = {
        day: _only(value_holdings([purchase(APPLE, day=day)], prices, rate_book(), _EURO)).broken_on
        for day in (_LAST_YEAR, date(2026, 7, 1), None)
    }
    assert days == {
        _LAST_YEAR: date(2026, 6, 10),
        date(2026, 7, 1): None,
        None: date(2026, 6, 10),
    }


def test_shares_of_currencies_and_places_add_up() -> None:
    prices = price_book({SP500: [100.0], WORLD: [100.0], LVMH: [100.0], APPLE: [100.0]})
    bought = [fund(SP500, SP500_NAME, quantity=4), fund(quantity=3), purchase(LVMH, 2)]
    bought.append(purchase(APPLE, 1))
    valuation = value_holdings(bought, prices, rate_book(), _EURO)
    assert valuation.currencies == (Slice("USD", 0.5), Slice("", 0.3), Slice("EUR", 0.2))
    assert valuation.places == (
        Slice("united_states", 0.5),
        Slice("world", 0.3),
        Slice("euro_area", 0.2),
    )


def test_an_empty_portfolio_is_worth_nothing_and_says_so() -> None:
    valuation = value_holdings([], price_book({LVMH: [100.0]}), rate_book(), _EURO)
    assert (valuation.value, valuation.lines, valuation.world) == (0, (), None)


def test_a_share_given_for_free_has_no_percentage() -> None:
    prices = price_book({LVMH: [100.0, 110.0]})
    line = _only(value_holdings([purchase(LVMH, price=0.0)], prices, rate_book(), _EURO))
    assert (line.value, line.gain) == (110, None)


def test_the_kind_of_a_line_is_that_of_its_latest_purchase() -> None:
    prices = price_book({SP500: [100.0]})
    bought = [purchase(SP500, name="Ancien nom"), fund(SP500, SP500_NAME)]
    line = _only(value_holdings(bought, prices, rate_book(), _EURO))
    assert (line.name, line.kind) == (SP500_NAME, SecurityKind.FUND)
