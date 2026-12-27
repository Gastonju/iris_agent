"""Calcule ce que vaut un portefeuille, ce qu'il a gagné, et de quelles monnaies il dépend.

Les cours sont en euros, l'achat peut être dans une autre devise, et le titre dépendre d'une
troisième. Chaque somme passe donc par le taux de change de son propre jour. Ce qui manque reste
inconnu : aucun prix, aucune date ni aucun taux n'est supposé.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.fund_contents import ContentsBook
from modules.portfolio.entities.holding import (
    Exposure,
    Line,
    LineGain,
    Purchase,
    Slice,
    Valuation,
    WorldComparison,
)
from modules.portfolio.entities.price_history import HistoryBook, PriceHistory, friday_of
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.use_cases.find_exposure import find_exposure
from modules.portfolio.use_cases.look_inside import currencies_of, look_inside, places_of
from modules.portfolio.use_cases.track_ideas import WORLD_FUND

_WEEK = timedelta(days=7)
# Un petit titre s'échange rarement : il ne doit pas cacher la semaine de tous les autres.
_ENOUGH_TRADED = 0.9


@dataclass(frozen=True)
class ComparedPurchase:
    """Un achat, et les parts d'un fonds Monde que la même somme aurait payées ce jour-là."""

    purchase: Purchase
    day: date
    paid: float
    world_units: float


def value_holdings(
    purchases: Sequence[Purchase],
    prices: HistoryBook,
    rates: RateBook,
    currency: Currency,
    contents: ContentsBook | None = None,
    hidden_hedges: Collection[str] = (),
) -> Valuation:
    """Chiffre chaque ligne, puis l'ensemble.

    Args:
        purchases: Tous les achats.
        prices: Cours de chaque semaine, en euros.
        rates: Taux de change.
        currency: Devise voulue.
        contents: Ce que contiennent les grands indices, `None` si ce n'est pas arrivé.
        hidden_hedges: Codes des fonds protégés contre les monnaies sans que leur nom le dise.
    """
    by_isin: defaultdict[str, list[Purchase]] = defaultdict(list)
    for purchase in purchases:
        by_isin[purchase.isin].append(purchase)
    lines = [
        _line(tuple(bought), _exposure(bought[-1], hidden_hedges), prices, rates, currency)
        for bought in by_isin.values()
    ]
    total = sum(line.value or 0.0 for line in lines)
    if total:
        lines = [
            line if line.value is None else replace(line, weight=line.value / total)
            for line in lines
        ]
    opened = [(line, look_inside(line.name, line.kind, contents)) for line in lines]
    counted = [line for line in lines if line.gain and line.gain.currency == currency]
    return Valuation(
        currency=currency,
        until=prices.until,
        lines=tuple(sorted(lines, key=lambda line: (-(line.value or 0.0), line.name))),
        value=total,
        cost=sum(line.cost or 0.0 for line in counted),
        gain=sum(line.gain.amount for line in counted if line.gain),
        world=_compare_with_world(purchases, prices, rates, currency),
        currencies=_slices((line.weight, currencies_of(line, inside)) for line, inside in opened),
        places=_slices((line.weight, places_of(line, inside)) for line, inside in opened),
        week_change=_whole_week(lines),
        week_start=prices.weeks[-2] if len(prices.weeks) > 1 else None,
    )


def _exposure(purchase: Purchase, hidden_hedges: Collection[str]) -> Exposure:
    """De quoi dépend ce titre, d'après son nom et ce que ses cours ont montré."""
    known = find_exposure(purchase.isin, purchase.name, purchase.kind)
    if purchase.isin not in hidden_hedges:
        return known
    # La monnaie d'arrivée n'est pas dite non plus : mieux vaut ne pas la deviner.
    return replace(known, currency=None, is_hedged=True)


