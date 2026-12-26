"""Passage strict entre les entités du module et un fichier JSON téléchargé.

Rien n'est deviné : un champ en trop, un champ absent ou un nombre écrit en texte, et tout est
refusé.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import is_dataclass
from datetime import date
from enum import StrEnum
from types import NoneType, UnionType
from typing import Any, get_args, get_origin, get_type_hints

_LONGEST_TEXT = 200


def plain(value: Any) -> Any:
    """Prépare une valeur pour un fichier JSON : dates et codes deviennent du texte.

    Args:
        value: Contenu d'une entité, donné par `asdict`.
    """
    if isinstance(value, Mapping):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [plain(item) for item in value]
    if isinstance(value, date):
        return value.isoformat()
    return str(value) if isinstance(value, StrEnum) else value


def typed(kind: Any, value: Any) -> Any:
    """Convertit une valeur dans le type annoncé, sans jamais deviner.

    Args:
        kind: Type voulu : une entité, un nombre, une date, un code…
        value: Valeur lue dans un fichier JSON.

    Raises:
        ValueError: La valeur n'est pas de ce type.
    """
    if is_dataclass(kind):
        fields = get_type_hints(kind)
        require(set(value) == set(fields), "champs inattendus")
        return kind(**{name: typed(hint, value[name]) for name, hint in fields.items()})  # type: ignore[operator]
    origin, inside = get_origin(kind), get_args(kind)
    if origin is UnionType:
        wanted = next(option for option in inside if option is not NoneType)
        return None if value is None else typed(wanted, value)
    if origin is tuple:
        require(isinstance(value, list), "liste attendue")
        return tuple(typed(inside[0], item) for item in value)
    if origin is Mapping:
        return {typed(inside[0], key): typed(inside[1], item) for key, item in value.items()}
    if kind is float:
        require(type(value) in (int, float) and math.isfinite(value), "nombre attendu")
        return float(value)
    if kind is str:
        require(type(value) is str and len(value) <= _LONGEST_TEXT, "texte attendu")
        return value
    if kind in (bool, int):
        require(type(value) is kind, "valeur inattendue")
        return value
    # Une date ou un code : chacun refuse lui-même ce qu'il ne connaît pas.
    return date.fromisoformat(value) if kind is date else kind(value)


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
