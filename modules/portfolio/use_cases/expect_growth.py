"""Lit un prix à l'envers : ce que la société doit faire pour qu'il rapporte tant par an.

Un analyste devine la croissance, puis en tire un prix. Iris ne devine rien : elle part du prix, qui
est connu, et dit la croissance qu'il suppose. C'est à la personne de juger si elle est plausible.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace

from modules.portfolio.entities.business import FINANCIAL, BusinessType
from modules.portfolio.entities.comparison import PastComparison
from modules.portfolio.entities.metric import Metric
from modules.portfolio.entities.price_story import (
    USUAL_GAIN,
    Expectation,
    Hypothesis,
    Method,
    NoExpectation,
)

# Gains voulus : le premier est modeste pour des actions, le dernier exigeant.
WANTED = (0.07, USUAL_GAIN, 0.11)
GROWTH_YEARS = 10
# Ensuite, aucune société ne grandit durablement plus vite que l'économie, inflation comprise.
LATER_GROWTH = 0.02
_LEAST_NEEDED, _MOST_NEEDED = -0.3, 0.6
_HALVINGS = 50
# Une année est inhabituelle quand elle s'écarte de moitié de son habitude.
_UNUSUAL = 1.5
_ACTUAL_GROWTH = (("revenue_growth_5y", 5), ("revenue_growth_3y", 3), ("revenue_growth", 1))
# Durées, en années, des croissances que donne `Expectation.actual`.
GROWTH_SPANS = frozenset(years for _, years in _ACTUAL_GROWTH)


def expect_growth(
    metrics: Mapping[str, Metric], past: Iterable[PastComparison], business: BusinessType
) -> Expectation:
    """Ce que le prix d'une société suppose de la suite.

    Args:
        metrics: Ses indicateurs, par identifiant.
        past: Les mêmes, situés dans leur passé.
        business: Son métier.
    """
    if business in FINANCIAL:
        return _from_capital(metrics)
    found = _from_cash(metrics, business)
    unusual = _unusual(metrics, past) if found.method is Method.CASH else None
    return replace(found, is_cyclical=business is BusinessType.ENERGY, unusual=unusual)


def price_of_cash(growth: float, wanted: float) -> float:
    """Prix d'un euro d'argent libre par an, pour qui veut gagner `wanted` chaque année.

    Args:
        growth: Croissance annuelle de cet argent pendant `GROWTH_YEARS` ans.
        wanted: Gain voulu chaque année, au-dessus de `LATER_GROWTH`.
    """
    step = (1 + growth) / (1 + wanted)
    first_years = sum(step**year for year in range(1, GROWTH_YEARS + 1))
    later = step**GROWTH_YEARS * (1 + LATER_GROWTH) / (wanted - LATER_GROWTH)
    return first_years + later


def past_growth(metrics: Mapping[str, Metric]) -> tuple[float, int] | None:
    """Croissance annuelle des ventes, et sa durée en années : la plus longue connue.

    Args:
        metrics: Indicateurs de la société sur douze mois, par identifiant.
    """
    for name, years in _ACTUAL_GROWTH:
        if (known := metrics.get(name)) is not None and known.value is not None:
            return float(known.value), years
    return None


def _from_cash(metrics: Mapping[str, Metric], business: BusinessType) -> Expectation:
    if business is BusinessType.REAL_ESTATE:
        return Expectation(Method.CASH, reason=NoExpectation.PROPERTY)
    earned = metrics.get("free_cash_flow_yield")
    paid = metrics.get("price_to_earnings")
    if earned is not None and earned.value is not None:
        if earned.value <= 0:
            return Expectation(Method.CASH, reason=NoExpectation.SPENDS_MORE)
        method, price = Method.CASH, 1 / float(earned.value)
    elif paid is not None and paid.value is not None:
        method, price = Method.PROFIT, float(paid.value)
    else:
        return Expectation(Method.CASH, reason=NoExpectation.NOT_ENOUGH)
    cases = tuple(
        Hypothesis(wanted, needed)
        for wanted in WANTED
        if (needed := _needed_growth(price, wanted)) is not None
    )
    if len(cases) < len(WANTED):
        return Expectation(method, reason=NoExpectation.OUT_OF_RANGE)
    actual, years = past_growth(metrics) or (None, 1)
    return Expectation(method, cases, actual, years)


def _needed_growth(price: float, wanted: float) -> float | None:
    """Croissance qui donne ce prix, `None` si elle est hors de toute vraisemblance."""
    low, high = _LEAST_NEEDED, _MOST_NEEDED
    if not price_of_cash(low, wanted) <= price <= price_of_cash(high, wanted):
        return None
    for _ in range(_HALVINGS):
        middle = (low + high) / 2
        if price_of_cash(middle, wanted) < price:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def _from_capital(metrics: Mapping[str, Metric]) -> Expectation:
    """Une banque vaut son capital si elle gagne dessus juste ce que ses actionnaires veulent."""
    metric, earned = metrics.get("price_to_book"), metrics.get("return_on_equity")
    if metric is None or metric.value is None or metric.value <= 0:
        return Expectation(Method.CAPITAL, reason=NoExpectation.NOT_ENOUGH)
    price = float(metric.value)
    return Expectation(
        Method.CAPITAL,
        tuple(Hypothesis(w, price * (w - LATER_GROWTH) + LATER_GROWTH) for w in WANTED),
        float(earned.value) if earned is not None and earned.value is not None else None,
    )


def _unusual(metrics: Mapping[str, Metric], past: Iterable[PastComparison]) -> float | None:
    """Les douze mois dont part le calcul, et non le dernier exercice, face aux années d'avant."""
    now = metrics.get("free_cash_flow_margin")
    known = next((p for p in past if p.current.definition.id == "free_cash_flow_margin"), None)
    if now is None or now.value is None or known is None or known.distribution.median <= 0:
        return None
    times = float(now.value / known.distribution.median)
    return times if times >= _UNUSUAL or 0 < times <= 1 / _UNUSUAL else None