def _line(
    purchases: tuple[Purchase, ...],
    exposure: Exposure,
    prices: HistoryBook,
    rates: RateBook,
    currency: Currency,
) -> Line:
    latest = purchases[-1]
    line = Line(
        isin=latest.isin,
        name=latest.name,
        kind=latest.kind,
        purchases=purchases,
        quantity=sum(purchase.quantity for purchase in purchases),
        exposure=exposure,
    )
    known = prices.histories.get(latest.isin)
    now = rates.change(Currency.EURO, currency, prices.until)
    if known is None or now is None or not prices.is_alive(latest.isin):
        return line
    value = line.quantity * known.price * now
    first_day = min((bought.day for bought in purchases if bought.day), default=None)
    return replace(
        line,
        value=value,
        price_day=known.day,
        cost=_paid(purchases, rates, currency),
        gain=_gain(line, known, prices.until, rates, currency),
        week_change=_week_change(known, prices, rates, currency),
        split_ratio=max(_missing_split(purchase, prices, rates) for purchase in purchases),
        broken_on=known.broken_on if _is_after(known.broken_on, first_day) else None,
    )


def _is_after(day: date | None, start: date | None) -> bool:
    return day is not None and (start is None or day > start)


def _paid(purchases: Iterable[Purchase], rates: RateBook, currency: str) -> float | None:
    """Somme payée, chaque achat au taux de son jour. `None` si l'un d'eux n'en a pas."""
    total = 0.0
    for purchase in purchases:
        paid = _paid_once(purchase, rates, currency)
        if paid is None:
            return None
        total += paid
    return total


def _paid_once(purchase: Purchase, rates: RateBook, currency: str) -> float | None:
    paid = purchase.quantity * purchase.price
    if purchase.currency == currency:
        return paid
    if purchase.day is None:
        return None
    change = rates.change(purchase.currency, currency, purchase.day)
    return None if change is None else paid * change


def _gain(
    line: Line, known: PriceHistory, until: date, rates: RateBook, currency: Currency
) -> LineGain | None:
    """Gain dans la devise choisie ou, si une date d'achat manque, dans celle qui a été payée."""
    paid_in = {purchase.currency for purchase in line.purchases}
    for wanted in (currency, *(paid_in if len(paid_in) == 1 else ())):
        cost = _paid(line.purchases, rates, wanted)
        change = rates.change(Currency.EURO, wanted, until)
        if not cost or change is None:
            continue
        amount = line.quantity * known.price * change - cost
        gain = LineGain(amount, amount / cost, wanted)
        from_price = _from_price(line, known, until, rates, wanted)
        if from_price is None:
            return gain
        return replace(gain, from_price=from_price, from_exchange=amount - from_price)
    return None


def _from_price(
    line: Line, known: PriceHistory, until: date, rates: RateBook, currency: str
) -> float | None:
    """Ce qu'aurait donné la ligne si le taux de change n'avait pas bougé depuis l'achat."""
    own = line.exposure.currency
    now = None if own is None else rates.change(Currency.EURO, own, until)
    if own is None or now is None:
        return None
    total = 0.0
    for purchase in line.purchases:
        cost, own_cost = (_paid_once(purchase, rates, code) for code in (currency, own))
        if cost is None or not own_cost:
            return None
        total += cost * (purchase.quantity * known.price * now / own_cost - 1)
    return total


def _week_change(
    known: PriceHistory, prices: HistoryBook, rates: RateBook, currency: Currency
) -> float | None:
    """Évolution depuis la fin de la semaine d'avant."""
    if len(prices.weeks) < 2 or friday_of(known.day) != prices.weeks[-1]:
        return None
    before = known.closes[-2]
    now, then = (
        rates.change(Currency.EURO, currency, day) for day in (prices.until, prices.weeks[-2])
    )
    if before is None or now is None or then is None:
        return None
    return known.price * now / (before * then) - 1


def _whole_week(lines: Iterable[Line]) -> float | None:
    """Évolution de l'ensemble cette semaine, sur les titres qui ont été échangés."""
    traded = [(line, line.week_change) for line in lines if line.week_change is not None]
    if sum(line.weight or 0.0 for line, _change in traded) < _ENOUGH_TRADED:
        return None
    now = sum(line.value or 0.0 for line, _change in traded)
    return now / sum((line.value or 0.0) / (1 + change) for line, change in traded) - 1


