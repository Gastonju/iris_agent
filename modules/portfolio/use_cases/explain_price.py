"""Pourquoi un cours a bougé : ses résultats, ou le prix que les acheteurs acceptent de payer.

Un cours est un multiple fois un bénéfice. Son mouvement est donc exactement celui des bénéfices,
fois celui du multiple. Quand les bénéfices n'ont pas suivi, ce sont les attentes qui ont changé :
aucun calcul ne dit si elles ont raison.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from modules.portfolio.entities.company_accounts import Figure
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.metric import Metric
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.price_story import Base, Cause, MultipleRange, PriceMove
from modules.portfolio.entities.quote import Quote
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.entities.statement import (
    Amount,
    Measure,
    Quantity,
    Statement,
    StatementHistory,
    StatementKind,
)
from modules.portfolio.use_cases.derive_amounts import find_amount
from modules.portfolio.use_cases.value_statement import choose_statement

_WEEKS_A_YEAR = 52
# En dessous, un trimestre de cours ne raconte rien.
_FEWEST_WEEKS = 13
# Baisse à partir de laquelle il faut une explication depuis le plus haut.
_BIG_FALL = 0.2
# Deux départs plus proches que cela racontent la même histoire.
_SAME_START = timedelta(weeks=8)
# En dessous, le mouvement est celui de semaines ordinaires.
_SMALL_MOVE = 0.05
# Une cause domine quand elle pèse deux fois plus que l'autre.
_DOMINATES = 2.0
# Une société publie en un ou deux mois, trois ou quatre en France. Au-delà, le fichier est en
# retard : ce délai ne dit rien de ses habitudes.
_LONGEST_WAIT = timedelta(days=125)
_USUAL_WAIT = timedelta(days=60)
_YEAR_DAYS = 365
# Un exercice de 52 ou 53 semaines ne finit pas toujours le même jour.
_SAME_DAY_MARGIN = 20
_CLOSE_DAYS = 7
# Au-delà, « à nombre d'actions égal » serait faux.
_STEADY_SHARES = 0.1

_BASES: tuple[tuple[Base, str, Quantity], ...] = (
    (Base.PROFIT, "price_to_earnings", Measure.COMMON_INCOME),
    (Base.SALES, "price_to_sales", Figure.REVENUE),
)


@dataclass(frozen=True)
class _Week:
    """Une semaine où cours et comptes sont connus ensemble."""

    day: date
    price: float
    result: float
    multiple: float


def explain_price(
    metrics: Mapping[str, Metric],
    history: StatementHistory,
    quote: Quote | None,
    isin: str,
    prices: HistoryBook,
    rates: RateBook,
    reader: Currency,
) -> tuple[tuple[PriceMove, ...], MultipleRange | None]:
    """Découpe le mouvement d'un an, et celui depuis le plus haut si la baisse est forte.

    Args:
        metrics: Indicateurs de la société, par identifiant.
        history: Ses relevés.
        quote: Cours qui a servi à ses indicateurs.
        isin: Code du titre.
        prices: Cours de chaque semaine, en euros.
        rates: Taux de change.
        reader: Devise de la personne.

    Returns:
        Les mouvements, et la place du prix d'aujourd'hui parmi ceux d'un an. Rien si les comptes ou
        les cours ne permettent pas de l'affirmer.
    """
    latest = choose_statement(history, quote.day) if quote is not None else None
    known = prices.histories.get(isin)
    if quote is None or latest is None or known is None or not prices.is_alive(isin):
        return (), None
    growth = share_growth(latest, history)
    if abs((known.day - quote.day).days) > _CLOSE_DAYS or (
        growth is not None and abs(growth) > _STEADY_SHARES
    ):
        return (), None
    for base, name, quantity in _BASES:
        metric, result = metrics.get(name), _amount(latest, quantity)
        price = _price(known.price, known.day, latest.currency, rates)
        if metric is None or metric.value is None or result is None or price is None:
            continue
        now = _Week(known.day, price, result, float(metric.value))
        weeks = list(_weeks(now, quantity, latest.currency, history, isin, prices, rates))
        if len(weeks) >= _FEWEST_WEEKS:
            return _moves(weeks, now, base, latest.currency, reader, rates), _range(
                weeks, now, base
            )
    return (), None


def share_growth(statement: Statement, history: StatementHistory) -> float | None:
    """Évolution du nombre d'actions en un an, `None` si elle n'est pas sûre.

    Les deux nombres doivent venir du même rapport : une division d'actions entre deux rapports
    passerait sinon pour une création.

    Args:
        statement: Douze derniers mois.
        history: Relevés de la société.
    """
    now = find_amount(statement, Figure.DILUTED_SHARES)
    for other in history.of_kind(statement.kind):
        before = find_amount(other, Figure.DILUTED_SHARES)
        if (
            abs((statement.end - other.end).days - 365) <= _CLOSE_DAYS
            and isinstance(now, Amount)
            and isinstance(before, Amount)
            and now.filing == before.filing
            and before.value > 0
        ):
            return float(now.value / before.value) - 1
    return None


def next_report(history: StatementHistory, today: date, *, is_sure: bool = False) -> date | None:
    """Jour vers lequel les prochains comptes devraient sortir, d'après le délai habituel.

    Un rapport annuel met environ un mois de plus à sortir qu'un rapport trimestriel : le délai qui
    compte est celui des derniers comptes de même sorte.

    Args:
        history: Relevés de la société.
        today: Jour du calcul.
        is_sure: Vrai pour ne rien répondre quand ce délai-là est inconnu, au lieu d'en prendre un
            autre.
    """
    known = max((*history.years, *history.quarters), key=lambda s: s.end, default=None)
    if known is None:
        return None
    quarters = [quarter.end for quarter in history.quarters[:2]]
    gap = quarters[0] - quarters[1] if len(quarters) > 1 else timedelta(_YEAR_DAYS)
    end = known.end + gap
    is_annual = closes_the_year(history, end)
    latest = history.years[0] if is_annual else known
    is_same_kind = bool(history.years) and closes_the_year(history, latest.end) == is_annual
    is_late = latest.filing.published - latest.end > _LONGEST_WAIT
    if is_sure and (is_late or not is_same_kind):
        return None
    expected = end + _wait(latest)
    return expected if expected > today else None


def _wait(statement: Statement) -> timedelta:
    """Délai entre la fin d'une période et la sortie de ses comptes."""
    seen = statement.filing.published - statement.end
    return seen if seen <= _LONGEST_WAIT else _USUAL_WAIT


