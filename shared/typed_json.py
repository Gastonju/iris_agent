"""Passage strict entre les entités d'un module et un fichier JSON.

Rien n'est deviné : un champ absent ou un nombre écrit en texte, et tout est refusé. Ce qu'une
version plus récente d'Iris a ajouté est laissé de côté : un champ en plus, ou un élément de liste
dont le code est inconnu. Sinon, le moindre ajout priverait de données les Iris déjà installés.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Mapping
from contextlib import suppress
from dataclasses import is_dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from functools import cache
from types import NoneType, UnionType
from typing import Any, get_args, get_origin, get_type_hints

# Au-delà, un texte est refusé à la lecture : qui en enregistre un doit d'abord le couper.
LONGEST_TEXT = 200
# Un fichier publié plus gros, compressé puis ouvert, est refusé par tous les PC, sans bruit : la
# tâche de nuit s'en sert donc aussi. Ici, elle les lit sans installer aucune bibliothèque.
LARGEST_FILE = 5_000_000
LARGEST_CONTENT = 50_000_000
_PLAIN_KINDS = frozenset({str, int, float, bool})


class UnknownCode(ValueError):
    """Un code que cette version d'Iris ne connaît pas."""


class NewerVersion(Exception):
    """Un fichier écrit pour une version plus récente d'Iris.

    Ce n'est pas une `ValueError` : le fichier est bon, c'est Iris qui est trop ancien.
    """


def plain(value: Any) -> Any:
    """Prépare une valeur pour un fichier JSON : dates, codes et montants deviennent du texte.

    Args:
        value: Une entité, ou son contenu donné par `asdict`.
    """
    # Du plus fréquent au plus rare : un relevé de dix ans passe ici plus de cent mille fois.
    if value is None or type(value) in _PLAIN_KINDS:
        return value
    if isinstance(value, StrEnum | Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, tuple):
        return [plain(item) for item in value]
    if isinstance(value, Mapping):
        return {str(key): plain(item) for key, item in value.items()}
    if is_dataclass(value) and not isinstance(value, type):
        return {name: plain(getattr(value, name)) for name in _fields_of(type(value))}
    return value


def typed(kind: Any, value: Any) -> Any:
    """Convertit une valeur dans le type annoncé, sans jamais deviner.

    Args:
        kind: Type voulu : une entité, un nombre, une date, un code…
        value: Valeur lue dans un fichier JSON.

    Raises:
        ValueError: La valeur n'est pas de ce type.
        UnknownCode: C'est un code inconnu. Dans une liste, l'élément qui le porte est laissé de
            côté.
    """
    if is_dataclass(kind):
        fields = _fields_of(kind)  # type: ignore[arg-type]
        require_fields(value, fields)
        return kind(**{name: typed(hint, value[name]) for name, hint in fields.items()})  # type: ignore[operator]
    origin, inside = get_origin(kind), get_args(kind)
    if origin is UnionType:
        wanted = next(option for option in inside if option is not NoneType)
        return None if value is None else typed(wanted, value)
    if origin is tuple:
        require(isinstance(value, list), "liste attendue")
        items = []
        for item in value:
            with suppress(UnknownCode):
                items.append(typed(inside[0], item))
        return tuple(items)
    if origin is Mapping:
        require(isinstance(value, Mapping), "objet attendu")
        pairs = {}
        for key, item in value.items():
            with suppress(UnknownCode):
                # Le code d'abord : ce qu'il range peut avoir une forme inconnue elle aussi.
                name = typed(inside[0], key)
                pairs[name] = typed(inside[1], item)
        return pairs
    if kind is float:
        require(type(value) in (int, float) and math.isfinite(value), "nombre attendu")
        return float(value)
    if kind is str:
        require(type(value) is str and len(value) <= LONGEST_TEXT, "texte attendu")
        return value
    if kind in (bool, int):
        require(type(value) is kind, "valeur inattendue")
        return value
    require(isinstance(value, str), "date ou code attendu")
    if kind is date:
        return date.fromisoformat(value)
    if kind is Decimal:
        return _exact_number(value)
    try:
        return kind(value)
    except ValueError as error:
        raise UnknownCode(f"code inconnu : {value[:LONGEST_TEXT]}") from error


@cache
def _fields_of(kind: Any) -> dict[str, Any]:
    """Champs d'une entité et leur type, gardés : les relire à chaque ligne serait trop lent."""
    return get_type_hints(kind)


def _exact_number(text: str) -> Decimal:
    try:
        number = Decimal(text)
    except InvalidOperation as error:
        raise ValueError("montant attendu") from error
    require(number.is_finite(), "montant attendu")
    return number


def require_version(content: Any, version: int, fields: Collection[str]) -> None:
    """Vérifie l'enveloppe d'un fichier : sa version, et ce qu'il doit contenir.

    Args:
        content: Contenu du fichier.
        version: Version que cet Iris sait lire.
        fields: Champs qu'il doit avoir, en plus de sa version.

    Raises:
        ValueError: Il est abîmé, incomplet, ou d'une version inconnue.
        NewerVersion: Il est écrit pour une version plus récente d'Iris.
    """
    require_fields(content, {"version"})
    found = content["version"]
    require(type(found) is int, "version illisible")
    if found > version:
        raise NewerVersion(f"version {found} au lieu de {version}")
    require(found == version, "version inconnue")
    require_fields(content, fields)


def require_fields(content: Any, fields: Collection[str]) -> None:
    """Refuse tout le fichier s'il manque un champ. Un champ en plus ne gêne pas.

    Args:
        content: Ce qui doit les contenir.
        fields: Leurs noms.

    Raises:
        ValueError: Il en manque un.
    """
    require(isinstance(content, Mapping) and content.keys() >= {*fields}, "champs absents")


def require(correct: bool, problem: str) -> None:
    """Refuse tout le fichier si une condition manque.

    Args:
        correct: La condition.
        problem: Ce qui ne va pas, si elle est fausse.

    Raises:
        ValueError: Elle est fausse.
    """
    if not correct:
        raise ValueError(problem)


def require_different(found: Iterable[object], problem: str) -> None:
    """Refuse tout le fichier si une valeur y revient deux fois.

    Args:
        found: Les valeurs.
        problem: Ce qui ne va pas, si l'une revient.

    Raises:
        ValueError: L'une revient.
    """
    kept = list(found)
    require(len(set(kept)) == len(kept), problem)
