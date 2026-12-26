"""Mesure les tendances, une fois par nuit : matières premières, secteurs, pays, devises.

Les cours de l'année sont relus chaque nuit et aucun n'est publié : seules le sont leurs évolutions
et la force des liens entre eux.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from modules.portfolio.adapters.published_trends import write_trends
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.trend import TrendBook
from modules.portfolio.use_cases.measure_trends import (
    HISTORY,
    Followed,
    follow_topics,
    measure_trends,
)
from modules.portfolio.use_cases.track_ideas import WORLD_FUND
from modules.portfolio.use_cases.trend_recipes import RECIPES
from scripts.market_data.datasets import TRENDS
from scripts.market_data.publish import write_json
from scripts.market_data.run_report import SourceReport
from scripts.market_data.sparcero_prices import download_prices

# L'année est comptée depuis le dernier cours, pas depuis aujourd'hui.
_MARGIN = timedelta(days=10)
# Produits suivis, sans le fonds qui sert de comparaison.
PRODUCTS = tuple(isin for recipe in RECIPES.values() for isin in recipe.products)
# Il manque toujours la devise de la liste. Nettement plus, et une source a sans doute changé.
_MOST_ABSENT = 10


@dataclass(frozen=True)
class MeasuredTrends:
    """Ce que la nuit a mesuré, dans chaque devise."""

    books: Mapping[Currency, TrendBook]
    followed: Mapping[Currency, Followed]


def prepare_trends(
    key: str,
    directory: Path,
    today: date,
    report: SourceReport,
    rates: Mapping[date, Mapping[str, float]],
    fees: Mapping[str, float],
) -> MeasuredTrends:
    """Mesure chaque sujet en euros puis en dollars, et écrit le fichier des tendances.

    Args:
        key: Clé du compte Sparcero.
        directory: Où écrire.
        today: Jour en cours.
        report: Compte rendu à remplir.
        rates: Unités de chaque devise pour un euro, par jour. L'euro y est, à 1.
        fees: Frais annuels connus, par code ISIN. Vide si leur source a manqué.

    Returns:
        Les mesures, et les prix qui les ont données.

    Raises:
        DownloadError: Sparcero ne répond pas ou refuse la clé.
        ValueError: Trop de cours manquent : les tendances de la veille restent en ligne.
    """
    since = today - HISTORY - _MARGIN
    prices: dict[str, dict[date, float]] = defaultdict(dict)
    for price in download_prices(key, (WORLD_FUND, *PRODUCTS), since, today, report):
        prices[price.isin][price.day] = price.close
    books = {currency: measure_trends(prices, rates, fees, currency) for currency in Currency}
    for currency, book in books.items():
        absent = RECIPES.keys() - {trend.topic for trend in book.trends}
        measures: dict[str, int | float | str] = {
            f"{currency}_topics": len(book.trends),
            f"{currency}_absent": " ".join(sorted(absent)),
            f"{currency}_links": sum(len(trend.links) for trend in book.trends),
        }
        report.measure(**measures)
        if len(absent) > _MOST_ABSENT:
            raise ValueError(f"{len(absent)} sujets sans mesure en {currency}")
    write_json(directory / TRENDS.file_name(), write_trends(books))
    return MeasuredTrends(books, {c: follow_topics(prices, rates, c) for c in Currency})