def _missing_split(purchase: Purchase, prices: HistoryBook, rates: RateBook) -> float:
    """Division d'actions que la quantité entrée ne compte sans doute pas, 1 s'il n'y en a pas."""
    known = prices.histories[purchase.isin]
    start, entered = purchase.day or purchase.entered_on, purchase.entered_on
    after = math.prod(split.ratio for split in known.splits if split.day > entered)
    before = math.prod(split.ratio for split in known.splits if start < split.day <= entered)
    if before == 1:
        return after
    # Le prix payé dit si la personne a entré les actions d'avant ou celles d'après.
    change = rates.change(purchase.currency, Currency.EURO, start)
    close = price_before(known, prices.weeks, start)
    if change is None or close is None or not purchase.price:
        return after * before
    gap = math.log(purchase.price * change / close)
    return after if abs(gap) < abs(gap - math.log(before)) else after * before


def _compare_with_world(
    purchases: Iterable[Purchase], prices: HistoryBook, rates: RateBook, currency: Currency
) -> WorldComparison | None:
    """Place les mêmes sommes, les mêmes jours, dans un fonds Monde."""
    compared = comparable_purchases(purchases, prices, rates, currency)
    now = rates.change(Currency.EURO, currency, prices.until)
    if not compared or now is None:
        return None
    world = prices.histories[WORLD_FUND].price
    return WorldComparison(
        cost=sum(bought.paid for bought in compared),
        value=sum(
            bought.purchase.quantity * prices.histories[bought.purchase.isin].price * now
            for bought in compared
        ),
        world_value=sum(bought.world_units * world * now for bought in compared),
        since=min(bought.day for bought in compared),
    )


def comparable_purchases(
    purchases: Iterable[Purchase], prices: HistoryBook, rates: RateBook, currency: Currency
) -> list[ComparedPurchase]:
    """Achats qu'un fonds Monde aurait pu remplacer : datés, et d'un jour aux cours connus.

    Args:
        purchases: Tous les achats.
        prices: Cours de chaque semaine, en euros.
        rates: Taux de change.
        currency: Devise des sommes payées.
    """
    world = prices.histories.get(WORLD_FUND)
    if world is None or not prices.is_alive(WORLD_FUND):
        return []
    compared = []
    for purchase in purchases:
        paid = _paid_once(purchase, rates, currency)
        if purchase.day is None or paid is None or not prices.is_alive(purchase.isin):
            continue
        start = price_before(world, prices.weeks, purchase.day)
        then = rates.change(Currency.EURO, currency, purchase.day)
        if start is None or then is None:
            continue
        compared.append(ComparedPurchase(purchase, purchase.day, paid, paid / (start * then)))
    return compared


def price_before(known: PriceHistory, weeks: Sequence[date], day: date) -> float | None:
    """Cours du dernier vendredi avant un jour, ou de ce jour-là.

    Args:
        known: Cours du titre.
        weeks: Vendredi de chaque semaine.
        day: Le jour.

    Returns:
        `None` s'il n'a pas été échangé cette semaine-là, ou si ce jour est trop ancien.
    """
    return next(
        (
            close
            for week, close in zip(reversed(weeks), reversed(known.closes), strict=True)
            if week <= day < week + _WEEK
        ),
        None,
    )


def _slices(lines: Iterable[tuple[float | None, Mapping[str, float]]]) -> tuple[Slice, ...]:
    """Regroupe les lignes qui ont une valeur, la plus grosse part en premier.

    Args:
        lines: Poids de chaque ligne, et la part de chaque code dans cette ligne.
    """
    shares: defaultdict[str, float] = defaultdict(float)
    for weight, parts in lines:
        if weight is not None:
            for code, share in parts.items():
                shares[code] += weight * share
    return tuple(
        Slice(code, share) for code, share in sorted(shares.items(), key=lambda item: -item[1])
    )
