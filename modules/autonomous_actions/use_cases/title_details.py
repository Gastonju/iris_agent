"""Ce qu'une fiche n'a pas de champ pour dire : une salle, une durée, l'heure d'un examen.

Iris l'écrit à la suite du titre, et le relit de la même façon. Une correction prend ainsi la place
de ce qu'elle corrige, au lieu de s'y ajouter.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial

from modules.autonomous_actions.use_cases.same_text import has_words
from modules.autonomous_actions.use_cases.understand_private import addresses_in
from shared.action_texts import DETAIL
from shared.actions import MAX_SHORT_CHARS

_HOUR = re.compile(r"[0-9]{2}:[0-9]{2}")
# Comme l'écrit `length_text`.
_LENGTH = re.compile(r"(?:([0-9]{1,2}) h(?: ([0-9]{2}))?|([0-9]{1,2}) min)")


def with_details(title: str, *details: str) -> str:
    """Le titre, puis ce qu'il ne dit pas déjà. À passer ensuite par `fitted`.

    Un numéro ou une adresse remplace celui d'avant : l'ancien serait encore appelé.
    """
    for detail in filter(None, details):
        addresses = addresses_in([detail])
        if addresses <= addresses_in([title]) if addresses else has_words(title, detail):
            continue
        if addresses:
            title, _old = _apart(title, partial(_is_same_kind, detail))
        title = f"{title}{DETAIL}{detail}"
    return title


def fitted(title: str) -> str:
    """Le titre sans ses derniers détails, s'il est trop long. Jamais coupés : un numéro le serait.

    Un détail ne fait pas un titre à lui seul : la fiche le demandera.
    """
    while DETAIL in title and (title.startswith(DETAIL) or len(title) > MAX_SHORT_CHARS):
        title = title.rpartition(DETAIL)[0]
    return title


def hour_apart(title: str) -> tuple[str, str]:
    """Le titre sans son heure, et cette heure : « 14:00 », ou rien."""
    return _apart(title, lambda detail: _HOUR.fullmatch(detail) is not None)


def length_apart(title: str) -> tuple[str, int | None]:
    """Le titre sans sa durée, et cette durée en minutes."""
    title, length = _apart(title, lambda detail: _LENGTH.fullmatch(detail) is not None)
    found = _LENGTH.fullmatch(length)
    if found is None:
        return title, None
    hours, rest, minutes = (int(part or 0) for part in found.groups())
    return title, hours * 60 + rest + minutes


def places_apart(title: str) -> tuple[str, str, str]:
    """Le titre avec ses numéros et son heure, puis le lieu, puis la ville."""
    first, *details = title.split(DETAIL)
    kept = [detail for detail in details if _HOUR.fullmatch(detail) or addresses_in([detail])]
    place, _, city = DETAIL.join(one for one in details if one not in kept).partition(DETAIL)
    return DETAIL.join((first, *kept)), place, city


def _apart(title: str, is_wanted: Callable[[str], bool]) -> tuple[str, str]:
    """Le titre sans le dernier détail voulu, et ce détail, vide s'il n'y en a pas."""
    parts = title.split(DETAIL)
    for place in reversed(range(1, len(parts))):
        if is_wanted(parts[place]):
            detail = parts.pop(place)
            return DETAIL.join(parts), detail
    return title, ""


def _is_same_kind(new: str, old: str) -> bool:
    """Deux numéros, ou deux adresses e-mail."""
    return any(("@" in found) == ("@" in new) for found in addresses_in([old]))
