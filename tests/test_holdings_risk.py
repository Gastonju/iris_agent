"""Risque d'un portefeuille, sur des cas dont la réponse exacte est connue d'avance."""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pytest

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.holding import Purchase
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.entities.risk import Light, Review, Risk, ShockKind
from modules.portfolio.use_cases.measure_risk import _steady_covariance
from modules.portfolio.use_cases.review_holdings import review_holdings
from tests._holdings import (
    APPLE,
    ASML,
    FULL_YEAR,
    LVMH,
    MICROSOFT,
    NVIDIA,
    SP500,
    SP500_NAME,
    TOTAL,
    UNTIL,
    WORLD,
    Closes,
    closes,
    fund,
    price_book,
    purchase,
    rate_book,
    wave,
)

_YEAR = math.sqrt(52)
# Écart type d'une onde de 1 % sur 64 semaines, sur un an.
_WAVE_A_YEAR = 0.01 * math.sqrt(64 / 63) * _YEAR


def _review(
    weights: Mapping[str, float],
    series: Mapping[str, Closes],
    rates: RateBook | None = None,
    currency: Currency = Currency.EURO,
    risk_free: float | None = None,
) -> Review:
    """Portefeuille dont chaque ligne pèse ce qui est demandé. Le fonds Monde suit l'onde 1."""
    prices = price_book({WORLD: closes(wave(1)), **series})
    return review_holdings(
        _bought(weights, prices), prices, rates or rate_book(), currency, risk_free
    )


def _bought(weights: Mapping[str, float], prices: HistoryBook) -> list[Purchase]:
    found = []
    for isin, weight in weights.items():
        known = prices.histories.get(isin)
        quantity = 1_000 * weight / (known.price if known else 1.0)
        found.append(fund(isin, quantity=quantity) if isin == WORLD else purchase(isin, quantity))
    return found


def _risk(*args: object, **options: object) -> Risk:
    risk = _review(*args, **options).risk  # type: ignore[arg-type]
    assert risk is not None
    return risk


# ─── Des paris vraiment différents ────────────────────────────────────────────


def test_two_shares_that_always_move_together_are_one_bet() -> None:
    same = closes(wave(2))
    risk = _risk({APPLE: 0.5, LVMH: 0.5}, {APPLE: same, LVMH: same})
    assert risk.bets == 1
    assert [line.share for line in risk.lines] == [pytest.approx(0.5), pytest.approx(0.5)]
    assert risk.diversification is Light.RED


def test_four_unrelated_shares_are_four_bets() -> None:
    names = (APPLE, LVMH, ASML, TOTAL)
    series = {isin: closes(wave(n)) for n, isin in enumerate(names, start=2)}
    risk = _risk(dict.fromkeys(names, 0.25), series)
    assert risk.bets == 4
    assert risk.diversification is Light.GREEN
    # Quatre paris égaux divisent les mouvements par deux.
    assert risk.volatility == pytest.approx(_WAVE_A_YEAR / 2)


def test_a_big_line_carries_more_risk_than_money() -> None:
    risk = _risk({APPLE: 0.75, LVMH: 0.25}, {APPLE: closes(wave(2)), LVMH: closes(wave(3))})
    # 0,75² contre 0,25² : neuf dixièmes du risque pour trois quarts de l'argent.
    assert {line.isin: line.share for line in risk.lines} == {
        APPLE: pytest.approx(0.9),
        LVMH: pytest.approx(0.1),
    }
    assert risk.concentration is Light.RED


@pytest.mark.parametrize(
    ("weight", "expected"),
    [(0.249, Light.GREEN), (0.251, Light.AMBER), (0.399, Light.AMBER), (0.401, Light.RED)],
)
def test_the_company_light_follows_its_written_limits(weight: float, expected: Light) -> None:
    # La société bouge comme le fonds : sa part du risque est celle de son argent.
    risk = _risk({APPLE: weight, WORLD: 1 - weight}, {APPLE: closes(wave(1))})
    assert risk.concentration is expected


def test_a_line_that_moves_the_other_way_calms_the_rest() -> None:
    down = [-step for step in wave(2, 0.004)]
    risk = _risk({APPLE: 0.5, LVMH: 0.5}, {APPLE: closes(wave(2)), LVMH: closes(down)})
    assert risk.lines[-1].share < 0
    assert sum(line.share for line in risk.lines) == pytest.approx(1)


