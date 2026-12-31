"""Mesure les signaux de `hypotheses.py` avec ce qui était connu un jour passé.

Les montants viennent des calculs de l'application, pas d'une copie. Un signal qui ne se calcule pas
est absent : jamais zéro, jamais une estimation.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal

from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.corporate_action import PriceJump
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.daily_price import PriceKind
from modules.portfolio.entities.metric import Average
from modules.portfolio.entities.quote import Quote
from modules.portfolio.entities.statement import (
    Amount,
    Measure,
    Quantity,
    Statement,
    StatementHistory,
)
from modules.portfolio.use_cases.calculate_metrics import year_before, yearly_growth
from modules.portfolio.use_cases.derive_amounts import find_amount
from modules.portfolio.use_cases.follow_prices import measure_decline, measure_gain
from modules.portfolio.use_cases.value_statement import value_statement
from scripts.check_ideas.declarations import Declared
from scripts.check_ideas.hypotheses import Signal

HIGH_WINDOW = timedelta(days=365)
# Au-delà, c'est un regroupement d'actions, pas un rachat : le tri actuel a la même limite.
_MOST_FEWER_SHARES = -0.20
# De la plus exacte à la moins exacte : la dette à plus d'un an, sinon toute la dette longue.
_LONG_DEBT = (Figure.NONCURRENT_DEBT, Figure.LONG_TERM_DEBT)
_RECENT_RESULTS = timedelta(days=183)
_RECENT_PURCHASE = timedelta(days=31)
# De deux séances avant l'annonce à celle du lendemain.
_BEFORE, _AFTER = 2, 1


def measure_signals(
    history: StatementHistory,
    prices: Mapping[date, float],
    jumps: Sequence[PriceJump],
    day: date,
) -> dict[Signal, float]:
    """Mesure tout ce que disent les comptes et les cours connus ce jour-là.

    Args:
        history: Comptes de la société, avec au moins un trimestre.
        prices: Ses cours bruts de l'année écoulée, par jour, dans l'ordre.
        jumps: Sauts de prix de cette année, expliqués avec ce qui était déclaré ce jour-là.
        day: Le jour.

    Returns:
        Les signaux connus.
    """
    quarters = history.quarters
    found = {
        Signal.NEAR_HIGH: _near_high(prices, jumps),
        Signal.SALES_GROWTH: _growth(Figure.REVENUE, quarters),
        Signal.ASSETS_GROWTH: _growth(Figure.ASSETS, quarters),
        Signal.NEW_SHARES: _new_shares(quarters),
        Signal.PIOTROSKI: _piotroski(quarters),
    }
    # Douze mois arrêtés un trimestre plus tôt ne vont pas avec les autres chiffres.
    year = next((year for year in history.trailing_years if year.end == quarters[0].end), None)
    if year is not None:
        found |= {
            Signal.CASH_YIELD: _cash_yield(year, history, prices, jumps, day),
            Signal.GROSS_PROFIT: _ratio(year, Figure.GROSS_PROFIT, year, Figure.ASSETS),
            Signal.ACCRUALS: _ratio(year, Measure.ACCRUALS, year, Average(Figure.ASSETS)),
        }
    return {signal: value for signal, value in found.items() if value is not None}


def measure_declared(
    declared: Declared,
    prices: Mapping[date, float],
    jumps: Sequence[PriceJump],
    market: Mapping[date, float | None],
    day: date,
) -> dict[Signal, float]:
    """Mesure les deux signaux qui viennent de déclarations datées.

    Args:
        declared: Jours de dépôt de la société, y compris ceux d'après : ils ne sont pas lus.
        prices: Ses cours bruts de l'année écoulée, par jour.
        jumps: Sauts de prix de cette année.
        fund: Cours du fonds S&P 500, par jour, dans l'ordre. Ses jours servent de calendrier.
        day: Le jour.

    Returns:
        Les signaux connus. L'achat d'un dirigeant l'est toujours : sans déclaration, c'est non.
    """
    bought = any(day - _RECENT_PURCHASE < filed <= day for filed in declared.purchases)
    found = {Signal.INSIDER_PURCHASE: float(bought)}
    reaction = _reaction(declared.results, prices, jumps, market, day)
    return found if reaction is None else found | {Signal.RESULTS_REACTION: reaction}


def _reaction(
    results: Sequence[date],
    prices: Mapping[date, float],
    jumps: Sequence[PriceJump],
    market: Mapping[date, float | None],
    day: date,
) -> float | None:
    """Réaction à la dernière annonce dont le lendemain est passé, `None` sans tous les cours.

    Un cours voisin ne remplace pas celui qui manque : la réaction serait à moitié dedans.
    """
    sessions = list(market)
    for filed in reversed(results[: bisect_right(results, day)]):
        if day - filed >= _RECENT_RESULTS:
            return None
        said = bisect_left(sessions, filed)
        if said < _BEFORE or said + _AFTER >= len(sessions) or sessions[said + _AFTER] > day:
            continue
        start, end = sessions[said - _BEFORE], sessions[said + _AFTER]
        before, after = market[start], market[end]
        if start not in prices or end not in prices or before is None or after is None:
            return None
        gain = measure_gain(prices, jumps, start, end)
        if gain is None or gain.is_worst_case:
            return None
        return gain.value - (after / before - 1)
    return None


def _near_high(prices: Mapping[date, float], jumps: Sequence[PriceJump]) -> float | None:
    decline = measure_decline(prices, jumps, HIGH_WINDOW)
    return 1 + decline.fall if decline else None


def _growth(figure: Figure, quarters: Sequence[Statement]) -> float | None:
    growth = yearly_growth(figure, quarters[0], quarters)
    return None if growth is None else float(growth)


def _new_shares(quarters: Sequence[Statement]) -> float | None:
    """Actions créées en un an, d'après le trimestre d'avant si le dernier n'a pas de moyenne."""
    known = (yearly_growth(Figure.DILUTED_SHARES, quarter, quarters) for quarter in quarters[:2])
    created = next((float(growth) for growth in known if growth is not None), None)
    return None if created is None or created < _MOST_FEWER_SHARES else created


