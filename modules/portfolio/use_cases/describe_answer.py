"""Rend lisible la réponse d'une source : souvent du JSON, qu'Iris montre ligne par ligne.

Iris ne change aucun chiffre, n'en calcule aucun, et n'en vérifie aucun.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from typing import Any

from modules.portfolio.use_cases.clean_text import without_hidden

LONGEST_ANSWER = 6_000
_CUT = "[…]"
_INDENT = "    "
_DEEPEST = 8
# En dessous, un nombre peut être une année ou un code.
_LARGE = 1_000_000
_NARROW_SPACE = "\u202f"


def describe_answer(text: str) -> str:
    """Le texte de la source, mis en lignes si c'est du JSON, et coupé s'il est trop long.

    Args:
        text: Sa réponse.
    """
    try:
        # Un nombre à virgule reste écrit comme la source l'a écrit.
        content = json.loads(text, parse_float=str, parse_constant=str)
        described = "\n".join(_lines(content, 0))
    except (ValueError, RecursionError):
        described = text
    described = without_hidden(described).strip()
    if len(described) <= LONGEST_ANSWER:
        return described
    kept = described[:LONGEST_ANSWER].rpartition("\n")[0] or described[:LONGEST_ANSWER]
    return f"{kept}\n{_CUT}"


def _lines(value: Any, depth: int) -> Iterator[str]:
    indent = _INDENT * depth
    if depth > _DEEPEST:
        yield f"{indent}{_CUT}"
    elif isinstance(value, Mapping):
        for name, inner in value.items():
            label = str(name).replace("_", " ")
            if isinstance(inner, Mapping | list):
                yield f"{indent}{label}"
                yield from _lines(inner, depth + 1)
            elif inner is not None:
                yield f"{indent}{label} : {_plain(inner)}"
    elif isinstance(value, list):
        for index, inner in enumerate(value):
            if index and isinstance(inner, Mapping | list):
                yield ""
            yield from _lines(inner, depth)
    else:
        yield f"{indent}{_plain(value)}"


def _plain(value: Any) -> str:
    if isinstance(value, int) and not isinstance(value, bool) and abs(value) >= _LARGE:
        return f"{value:,}".replace(",", _NARROW_SPACE)
    return str(value)