def test_shares_of_risk_always_add_up_to_everything() -> None:
    noise = random.Random(7)  # noqa: S311
    names = (APPLE, LVMH, ASML, TOTAL, MICROSOFT, NVIDIA)
    series = {isin: closes([noise.gauss(0.002, 0.03) for _ in range(70)]) for isin in names}
    risk = _risk({isin: n / 21 for n, isin in enumerate(names, start=1)}, series)
    assert sum(line.share for line in risk.lines) == pytest.approx(1)
    assert sum(line.weight for line in risk.lines) == pytest.approx(1)


def _reference_covariance(returns: Sequence[Sequence[float]]) -> np.ndarray:
    """Ledoit et Wolf (2004), « Honey, I shrunk the sample covariance matrix », annexes A et B.

    Écrit à part, avec les matrices de l'article, pour ne pas vérifier un code avec lui-même.
    """
    table = np.array(returns).T
    weeks, count = table.shape
    table = table - table.mean(axis=0)
    sample = table.T @ table / weeks
    sizes = np.sqrt(np.diag(sample))
    links = sample / np.outer(sizes, sizes)
    average = (links.sum() - count) / (count * (count - 1))
    target = average * np.outer(sizes, sizes)
    np.fill_diagonal(target, np.diag(sample))
    squares = table**2
    pi = squares.T @ squares / weeks - sample**2
    theta = (table**3).T @ table / weeks - np.diag(sample)[:, None] * sample
    np.fill_diagonal(theta, 0)
    rho = np.diag(pi).sum() + average * (np.outer(1 / sizes, sizes) * theta).sum()
    gamma = ((target - sample) ** 2).sum()
    shrink = max(0.0, min(1.0, (pi.sum() - rho) / gamma / weeks))
    return shrink * target + (1 - shrink) * sample


@pytest.mark.parametrize("seed", range(5))
def test_common_moves_match_the_published_formula(seed: int) -> None:
    noise = random.Random(seed)  # noqa: S311
    market = [noise.gauss(0, 0.02) for _ in range(66)]
    returns = [
        [noise.uniform(0.3, 1.6) * step + noise.gauss(0, 0.01 * n) for step in market]
        for n in range(1, 7)
    ]
    expected = _reference_covariance(returns)
    found = np.array(_steady_covariance(returns))
    assert found == pytest.approx(expected, rel=1e-9)
    # Une matrice qui donnerait un risque négatif à un portefeuille n'aurait aucun sens.
    assert np.linalg.eigvalsh(found).min() > 0


# ─── Face à un fonds Monde ────────────────────────────────────────────────────


def test_a_world_fund_moves_like_itself() -> None:
    risk = _risk({WORLD: 1.0}, {})
    assert (risk.beta, risk.world_share) == (pytest.approx(1), pytest.approx(1))
    # Un seul pari, mais un panier du monde entier : le voyant ne ment pas.
    assert (risk.bets, risk.diversification) == (1, Light.GREEN)
    assert (risk.concentration, risk.movement) == (Light.GREEN, Light.GREEN)


def test_half_a_world_fund_moves_half_as_much() -> None:
    risk = _risk({WORLD: 0.5, LVMH: 0.5}, {LVMH: closes(wave(2))})
    assert (risk.beta, risk.world_share) == (pytest.approx(0.5), pytest.approx(0.5))


@pytest.mark.parametrize(
    ("size", "expected"), [(0.011, Light.GREEN), (0.015, Light.AMBER), (0.016, Light.RED)]
)
def test_the_movement_light_follows_its_written_limits(size: float, expected: Light) -> None:
    risk = _risk({APPLE: 1.0}, {APPLE: closes(wave(1, size))})
    assert risk.beta == pytest.approx(size / 0.01)
    # Les limites écrites à l'écran sont à 1,1 et 1,5 ; un calcul ne tombe jamais pile dessus.
    nudged = _risk({APPLE: 1.0}, {APPLE: closes(wave(1, size - 1e-9))})
    assert nudged.movement is expected


def test_a_single_sector_fund_is_not_called_as_wide_as_the_world() -> None:
    prices = price_book({WORLD: closes(wave(1)), SP500: closes(wave(2))})
    review = review_holdings([fund(SP500, SP500_NAME)], prices, rate_book(), Currency.EURO, None)
    assert review.risk is not None
    assert review.risk.diversification is Light.AMBER


# ─── Les mauvaises périodes ───────────────────────────────────────────────────


def test_a_bad_week_is_the_one_in_twenty() -> None:
    # 64 semaines : quatre ont perdu 8, 6, 4 et 2 %, les autres ont gagné 0,1 %.
    steps = [0.001] * FULL_YEAR
    steps[5], steps[20], steps[33], steps[50] = -0.08, -0.06, -0.04, -0.02
    risk = _risk({LVMH: 1.0}, {LVMH: closes(steps)})
    assert risk.bad_week == pytest.approx(0.02)
    assert risk.awful_week == pytest.approx(0.05)


