"""Écriture et relecture du fichier d'idées, préparé une fois par nuit pour tout le monde.

Le fichier ne contient que des faits et des codes : les phrases sont écrites par l'application, dans
la langue de la personne. Il est relu comme n'importe quel fichier téléchargé : une seule valeur
impossible, et il est refusé en entier.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import asdict
from datetime import date
from typing import Any

from modules.portfolio.adapters.typed_json import plain, require, require_version, typed
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.idea import (
    Doubt,
    Idea,
    IdeaBook,
    Market,
    Region,
    TrackedIdea,
)
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.use_cases.expect_growth import GROWTH_SPANS
from modules.portfolio.use_cases.find_ideas import MOST_SHOWN
from modules.portfolio.use_cases.identify_theme import identify_theme

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 2
# Ce que les éditions précédentes ne disaient pas de chaque idée.
_NEW_FIELDS = {"is_from_profit": False} | dict.fromkeys(
    (
        "traded_a_day",
        "year_change",
        "next_accounts_expected",
        "net_margin",
        "free_cash_flow",
        "cash_yield",
        "twelve_months_end",
        "needed_growth",
        "unusual_cash",
        "actual_growth",
        "actual_years",
        "forecast",
        "market_change",
        "neighbours",
        "events",
    )
)
_NEW_TRACKED_FIELDS = {"least_growth": None}
_WITH_FIGURE = frozenset(
    {
        Doubt.DEMANDING_PRICE,
        Doubt.GUIDED_SLOWDOWN,
        Doubt.PEAK_MARGIN,
        Doubt.NEIGHBOURS_FELL,
        Doubt.PAID_IN_SHARES,
        Doubt.STILL_HIGH,
    }
)
# Documents officiels : ceux de la SEC, et ceux que publie l'État français.
_OFFICIAL_PAGE = {
    Market.AMERICAN: re.compile(r"https://www\.sec\.gov/[\w./-]+"),
    Market.WORLD: re.compile(r"https://fr\.ftp\.opendatasoft\.com/datadila/[\w./-]+"),
}


class UnreadableIdeas(ValueError):
    """Le fichier d'idées n'a pas la forme attendue."""


def write_books(
    books: Mapping[Currency, IdeaBook], stopped_on: date | None = None
) -> dict[str, Any]:
    """Prépare les bilans pour un fichier JSON.

    Args:
        books: Idées du jour et idées suivies, pour chaque devise.
        stopped_on: Jour où Iris a cessé de montrer des sociétés, dans toutes les devises.
    """
    content = {currency: asdict(book) for currency, book in books.items()}
    return {"version": VERSION, "stopped_on": plain(stopped_on), "books": plain(content)}


def read_stop(content: Any, today: date) -> date | None:
    """Relit le jour où Iris a cessé de montrer des sociétés, `None` si elle continue.

    Args:
        content: Contenu du fichier JSON. Les premières éditions n'avaient pas ce champ.
        today: Date du jour.

    Raises:
        UnreadableIdeas: Ce jour est illisible, ou à venir.
    """
    try:
        stopped_on: date | None = typed(date | None, content.get("stopped_on"))
        require(stopped_on is None or stopped_on <= today, "arrêt à venir")
    except (AttributeError, ValueError) as error:
        raise UnreadableIdeas(f"{type(error).__name__} : {error}") from error
    return stopped_on


def read_books(content: Any, today: date) -> dict[Currency, IdeaBook]:
    """Relit les bilans, et vérifie tout ce que la page va montrer.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Returns:
        Le bilan de chaque devise. Celui en euros y est toujours.

    Raises:
        UnreadableIdeas: Le fichier est abîmé, incomplet, ou d'une version inconnue.
        NewerVersion: Cet Iris est trop ancien pour le lire.
    """
    try:
        if content["version"] == 1:
            found = {Currency.EURO: _from_first_version(content)}
        else:
            require_version(content, VERSION, {"books"})
            found = {key: _with_new_fields(book) for key, book in content["books"].items()}
        books: dict[Currency, IdeaBook] = typed(Mapping[Currency, IdeaBook], found)
        require(Currency.EURO in books, "bilan en euros absent")
        for book in books.values():
            _check_book(book, today)
        read_stop(content, today)
    except (AttributeError, LookupError, TypeError, ValueError) as error:
        raise UnreadableIdeas(f"{type(error).__name__} : {error}") from error
    return books


def _check_book(book: IdeaBook, today: date) -> None:
    require(book.prices_until <= book.searched_on <= today, "date impossible")
    require(book.bets is None or 1 <= book.bets <= MOST_SHOWN, "nombre de paris impossible")
    for idea in book.ideas:
        _check_idea(idea, book)
    for tracked in book.tracked:
        _check_tracked(tracked, book)


def _with_new_fields(book: Mapping[str, Any]) -> dict[str, Any]:
    """Complète un bilan d'une édition précédente : ce qu'elle ne dit pas est inconnu."""
    return {
        "bets": None,
        **book,
        "ideas": [_NEW_FIELDS | idea for idea in book["ideas"]],
        "tracked": [_NEW_TRACKED_FIELDS | idea for idea in book["tracked"]],
    }


def _from_first_version(fields: Mapping[str, Any]) -> dict[str, Any]:
    """Relit un bilan d'avant la recherche hors des États-Unis : aucune idée ne doit se perdre."""
    ideas = [
        {
            **{key: value for key, value in _renamed(idea).items() if key != "sic"},
            "market": Market.AMERICAN,
            "region": Region.UNITED_STATES,
            "country": "",
            "theme": identify_theme(idea["sic"]),
        }
        for idea in fields["ideas"]
    ]
    return _with_new_fields(
        {
            **fields,
            "steps": {Market.AMERICAN: fields["steps"]},
            "ideas": ideas,
            "tracked": [_renamed(idea) for idea in fields["tracked"]],
        }
    )


