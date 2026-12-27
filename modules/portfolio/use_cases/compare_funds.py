"""Compare les ETF qui promettent la même chose, d'après leurs cours d'une année.

Deux ETF du même indice contiennent la même chose : ce qui les sépare, ce sont surtout leurs frais.
Aucune source libre ne donne les frais de tous, mais un an de cours les montre. L'écart est mesuré
sur toutes les semaines et non entre deux jours : les cours viennent de bourses qui ne ferment pas
à la même heure, et un seul jour se tromperait de plus que tout un an de frais.

La même mesure trahit les ETF dont le nom cache quelque chose, comme une protection contre les
mouvements du dollar.
"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import replace

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.index_fund import IndexFund, Likeness
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.entities.security import Income, Security
from modules.portfolio.use_cases.find_exposure import find_exposure
from modules.portfolio.use_cases.find_index import find_index

_YEAR, _MONTH = 52, 4
_UNKNOWN_HEDGE = "?"
# Le milieu de trois ETF ne dit pas ce qui est normal.
_FEWEST = 4
# Entre l'ETF le moins cher et le plus cher d'un même grand indice, les frais ne font pas plus.
_MOST_FROM_FEES = 0.007
# Le calcul de l'erreur suppose des écarts sans surprise : jamais mieux qu'un dixième de pour cent.
_LEAST_MARGIN = 0.001
# Part des mouvements du dollar qu'un ETF doit rendre, et de façon régulière, pour les annuler. Sur
# de vrais cours : au moins 0,8 et 0,6 pour ceux dont le nom l'annonce, 0,6 et 0,2 pour les autres.
_HEDGE_LINK, _HEDGE_SHARE = 0.8, 0.5

_Path = tuple[float, ...]


def compare_funds(
    securities: Iterable[Security], prices: HistoryBook, rates: RateBook
) -> dict[str, IndexFund]:
    """Range les ETF par indice, et mesure ce qui les sépare.

    Args:
        securities: Titres échangés en Europe.
        prices: Cours de chaque semaine, en euros et sans les dividendes.
        rates: Taux de change.

    Returns:
        Les ETF dont l'indice est reconnu et qui s'échangent encore, par code.
    """
    groups: defaultdict[tuple[str, str], list[IndexFund]] = defaultdict(list)
    for security in securities:
        fund = _describe(security)
        if fund is not None and prices.is_alive(fund.isin):
            groups[fund.index, fund.hedge].append(fund)
    dollar = _dollar_path(prices, rates)
    return {
        fund.isin: fund
        for (_, hedge), funds in groups.items()
        for fund in _measure(funds, prices, () if hedge else dollar)
    }


def _describe(security: Security) -> IndexFund | None:
    index = find_index(security.name, security.kind)
    if index is None:
        return None
    exposure = find_exposure(security.isin, security.name, security.kind)
    return IndexFund(
        security.isin,
        security.name,
        index.name,
        (exposure.currency or _UNKNOWN_HEDGE) if exposure.is_hedged else "",
        security.income or Income.UNKNOWN,
        security.places,
    )


def _dollar_path(prices: HistoryBook, rates: RateBook) -> _Path:
    """Valeur d'un dollar en euros chaque vendredi de l'année finie, vide s'il en manque."""
    weeks = prices.weeks[: prices.full_weeks][-_YEAR - 1 :]
    values = [rates.change(Currency.DOLLAR, Currency.EURO, week) for week in weeks]
    known = [value for value in values if value]
    return tuple(map(math.log, known)) if len(known) == _YEAR + 1 else ()


def _measure(funds: Sequence[IndexFund], prices: HistoryBook, dollar: _Path) -> Iterable[IndexFund]:
    paths = {fund.isin: path for fund in funds if (path := _path(fund.isin, prices))}
    # Un ETF qui verse ses dividendes baisse d'autant : il ne dit rien de l'indice entier.
    keeping = [paths[f.isin] for f in funds if f.isin in paths and f.income is Income.KEPT]
    middle = _middle(keeping)
    # Une seconde fois, sans ceux qui se sont trop écartés.
    middle = _middle([p for p in keeping if abs(_slope(p, middle)[0]) <= _MOST_FROM_FEES])
    if not middle:
        return funds
    return [
        _judge(fund, paths[fund.isin], middle, dollar) if fund.isin in paths else fund
        for fund in funds
    ]


def _path(isin: str, prices: HistoryBook) -> _Path:
    """Logarithme du cours chaque vendredi de l'année finie, vide s'il en manque un."""
    closes = prices.histories[isin].closes[: prices.full_weeks][-_YEAR - 1 :]
    known = [close for close in closes if close]
    return tuple(map(math.log, known)) if len(known) == _YEAR + 1 else ()


def _middle(paths: Sequence[_Path]) -> _Path:
    """Évolution du milieu de ces ETF depuis le premier vendredi, vide s'ils sont trop peu."""
    if len(paths) < _FEWEST:
        return ()
    return tuple(
        statistics.median(path[week] - path[0] for path in paths) for week in range(_YEAR + 1)
    )


def _judge(fund: IndexFund, path: _Path, middle: _Path, dollar: _Path) -> IndexFund:
    if dollar and _cancels(path, middle, dollar):
        return replace(fund, likeness=Likeness.HEDGED)
    if fund.income is not Income.KEPT:
        return fund
    slope, margin = _slope(path, middle)
    is_apart = abs(slope) - margin > _MOST_FROM_FEES
    return replace(
        fund,
        likeness=Likeness.APART if is_apart else Likeness.ALIKE,
        gap=round(math.expm1(slope), 4),
        margin=round(max(margin, _LEAST_MARGIN), 4),
    )


def _slope(path: _Path, middle: _Path) -> tuple[float, float]:
    """Écart pris chaque année sur le milieu, et l'erreur possible, par la droite la plus proche."""
    if not middle:
        return 0.0, 0.0
    gaps = [own - usual for own, usual in zip(path, middle, strict=True)]
    times = [week / _YEAR for week in range(len(gaps))]
    slope, start = statistics.linear_regression(times, gaps)
    left = [gap - start - slope * time for time, gap in zip(times, gaps, strict=True)]
    noise = math.sqrt(sum(one * one for one in left) / (len(left) - 2))
    spread = math.sqrt(sum((time - 0.5) ** 2 for time in times))
    return slope, 2 * noise / spread * _persistence(left)


def _persistence(left: Sequence[float]) -> float:
    """De combien l'erreur grandit quand un écart d'une semaine dure encore la suivante."""
    size = sum(one * one for one in left)
    if not size:
        return 1.0
    echo = sum(one * other for one, other in zip(left, left[1:], strict=False)) / size
    echo = min(max(echo, 0.0), 0.9)
    return math.sqrt((1 + echo) / (1 - echo))


def _cancels(path: _Path, middle: _Path, dollar: _Path) -> bool:
    """Vrai si l'écart avec les autres rend, mois après mois, ce que le dollar a pris ou donné."""
    gaps = [own - usual for own, usual in zip(path, middle, strict=True)]
    steps, moves = _monthly(gaps), _monthly(dollar)
    if min(statistics.pstdev(steps), statistics.pstdev(moves)) == 0:
        return False
    link = statistics.correlation(moves, steps)
    share = statistics.linear_regression(moves, steps).slope
    return link <= -_HEDGE_LINK and share <= -_HEDGE_SHARE


def _monthly(values: Sequence[float]) -> list[float]:
    return [after - before for before, after in zip(values, values[_MONTH:], strict=False)]
