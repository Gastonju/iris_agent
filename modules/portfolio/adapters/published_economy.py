"""Écriture et relecture du fichier de l'économie, préparé une fois par nuit pour tout le monde.

Il ne contient que des chiffres et des codes. Une seule valeur impossible, et il est refusé.
"""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import date
from typing import Any

from modules.portfolio.adapters.typed_json import (
    plain,
    require,
    require_different,
    require_version,
    typed,
)
from modules.portfolio.entities.economy import EconomyBook, Level, Rates

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 1
# Un fichier d'avant leur arrivée ne les a pas. Tout autre champ absent le fait refuser.
_ADDED_LATER = {"oil": None, "oil_emergency": None}
_COUNTRY = re.compile(r"[A-Z]{2}")
# Hors de ces bornes, la source a sans doute changé d'unité.
_LOWEST_RATE, _HIGHEST_RATE = -0.05, 0.5
_LOWEST_CHANGE, _HIGHEST_CHANGE = -0.9, 10.0


class UnreadableEconomy(ValueError):
    """Le fichier de l'économie n'a pas la forme attendue."""


def write_economy(book: EconomyBook) -> dict[str, Any]:
    """Prépare l'économie pour un fichier JSON.

    Args:
        book: Les chiffres.
    """
    return {"version": VERSION, "book": plain(asdict(book))}


def read_economy(content: Any, today: date) -> EconomyBook:
    """Relit l'économie, et vérifie tout ce que la page va montrer.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Raises:
        UnreadableEconomy: Le fichier est abîmé, vide, ou d'une version inconnue.
        NewerVersion: Cet Iris est trop ancien pour le lire.
    """
    try:
        require_version(content, VERSION, {"book"})
        book: EconomyBook = typed(EconomyBook, {**_ADDED_LATER, **content["book"]})
        _check_book(book, today)
    except (AttributeError, LookupError, TypeError, ValueError) as error:
        raise UnreadableEconomy(f"{type(error).__name__} : {error}") from error
    return book


def _check_book(book: EconomyBook, today: date) -> None:
    require(not book.is_empty, "aucun chiffre")
    require_different([rates.zone for rates in book.rates], "zone en double")
    require_different([found.place for found in book.inflation], "inflation en double")
    require_different([country.code for country in book.countries], "pays en double")
    require_different([position.topic for position in book.positions], "sujet en double")
    for rates in book.rates:
        for level in _levels(rates):
            _check_level(level, today, _LOWEST_RATE, _HIGHEST_RATE)
    for found in book.inflation:
        require(bool(_COUNTRY.fullmatch(found.place)), "pays inconnu")
        _check_level(found.level, today, _LOWEST_CHANGE, _HIGHEST_CHANGE)
    for country in book.countries:
        require(bool(_COUNTRY.fullmatch(country.code)), "pays inconnu")
        years = (country.growth_year, country.inflation_year or country.growth_year)
        require(max(years) <= today.year, "année impossible")
        require((country.inflation is None) == (country.inflation_year is None), "année sans prix")
        for change in (country.growth, country.inflation or 0.0):
            require(_LOWEST_CHANGE <= change <= _HIGHEST_CHANGE, "évolution impossible")
    for position in book.positions:
        require(position.day <= today, "date impossible")
        require(-1 <= position.net <= 1 and 0 <= position.rank <= 1, "position impossible")
    for storage in filter(None, (book.gas, book.oil, book.oil_emergency)):
        require(storage.day <= today, "date impossible")
        require(-1 <= storage.from_usual <= 1, "réserve impossible")


def _levels(rates: Rates) -> list[Level]:
    known = (rates.policy, rates.short, rates.two_years, rates.ten_years, rates.real)
    return [level for level in known if level is not None]


def _check_level(level: Level, today: date, lowest: float, highest: float) -> None:
    require(level.day <= today, "date impossible")
    known = (level.value, level.value if level.year_ago is None else level.year_ago)
    require(all(lowest <= value <= highest for value in known), "taux impossible")
