"""Texte rendu par une application : le comparer malgré les retouches que chacune y fait."""

from __future__ import annotations

import time
from collections.abc import Callable
from itertools import islice

from modules.writing_coach.faults import Fault, corrected

# Fins de ligne de chaque application : retour simple (`\x0b`), saut de page (`\x0c`), saut de
# colonne (`\x0e`), fin d'une case de tableau Word (`\x07`). Une image ou un paragraphe vide
# (`\ufffc`) coupe aussi la phrase.
_LINE_ENDS = dict.fromkeys(map(ord, "\r\x0b\x0c\x0e\x07\ufffc"), "\n")
# Word donne un code à part au tiret insécable.
_CHARACTERS = _LINE_ENDS | {ord("\x1e"): "-"}
# Un navigateur rend certaines espaces insécables, Word courbe les apostrophes.
_AUTO_CHANGES = str.maketrans({"\xa0": " ", "\u202f": " ", "’": "'"})

_CONFIRM_DELAY_S = 0.08
_TYPE_TIMEOUT_S = 1.5
_TYPE_TIMEOUT_PER_CHAR_S = 0.02
_POLL_DELAY_S = 0.02


def unified(text: str | None) -> str:
    """Un seul caractère de fin de ligne, quelle que soit l'application."""
    return (text or "").replace("\r\n", "\n").translate(_CHARACTERS)


def same(first: str | None, second: str) -> bool:
    """Même texte, aux retouches près que l'application fait seule pendant la frappe."""
    return first is not None and first.translate(_AUTO_CHANGES) == second.translate(_AUTO_CHANGES)


def letters(text: str | None) -> str:
    """Texte sans espaces ni retours à la ligne, que chaque application rend à sa façon."""
    return "".join(unified(text).translate(_AUTO_CHANGES).split())


def end_of_letter(text: str, rank: int) -> int:
    """Position juste après la lettre numéro `rank`, espaces non comptées."""
    places = (index for index, char in enumerate(text) if not char.isspace())
    return next(islice(places, rank - 1, None)) + 1 if rank else 0


def was_typed(read: Callable[[], str | None], text: str, fault: Fault) -> bool:
    """Attend que la correction tapée apparaisse dans l'application.

    Args:
        read: Relit le champ.
        text: Texte d'avant la correction.
        fault: Faute que l'on vient de retaper.
    """
    expected = corrected(text, (fault,))
    timeout_s = _TYPE_TIMEOUT_S + len(fault.fix) * _TYPE_TIMEOUT_PER_CHAR_S
    # Lettres seules : Firefox oublie un retour à la ligne quand toute une ligne change.
    if not until(lambda: letters(read()) == letters(expected), timeout_s):
        return False
    # Une espace finale peut encore être en route.
    until(lambda: same(read(), expected), _CONFIRM_DELAY_S)
    return True


def until(condition: Callable[[], bool], timeout_s: float) -> bool:
    """Attend que `condition` soit vraie, `timeout_s` au plus. Dit si elle l'est devenue."""
    deadline = time.monotonic() + timeout_s
    while not condition():
        if time.monotonic() >= deadline:
            return False
        time.sleep(_POLL_DELAY_S)
    return True