def closes_the_year(history: StatementHistory, end: date) -> bool:
    """Vrai si une période qui finit ce jour-là finit aussi un exercice. Faux si aucun n'est connu.

    Args:
        history: Relevés de la société.
        end: Dernier jour de la période.
    """
    if not history.years:
        return False
    days = (end - history.years[0].end).days % _YEAR_DAYS
    return min(days, _YEAR_DAYS - days) <= _SAME_DAY_MARGIN


def _weeks(
    now: _Week,
    quantity: Quantity,
    currency: str,
    history: StatementHistory,
    isin: str,
    prices: HistoryBook,
    rates: RateBook,
) -> Iterator[_Week]:
    """Semaines finies de l'année, chacune avec les comptes qui étaient déjà sortis."""
    closes = prices.histories[isin].closes
    for index in range(max(0, prices.full_weeks - _WEEKS_A_YEAR - 1), prices.full_weeks):
        close, day = closes[index], prices.weeks[index]
        price = None if close is None else _price(close, day, currency, rates)
        known = None if price is None else known_statement(history, currency, day)
        if price is None or known is None:
            continue
        result = _amount(known, quantity)
        if result is not None:
            multiple = now.multiple * price / now.price * now.result / result
            yield _Week(day, price, result, multiple)


def known_statement(history: StatementHistory, currency: str, day: date) -> Statement | None:
    """Douze mois les plus récents que tout le monde pouvait déjà lire un jour passé.

    Args:
        history: Relevés de la société.
        currency: Devise voulue.
        day: Le jour.
    """
    known = [statement for out, statement in _publications(history, currency) if out <= day]
    return max(known, key=lambda s: (s.end, s.kind is StatementKind.YEAR), default=None)


def _publications(history: StatementHistory, currency: str) -> list[tuple[date, Statement]]:
    """Jour où chaque relevé est sorti pour la première fois.

    Un rapport reprend l'année d'avant : la date écrite est alors la sienne, un an trop tard.
    """
    found = []
    for statements in (history.years, history.trailing_years):
        for statement in statements:
            if statement.currency != currency:
                continue
            usual = statement.end + _wait(statements[0])
            found.append((min(statement.filing.published, usual), statement))
    return found


def _price(euros: float, day: date, currency: str, rates: RateBook) -> float | None:
    change = rates.change(Currency.EURO, currency, day)
    return None if change is None else euros * change


def _amount(statement: Statement, quantity: Quantity) -> float | None:
    """Montant strictement positif d'un relevé : un multiple d'une perte n'a pas de sens."""
    found = find_amount(statement, quantity)
    return float(found.value) if isinstance(found, Amount) and found.value > Decimal(0) else None


def _moves(
    weeks: list[_Week], now: _Week, base: Base, currency: str, reader: Currency, rates: RateBook
) -> tuple[PriceMove, ...]:
    peak = max(weeks, key=lambda week: week.price)
    starts = [(weeks[0], False)]
    if now.price / peak.price - 1 <= -_BIG_FALL:
        is_same = peak.day - weeks[0].day <= _SAME_START
        starts = [(peak, True)] if is_same else [(peak, True), *starts]
    return tuple(
        move
        for start, is_from_peak in starts
        if (move := _move(start, now, base, currency, reader, rates, is_from_peak)) is not None
    )


def _move(
    start: _Week,
    now: _Week,
    base: Base,
    currency: str,
    reader: Currency,
    rates: RateBook,
    is_from_peak: bool,
) -> PriceMove | None:
    before = rates.change(currency, reader, start.day)
    after = rates.change(currency, reader, now.day)
    if before is None or after is None:
        return None
    change, results = now.price / start.price - 1, now.result / start.result - 1
    return PriceMove(
        since=start.day,
        until=now.day,
        change=change,
        base=base,
        results_change=results,
        multiple_before=start.multiple,
        multiple_now=now.multiple,
        currency_change=after / before - 1,
        cause=_cause(change, results, now.multiple / start.multiple - 1),
        is_from_peak=is_from_peak,
    )


def _cause(change: float, results: float, multiple: float) -> Cause:
    if abs(change) < _SMALL_MOVE:
        return Cause.NONE
    direction = math.copysign(1.0, change)
    # Des logarithmes : eux s'ajoutent, alors que des pourcentages se multiplient.
    own, paid = (math.log1p(part) * direction for part in (results, multiple))
    if own > 0 and own >= _DOMINATES * paid:
        return Cause.RESULTS
    if paid > 0 and paid >= _DOMINATES * own:
        return Cause.MULTIPLE
    return Cause.BOTH


def _range(weeks: list[_Week], now: _Week, base: Base) -> MultipleRange:
    found = [week.multiple for week in weeks]
    return MultipleRange(
        base, min(found), statistics.median(found), max(found), now.multiple, len(found)
    )
