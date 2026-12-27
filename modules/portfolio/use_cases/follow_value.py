"""Rejoue la valeur d'un portefeuille semaine après semaine, à côté du même argent ailleurs."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from datetime import date

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.holding import Purchase, ValuePath
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.use_cases.measure_risk import weekly_values
from modules.portfolio.use_cases.track_ideas import WORLD_FUND
from modules.portfolio.use_cases.value_holdings import comparable_purchases

# En moins d'un mois, une courbe ne montre que du bruit.
_FEWEST_POINTS = 4
_WEEKS_A_YEAR = 52


class WeeklyValues:
    """Valeur d'un titre chaque semaine dans une devise, celle en cours comprise."""

    def __init__(self, prices: HistoryBook, rates: RateBook, currency: Currency) -> None:
        """Prépare le taux de change de chaque semaine.

        Args:
            prices: Cours de chaque semaine, en euros.
            rates: Taux de change.
            currency: Devise voulue.
        """
        self._prices = prices
        self.days: tuple[date, ...] = tuple(min(week, prices.until) for week in prices.weeks)
        self._changes = [rates.change(Currency.EURO, currency, day) for day in self.days]
        self._known: dict[str, tuple[int, tuple[float, ...]]] = {}

    def of(self, isin: str) -> tuple[int, tuple[float, ...]]:
        """Rang de la première semaine connue sans trou jusqu'à aujourd'hui, et les valeurs.

        Args:
            isin: Code du titre.
        """
        if isin not in self._known:
            history = self._prices.histories.get(isin)
            nothing: tuple[int, tuple[float, ...]] = (len(self.days), ())
            self._known[isin] = weekly_values(history, self._changes) if history else nothing
        return self._known[isin]

    def last_year(self, isin: str) -> tuple[float, ...]:
        """Ses valeurs depuis un an, vides s'il y en a trop peu pour une courbe.

        Args:
            isin: Code du titre.
        """
        _start, values = self.of(isin)
        return values[-_WEEKS_A_YEAR - 1 :] if len(values) >= _FEWEST_POINTS else ()


def follow_value(
    purchases: Sequence[Purchase],
    prices: HistoryBook,
    rates: RateBook,
    currency: Currency,
    weekly: WeeklyValues,
) -> ValuePath | None:
    """Rejoue les achats comparés au fonds Monde (voir `WorldComparison`), chacun à partir du sien.

    Args:
        purchases: Tous les achats.
        prices: Cours de chaque semaine, en euros.
        rates: Taux de change.
        currency: Devise voulue.
        weekly: Valeur de chaque titre dans cette devise.

    Returns:
        `None` si l'histoire commune est trop courte pour une courbe.
    """
    compared = comparable_purchases(purchases, prices, rates, currency)
    if not compared:
        return None
    world_start, world = weekly.of(WORLD_FUND)
    # Un achat fait après la dernière séance entre au dernier point : il compte dans la valeur.
    today = len(weekly.days) - 1
    ranks = [min(bisect_left(weekly.days, bought.day), today) for bought in compared]
    first = max(min(ranks), world_start)
    for bought, rank in zip(compared, ranks, strict=True):
        start, _values = weekly.of(bought.purchase.isin)
        # Un cours manque après l'achat : la courbe commence là où tout est connu.
        first = max(first, start if start > rank else first)
    count = len(weekly.days) - first
    if count < _FEWEST_POINTS:
        return None
    paid, own, others = [0.0] * count, [0.0] * count, [0.0] * count
    for bought, rank in zip(compared, ranks, strict=True):
        start, values = weekly.of(bought.purchase.isin)
        for index in range(max(first, rank), len(weekly.days)):
            paid[index - first] += bought.paid
            own[index - first] += bought.purchase.quantity * values[index - start]
            others[index - first] += bought.world_units * world[index - world_start]
    return ValuePath(weekly.days[first:], tuple(paid), tuple(own), tuple(others))