def test_a_portfolio_that_never_lost_has_no_bad_week() -> None:
    risk = _risk({LVMH: 1.0}, {LVMH: closes([0.001, 0.002] * 32)})
    assert (risk.bad_week, risk.awful_week, risk.fall) == (0, 0, None)


def test_the_worst_fall_goes_from_the_highest_to_the_lowest() -> None:
    known = [100.0] * 50 + [120, 110, 90, 100, 125, 119, *[126.0] * 9]
    risk = _risk({LVMH: 1.0}, {LVMH: known})
    fall = risk.fall
    assert fall is not None
    assert fall.share == pytest.approx(0.25)
    weeks = price_book({LVMH: known}).weeks
    assert (fall.start, fall.end, fall.recovered_on) == (weeks[50], weeks[52], weeks[54])


def test_a_fall_that_lasts_is_not_called_over() -> None:
    fall = _risk({LVMH: 1.0}, {LVMH: [100.0] * 60 + [80.0, 85.0, 90.0]}).fall
    assert fall is not None
    assert (fall.share, fall.recovered_on) == (pytest.approx(0.2), None)


def test_the_reward_is_the_sharpe_ratio_and_its_margin() -> None:
    steps = [0.004 + step for step in wave(2, 0.02)]
    reward = _risk({LVMH: 1.0}, {LVMH: closes(steps)}, risk_free=0.026).reward
    assert reward is not None
    weekly = (0.004 - 0.026 / 52) / statistics.stdev(steps)
    margin = 1.96 * math.sqrt((1 + weekly**2 / 2) / 64)
    assert reward.value == pytest.approx(weekly * _YEAR)
    assert (reward.low, reward.high) == (
        pytest.approx((weekly - margin) * _YEAR),
        pytest.approx((weekly + margin) * _YEAR),
    )


def test_a_gap_is_clear_only_beyond_the_luck_of_both() -> None:
    """Deux titres sans lien : la marge de l'un ne suffit pas, l'autre a aussi sa part de hasard."""
    margin = 1.96 / math.sqrt(64)
    for gap, is_clear in ((1.2, False), (1.8, True)):
        # Le fonds Monde ne rapporte rien ; ce titre, `gap` fois la marge d'un seul ratio.
        steps = [step + gap * margin * 0.02 for step in wave(2, 0.02)]
        prices = {WORLD: closes(wave(1)), LVMH: closes(steps)}
        reward = _risk({LVMH: 1.0}, prices, risk_free=0.0).reward
        assert reward is not None and not reward.low <= reward.world <= reward.high
        assert reward.is_clear is is_clear
    same = _risk({WORLD: 1.0}, {WORLD: closes(wave(1))}, risk_free=0.0).reward
    assert same is not None and not same.is_clear


def test_the_bad_weeks_are_counted() -> None:
    assert _risk({WORLD: 1.0}, {}).bad_weeks == math.ceil(0.05 * 64)


def test_without_a_risk_free_rate_there_is_no_reward() -> None:
    assert _risk({WORLD: 1.0}, {}).reward is None


# ─── Ce qui ne peut pas être mesuré ───────────────────────────────────────────


def test_less_than_a_year_is_not_enough() -> None:
    assert _review({WORLD: 1.0}, {WORLD: closes(wave(1)[:51])}).risk is None
    known = _risk({WORLD: 1.0}, {WORLD: closes(wave(1)[:52])})
    assert (known.weeks, known.until) == (52, UNTIL)


def test_a_young_share_is_left_out_and_named() -> None:
    risk = _risk({WORLD: 0.6, APPLE: 0.4}, {APPLE: closes(wave(2)[:20])})
    assert (risk.covered, risk.left_out) == (pytest.approx(0.6), (APPLE,))
    assert [line.weight for line in risk.lines] == [1]


def test_measuring_less_than_half_the_money_says_nothing() -> None:
    review = _review({WORLD: 0.4, APPLE: 0.6}, {APPLE: closes(wave(2)[:20])})
    assert review.risk is None
    # Ce qui ne demande pas d'historique reste montré.
    assert [shock.kind for shock in review.shocks] == [ShockKind.CURRENCY, ShockKind.LINE]


