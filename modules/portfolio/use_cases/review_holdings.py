"""Rassemble tout ce qu'Iris dit d'un portefeuille, mauvaises nouvelles imaginées comprises."""

from __future__ import annotations

from collections.abc import Collection, Iterator, Sequence

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.fund_contents import ContentsBook
from modules.portfolio.entities.holding import Purchase, Valuation
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.entities.risk import Review, Risk, Shock, ShockKind
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.use_cases.follow_value import WeeklyValues, follow_value
from modules.portfolio.use_cases.look_inside import find_ownership
from modules.portfolio.use_cases.measure_risk import measure_risk
from modules.portfolio.use_cases.value_holdings import value_holdings

# Des baisses déjà vues : la bourse mondiale en 2022, le dollar en 2017 et en 2025, une société à
# l'annonce de mauvais résultats.
_WORLD_FALL, _CURRENCY_FALL, _LINE_FALL = 0.2, 0.1, 0.3


def review_holdings(
    purchases: Sequence[Purchase],
    prices: HistoryBook,
    rates: RateBook,
    currency: Currency,
    risk_free: float | None,
    contents: ContentsBook | None = None,
    hidden_hedges: Collection[str] = (),
) -> Review:
    """Chiffre un portefeuille, son risque, et ce que lui coûteraient de mauvaises nouvelles.

    Args:
        purchases: Tous les achats.
        prices: Cours de chaque semaine, en euros.
        rates: Taux de change.
        currency: Devise voulue.
        risk_free: Ce que rapporte l'argent sans risque dans cette devise, `None` si inconnu.
        contents: Ce que contiennent les grands indices, `None` si ce n'est pas arrivé.
        hidden_hedges: Codes des fonds protégés contre les monnaies sans que leur nom le dise.
    """
    valuation = value_holdings(purchases, prices, rates, currency, contents, hidden_hedges)
    risk = measure_risk(valuation, prices, rates, risk_free)
    ownership = find_ownership(valuation.lines, contents)
    weekly = WeeklyValues(prices, rates, currency)
    return Review(
        valuation,
        risk,
        tuple(_shocks(valuation, risk)),
        ownership,
        follow_value(purchases, prices, rates, currency, weekly),
        {line.isin: trail for line in valuation.lines if (trail := weekly.last_year(line.isin))},
    )


def _shocks(valuation: Valuation, risk: Risk | None) -> Iterator[Shock]:
    if risk is not None and risk.beta > 0:
        loss = valuation.value * risk.covered * risk.beta * _WORLD_FALL
        yield Shock(ShockKind.WORLD, _WORLD_FALL, "", loss)
    foreign = next(
        (part for part in valuation.currencies if part.code not in ("", valuation.currency)), None
    )
    if foreign is not None:
        loss = valuation.value * foreign.share * _CURRENCY_FALL
        yield Shock(ShockKind.CURRENCY, _CURRENCY_FALL, foreign.code, loss)
    company = next(
        (line for line in valuation.lines if line.value and line.kind is not SecurityKind.FUND),
        None,
    )
    if company is not None and company.value is not None:
        yield Shock(ShockKind.LINE, _LINE_FALL, company.name, company.value * _LINE_FALL)
