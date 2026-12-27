"""Écriture et relecture du fichier des tendances, préparé une fois par nuit pour tout le monde.

Le fichier ne contient que des mesures et des codes : les phrases sont écrites par l'application,
dans la langue de la personne. Une seule valeur impossible, et il est refusé en entier.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict
from datetime import date
from typing import Any

from modules.portfolio.adapters.typed_json import plain, require, typed
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.trend import Gains, LinkCheck, Trend, TrendBook, TrendKind

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 1
# Au-delà, ce ne sont plus les frais d'un ETF ordinaire : la source a changé d'unité.
HIGHEST_FEE = 0.05


class UnreadableTrends(ValueError):
    """Le fichier des tendances n'a pas la forme attendue."""


def write_trends(books: Mapping[Currency, TrendBook]) -> dict[str, Any]:
    """Prépare les tendances pour un fichier JSON.

    Args:
        books: Les sujets mesurés, pour chaque devise.
    """
    content = {currency: asdict(book) for currency, book in books.items()}
    return {"version": VERSION, "books": plain(content)}


def read_trends(content: Any, today: date) -> dict[Currency, TrendBook]:
    """Relit les tendances, et vérifie tout ce que la page va montrer.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Returns:
        Les sujets mesurés dans chaque devise. Aucune ne manque.

    Raises:
        UnreadableTrends: Le fichier est abîmé, incomplet, ou d'une version inconnue.
    """
    try:
        require(set(content) == {"version", "books"}, "champs inattendus")
        require(content["version"] == VERSION, "version inconnue")
        books: dict[Currency, TrendBook] = typed(Mapping[Currency, TrendBook], content["books"])
        require(set(books) == set(Currency), "devise absente")
        for book in books.values():
            _check_book(book, today)
    except (AttributeError, LookupError, TypeError, ValueError) as error:
        raise UnreadableTrends(f"{type(error).__name__} : {error}") from error
    return books


def _check_book(book: TrendBook, today: date) -> None:
    require(book.prices_until <= today, "date impossible")
    require(bool(book.trends), "aucun sujet")
    require(len({trend.topic for trend in book.trends}) == len(book.trends), "sujet en double")
    _check_gains(book.world)
    require(book.unrest > 0, "agitation impossible")
    for trend in book.trends:
        _check_trend(trend, book)
    require(len({check.link for check in book.checks}) == len(book.checks), "lien en double")
    for check in book.checks:
        _check_link(check)


def _check_trend(trend: Trend, book: TrendBook) -> None:
    """Sans rien qui la contredise, une tendance ne doit pas être montrée."""
    require(bool(trend.caveats), "rien ne contredit la tendance")
    require(trend.price_day <= book.prices_until, "date impossible")
    _check_gains(trend.gains)
    require(-1 <= trend.fall <= 0 <= trend.shake, "mesure impossible")
    linked = [link.topic for link in trend.links]
    require(trend.topic not in linked and len(set(linked)) == len(linked), "lien en double")
    require(all(abs(link.strength) <= 1 for link in trend.links), "lien impossible")
    codes = [product.isin for product in trend.products]
    require(all(map(is_valid_isin, codes)), "code de produit impossible")
    require(
        trend.measured_with in codes
        if trend.kind is not TrendKind.CURRENCY
        else not (codes or trend.measured_with),
        "produit suivi inattendu",
    )
    require(
        all(p.name and (p.fee is None or 0 <= p.fee <= HIGHEST_FEE) for p in trend.products),
        "nom ou frais impossible",
    )


def _check_link(check: LinkCheck) -> None:
    require(check.first != check.second, "lien impossible")
    require(check.ahead in (None, check.first, check.second), "sujet inattendu")
    require(check.steps > 0, "nombre de périodes impossible")
    require(-1 <= check.low <= check.strength <= check.high <= 1, "marge impossible")
    others = (check.by_rank, check.half_year, check.quarter, check.before, check.elsewhere or 0.0)
    require(all(abs(strength) <= 1 for strength in others), "lien impossible")


def _check_gains(gains: Gains) -> None:
    known = (gains.month, gains.half_year, gains.year)
    require(all(gain is None or gain >= -1 for gain in known), "évolution impossible")