def _renamed(idea: Mapping[str, Any]) -> dict[str, Any]:
    return {key.replace("quarter_end", "period_end"): value for key, value in idea.items()}


def _check_idea(idea: Idea, book: IdeaBook) -> None:
    """Sans contre-argument, sans date ou sans source, une idée ne doit pas être montrée."""
    require(bool(idea.arguments), "aucun argument contre")
    for day, source in (
        (idea.accounts_day, idea.accounts_source),
        (idea.announcement_day, idea.announcement_source),
    ):
        require((day is None) == (not source), "date ou source manquante")
        if day is None:
            # Aux États-Unis, chaque chiffre a son document officiel.
            require(idea.market is Market.WORLD, "source manquante")
            continue
        require(bool(_OFFICIAL_PAGE[idea.market].fullmatch(source)), "source inattendue")
        require(idea.period_end < day <= book.searched_on, "dates dans le désordre")
    require(is_valid_isin(idea.isin), "code de titre impossible")
    require(0 < idea.price <= idea.high and idea.revenue > 0, "montant impossible")
    require(idea.traded_a_day is None or idea.traded_a_day >= 0, "montant impossible")
    for change in (
        idea.year_change,
        idea.market_change,
        idea.needed_growth,
        idea.actual_growth,
    ):
        require(change is None or change > -1, "montant impossible")
    neighbours, forecast = idea.neighbours, idea.forecast
    require(neighbours is None or -1 < neighbours.low <= neighbours.high, "montant impossible")
    require(
        forecast is None or (0 < forecast.low <= forecast.high and forecast.year_ago > 0),
        "montant impossible",
    )
    _check_figures(idea)
    _check_events(idea, book)
    twelve_months = idea.twelve_months_end
    require(twelve_months is None or twelve_months <= book.searched_on, "dates dans le désordre")
    expected = idea.next_accounts_expected
    require(
        expected is None or book.searched_on < expected <= idea.next_accounts_by,
        "dates dans le désordre",
    )
    require(
        idea.period_end <= book.searched_on
        and idea.high_day <= idea.price_day <= book.prices_until,
        "dates dans le désordre",
    )


def _check_events(idea: Idea, book: IdeaBook) -> None:
    """Un évènement a son document officiel, et date de la chute."""
    for event in idea.events or ():
        require(bool(_OFFICIAL_PAGE[Market.AMERICAN].fullmatch(event.source)), "source inattendue")
        require(idea.high_day <= event.day <= book.searched_on, "dates dans le désordre")


def _check_figures(idea: Idea) -> None:
    """Un argument dont la phrase cite un chiffre doit l'avoir."""
    known = {argument.doubt: argument.value for argument in idea.arguments}
    require(not any(known[doubt] is None for doubt in _WITH_FIGURE & known.keys()), "sans chiffre")
    require(
        idea.actual_years in GROWTH_SPANS
        if idea.actual_growth is not None
        else idea.actual_years is None,
        "durée inconnue",
    )
    if Doubt.DEMANDING_PRICE in known:
        require(idea.needed_growth is not None, "sans chiffre")
        require(idea.actual_growth is not None, "sans chiffre")
    require(Doubt.GUIDED_SLOWDOWN not in known or idea.forecast is not None, "sans chiffre")


def _check_tracked(idea: TrackedIdea, book: IdeaBook) -> None:
    require(is_valid_isin(idea.isin), "code de titre impossible")
    require(idea.price > 0 and idea.gain >= -1, "montant impossible")
    require(idea.least_growth is None or idea.least_growth > -1, "montant impossible")
    require(
        idea.price_day <= idea.measured_on <= book.searched_on
        and idea.price_day <= idea.found_on <= book.searched_on,
        "dates dans le désordre",
    )
