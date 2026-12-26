"""Écriture et relecture du fichier d'idées, préparé une fois par nuit pour tout le monde.

Le fichier ne contient que des faits et des codes : les phrases sont écrites par l'application, dans
la langue de la personne. Il est relu comme n'importe quel fichier téléchargé : une seule valeur
impossible, et il est refusé en entier.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import asdict, is_dataclass
from datetime import date
from enum import StrEnum
from types import NoneType, UnionType
from typing import Any, get_args, get_origin, get_type_hints

from modules.portfolio.entities.idea import Idea, IdeaBook, TrackedIdea
from modules.portfolio.entities.isin import is_valid_isin

# À augmenter quand un champ change de sens : une application trop ancienne refusera le fichier.
VERSION = 1
_LONGEST_TEXT = 200
_SEC_PAGE = re.compile(r"https://www\.sec\.gov/[\w./-]+")


class UnreadableIdeas(ValueError):
    """Le fichier d'idées n'a pas la forme attendue."""


def write_book(book: IdeaBook) -> dict[str, Any]:
    """Prépare le bilan pour un fichier JSON.

    Args:
        book: Idées du jour et idées suivies.
    """
    content: dict[str, Any] = _plain({"version": VERSION, **asdict(book)})
    return content


def read_book(content: Any, today: date) -> IdeaBook:
    """Relit un bilan, et vérifie tout ce que la page va montrer.

    Args:
        content: Contenu du fichier JSON.
        today: Date du jour : rien ne peut être daté d'après.

    Raises:
        UnreadableIdeas: Le fichier est abîmé, incomplet, ou d'une version inconnue.
    """
    try:
        fields = dict(content)
        _require(fields.pop("version") == VERSION, "version inconnue")
        book: IdeaBook = _typed(IdeaBook, fields)
        _require(book.prices_until <= book.searched_on <= today, "date impossible")
        for idea in book.ideas:
            _check_idea(idea, book)
        for tracked in book.tracked:
            _check_tracked(tracked, book)
    except (AttributeError, LookupError, TypeError, ValueError) as error:
        raise UnreadableIdeas(f"{type(error).__name__} : {error}") from error
    return book


def _check_idea(idea: Idea, book: IdeaBook) -> None:
    """Sans contre-argument, sans date ou sans source, une idée ne doit pas être montrée."""
    _require(bool(idea.arguments), "aucun argument contre")
    for source in (idea.accounts_source, idea.announcement_source):
        _require(bool(_SEC_PAGE.fullmatch(source)), "source inattendue")
    _require(is_valid_isin(idea.isin), "code de titre impossible")
    _require(0 < idea.price <= idea.high and idea.revenue > 0, "montant impossible")
    _require(
        idea.quarter_end < idea.accounts_day <= book.searched_on
        and idea.quarter_end < idea.announcement_day <= book.searched_on
        and idea.high_day <= idea.price_day <= book.prices_until,
        "dates dans le désordre",
    )


def _check_tracked(idea: TrackedIdea, book: IdeaBook) -> None:
    _require(is_valid_isin(idea.isin), "code de titre impossible")
    _require(idea.price > 0 and idea.gain >= -1, "montant impossible")
    _require(
        idea.price_day <= idea.measured_on <= book.searched_on
        and idea.price_day <= idea.found_on <= book.searched_on,
        "dates dans le désordre",
    )


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain(item) for item in value]
    if isinstance(value, date):
        return value.isoformat()
    return str(value) if isinstance(value, StrEnum) else value


def _typed(kind: Any, value: Any) -> Any:
    """Convertit une valeur dans le type annoncé, sans jamais deviner.

    Raises:
        ValueError: La valeur n'est pas de ce type.
    """
    if is_dataclass(kind):
        fields = get_type_hints(kind)
        _require(set(value) == set(fields), "champs inattendus")
        return kind(**{name: _typed(hint, value[name]) for name, hint in fields.items()})  # type: ignore[operator]
    origin, inside = get_origin(kind), get_args(kind)
    if origin is UnionType:
        wanted = next(option for option in inside if option is not NoneType)
        return None if value is None else _typed(wanted, value)
    if origin is tuple:
        _require(isinstance(value, list), "liste attendue")
        return tuple(_typed(inside[0], item) for item in value)
    if origin is Mapping:
        return {_typed(inside[0], key): _typed(inside[1], item) for key, item in value.items()}
    if kind is float:
        _require(type(value) in (int, float) and math.isfinite(value), "nombre attendu")
        return float(value)
    if kind is str:
        _require(type(value) is str and len(value) <= _LONGEST_TEXT, "texte attendu")
        return value
    if kind in (bool, int):
        _require(type(value) is kind, "valeur inattendue")
        return value
    # Une date ou un code : chacun refuse lui-même ce qu'il ne connaît pas.
    return date.fromisoformat(value) if kind is date else kind(value)


def _require(correct: bool, problem: str) -> None:
    if not correct:
        raise ValueError(problem)