def test_two_weeks_without_a_trade_are_bridged_but_not_three() -> None:
    known: list[float | None] = list(closes(wave(2)))
    quiet, silent = known.copy(), known.copy()
    quiet[30:32] = [None] * 2
    silent[5:8] = [None] * 3
    risk = _risk({LVMH: 0.5, APPLE: 0.5}, {LVMH: quiet, APPLE: silent})
    # Après trois semaines de silence, la mesure repart du cours suivant.
    assert (risk.left_out, risk.weeks) == ((), 64 - 8)


def test_a_week_that_is_not_over_is_not_measured() -> None:
    prices = price_book({WORLD: closes(wave(1))}, until=UNTIL - timedelta(days=2))
    risk = review_holdings([fund()], prices, rate_book(), Currency.EURO, None).risk
    assert risk is not None
    assert (risk.until, risk.weeks) == (UNTIL - timedelta(weeks=1), 63)


def test_a_missing_world_fund_leaves_the_value_without_a_risk() -> None:
    prices = price_book({LVMH: closes(wave(2))})
    review = review_holdings([purchase(LVMH)], prices, rate_book(), Currency.EURO, None)
    assert review.risk is None
    assert review.valuation.value > 0


def test_a_price_that_never_moves_does_not_break_anything() -> None:
    risk = _risk({LVMH: 1.0}, {LVMH: [100.0] * 65}, risk_free=0.02)
    assert (risk.volatility, risk.beta, risk.world_share, risk.reward) == (0, 0, 0, None)
    assert (risk.bets, risk.lines[0].share) == (1, 1)


# ─── La devise ────────────────────────────────────────────────────────────────


def test_the_same_portfolio_has_another_risk_in_another_currency() -> None:
    """Un cours immobile en euros bouge en dollars avec le taux de change."""
    first = UNTIL - timedelta(weeks=64)

    def dollar(day: date) -> float:
        return 1.0 + 0.02 * (((day - first).days // 7) % 2)

    rates = rate_book(USD=dollar)
    series = {LVMH: [100.0] * 65}
    in_euros = _risk({LVMH: 1.0}, series, rates)
    in_dollars = _risk({LVMH: 1.0}, series, rates, Currency.DOLLAR)
    assert in_euros.volatility == 0
    assert in_dollars.volatility == pytest.approx(0.0198 * _YEAR, rel=0.02)


# ─── Et si, demain… ───────────────────────────────────────────────────────────


def test_imagined_bad_news_is_a_simple_multiplication() -> None:
    series = {SP500: closes(wave(1)), LVMH: closes(wave(2)), APPLE: closes(wave(3))}
    prices = price_book({WORLD: closes(wave(1)), **series})
    value = {isin: prices.histories[isin].price for isin in series}
    bought = [
        fund(SP500, SP500_NAME, quantity=500 / value[SP500]),
        purchase(LVMH, 300 / value[LVMH], name="LVMH"),
        purchase(APPLE, 200 / value[APPLE]),
    ]
    review = review_holdings(bought, prices, rate_book(), Currency.EURO, None)
    world, dollar, company = review.shocks
    # La moitié suit le monde : une chute de 20 % en coûte 10 % de 1 000 €.
    assert (world.kind, world.loss) == (ShockKind.WORLD, pytest.approx(100))
    # 700 € dépendent du dollar, dont l'ETF américain acheté en euros.
    assert (dollar.about, dollar.loss) == ("USD", pytest.approx(70))
    # La plus grosse société, jamais un fonds.
    assert (company.about, company.loss) == ("LVMH", pytest.approx(90))


def test_a_portfolio_in_its_own_currency_has_no_exchange_shock() -> None:
    review = _review({LVMH: 1.0}, {LVMH: closes(wave(2))})
    assert ShockKind.CURRENCY not in {shock.kind for shock in review.shocks}
    seen_in_dollars = _review({LVMH: 1.0}, {LVMH: closes(wave(2))}, currency=Currency.DOLLAR)
    assert [s.about for s in seen_in_dollars.shocks if s.kind is ShockKind.CURRENCY] == ["EUR"]


def test_a_broken_price_history_measures_only_what_follows() -> None:
    prices = price_book({WORLD: closes(wave(1)), LVMH: closes(wave(2))})
    known = prices.histories[LVMH]
    cut = replace(known, closes=(*[None] * 10, *known.closes[10:]), broken_on=prices.weeks[10])
    prices = replace(prices, histories={**prices.histories, LVMH: cut})
    risk = review_holdings([purchase(LVMH)], prices, rate_book(), Currency.EURO, None).risk
    assert risk is not None
    assert (risk.since, risk.weeks) == (prices.weeks[10], 54)
