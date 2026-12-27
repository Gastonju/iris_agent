"""Tire d'une suite de cours tout ce qu'elle dit d'un titre, face à un fonds Monde.

Le risque est celui d'un portefeuille qui ne contiendrait que ce titre : les mêmes règles servent
donc à une fiche et au portefeuille de la personne.
"""

from __future__ import annotations

from collections.abc import Mapping

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.fund_contents import ContentsBook
from modules.portfolio.entities.holding import Purchase
from modules.portfolio.entities.index_fund import IndexFundBook, IndexPrice
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.price_sheet import PriceSheet, Stretch
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.entities.risk import Risk
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.use_cases.find_index import INDEX_NAMES
from modules.portfolio.use_cases.look_inside import look_inside
from modules.portfolio.use_cases.measure_risk import (
    weekly_changes,
    weekly_steps,
    weekly_values,
    yearly_volatility,
)
from modules.portfolio.use_cases.review_holdings import review_holdings
from modules.portfolio.use_cases.track_ideas import WORLD_FUND

# Un mois, six mois, un an.
_STRETCHES = (4, 26, 52)


def read_prices(
    isin: str,
    name: str,
    kind: SecurityKind,
    prices: HistoryBook,
    rates: RateBook,
    currency: Currency,
    risk_free: float | None,
    contents: ContentsBook | None = None,
    funds: IndexFundBook | None = None,
) -> PriceSheet | None:
    """Prépare la fiche d'un titre.

    Args:
        isin: Son code.
        name: Son nom, d'où vient ce dont il dépend.
        kind: Sa nature.
        prices: Cours de chaque semaine, en euros.
        rates: Taux de change.
        currency: Devise voulue.
        risk_free: Ce que rapporte l'argent sans risque dans cette devise, `None` si inconnu.
        contents: Ce que contiennent les grands indices, `None` si ce n'est pas arrivé.
        funds: Les ETF comparés à ceux du même indice, `None` si ce n'est pas arrivé.

    Returns:
        `None` si Iris n'a pas de cours récent de ce titre, ou du fonds Monde.
    """
    alone = Purchase("", isin, name, kind, 1.0, 0.0, currency, None, prices.until)
    hedges = funds.hidden_hedges if funds else ()
    review = review_holdings([alone], prices, rates, currency, risk_free, hidden_hedges=hedges)
    (line,) = review.valuation.lines
    if line.value is None or line.price_day is None or not prices.is_alive(WORLD_FUND):
        return None
    changes = weekly_changes(prices, rates, currency)
    own_start, own = weekly_values(prices.histories[isin], changes)
    world_start, world = weekly_values(prices.histories[WORLD_FUND], changes)
    # Un an au plus, et seulement les semaines où les deux ont un cours.
    start = max(own_start, world_start, prices.full_weeks - _STRETCHES[-1] - 1)
    own_path, world_path = _path(own[start - own_start :]), _path(world[start - world_start :])
    risk, inside = review.risk, look_inside(name, kind, contents)
    known: Mapping[str, IndexPrice] = funds.prices if funds else {}
    index_prices = {INDEX_NAMES[code]: known[code] for code in known if code in INDEX_NAMES}
    priced_index = INDEX_NAMES.get(inside.index.contents, "") if inside else ""
    return PriceSheet(
        isin=isin,
        name=name,
        kind=kind,
        currency=currency,
        price=line.value,
        price_day=line.price_day,
        exposure=line.exposure,
        stretches=tuple(
            Stretch(weeks, _change(own, weeks), _change(world, weeks)) for weeks in _STRETCHES
        ),
        weeks=prices.weeks[start : prices.full_weeks],
        own_path=own_path,
        world_path=world_path,
        shake=None if risk is None else _shake(risk, world),
        risk=risk,
        broken_on=line.broken_on,
        is_world=isin == WORLD_FUND,
        inside=inside,
        index_price=index_prices.get(priced_index),
        priced_index=priced_index,
        other_multiples={
            index: price.earnings_multiple
            for index, price in index_prices.items()
            if index != priced_index
        },
        peers=funds.peers_of(isin) if funds else None,
    )


def _change(values: tuple[float, ...], weeks: int) -> float | None:
    return values[-1] / values[-1 - weeks] - 1 if len(values) > weeks else None


def _path(values: tuple[float, ...]) -> tuple[float, ...]:
    return tuple(value / values[0] - 1 for value in values)


def _shake(risk: Risk, world: tuple[float, ...]) -> float | None:
    usual = yearly_volatility(weekly_steps(world[-1 - risk.weeks :]))
    return risk.volatility / usual if usual else None