def _cash_yield(
    year: Statement,
    history: StatementHistory,
    prices: Mapping[date, float],
    jumps: Sequence[PriceJump],
    day: date,
) -> float | None:
    last = max(prices)
    price = Decimal(repr(prices[last]))
    quote = Quote(price, Currency.DOLLAR, last, PriceKind.SEC_REFERENCE, "sec", tuple(jumps))
    valued = value_statement(year, quote, day, None, history.trailing_years)
    return _ratio(year, Figure.OPERATING_CASH_FLOW, valued, Measure.MARKET_CAP)


def _ratio(
    first: Statement, top: Quantity, second: Statement, bottom: Quantity | Average
) -> float | None:
    above, below = find_amount(first, top), find_amount(second, bottom)
    if not isinstance(above, Amount) or not isinstance(below, Amount) or below.value <= 0:
        return None
    return float(above.value / below.value)


def _piotroski(quarters: Sequence[Statement]) -> float | None:
    """Score de 0 à 9 du dernier trimestre, `None` si une question n'a pas de réponse."""
    latest = quarters[0]
    before = year_before(latest, quarters)
    created = _new_shares(quarters)
    if before is None or latest.opening is None or before.opening is None or created is None:
        return None
    income, earlier_income, cash, turnover, earlier_turnover = (
        _ratio(quarter, figure, opening, Figure.ASSETS)
        for quarter, figure, opening in (
            (latest, Measure.TOTAL_INCOME, latest.opening),
            (before, Measure.TOTAL_INCOME, before.opening),
            (latest, Figure.OPERATING_CASH_FLOW, latest.opening),
            (latest, Figure.REVENUE, latest.opening),
            (before, Figure.REVENUE, before.opening),
        )
    )
    liquid, was_liquid = (
        _ratio(quarter, Figure.CURRENT_ASSETS, quarter, Figure.CURRENT_LIABILITIES)
        for quarter in (latest, before)
    )
    margin, earlier_margin = (
        _ratio(quarter, Figure.GROSS_PROFIT, quarter, Figure.REVENUE)
        for quarter in (latest, before)
    )
    if (
        income is None
        or earlier_income is None
        or cash is None
        or turnover is None
        or earlier_turnover is None
        or liquid is None
        or was_liquid is None
        or margin is None
        or earlier_margin is None
    ):
        return None
    points = (
        income > 0,
        cash > 0,
        income > earlier_income,
        cash > income,
        _owes_less(latest, before),
        liquid > was_liquid,
        created <= 0,
        margin > earlier_margin,
        turnover > earlier_turnover,
    )
    return float(sum(points))


def _owes_less(latest: Statement, before: Statement) -> bool:
    """Vrai si la dette longue pèse prouvablement moins qu'un an plus tôt dans l'actif."""
    for figure in _LONG_DEBT:
        now, then = (
            _ratio(quarter, figure, quarter, Average(Figure.ASSETS)) for quarter in (latest, before)
        )
        if now is not None and then is not None:
            return now < then
    return False
