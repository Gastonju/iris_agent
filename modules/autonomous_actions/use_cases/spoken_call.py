"""« Hi Iris, appelle Martial » : à qui la phrase s'adresse, et qui il faut appeler.

Tout se passe sur ce PC, sans IA. L'oreille d'Iris écrit son nom comme elle peut : « Airis »,
« Aéris », « Et Iris ». Les phrases des tests viennent de vraies écoutes.
"""

from __future__ import annotations

import re

_IRIS = r"h?[aeiyéèàëï]{1,3}r[iy]s+e?"
_GREETING = r"(?:h[iaeé][iy]?|haï|he|et|eh|ah?|aï?e?|high|salut|dis|ok|okay|bonjour|coucou)"
# « Disiris » : la salutation est parfois collée au nom.
_TO_IRIS = re.compile(rf"\W*(?:{_GREETING}\W*)?{_IRIS}\b\W*", re.IGNORECASE)
_ASKING = (
    r"(?:(?:est-ce que )?tu peux|peux[- ]tu|tu pourrais|pourrais[- ]tu|can you|could you|please)"
)
# « Appel », « called » : ce qu'écrit l'oreille quand elle entend « appelle » ou « call ».
_CALLING = (
    r"(?:appel(?:les?|l?er|l?ez)?|call(?:ed|s)?|t[ée]l[ée]phone[rz]?|phone"
    r"|passe[rz]? un (?:appel|coup de fil)|fais un appel)"
)
_CALL = re.compile(
    rf"\W*(?:{_ASKING}\W+)*{_CALLING}\W+(?:(?:à|a|au|to)\s+)?(?P<who>\w.*)",
    re.IGNORECASE | re.DOTALL,
)
_THEN = re.compile(
    r"(?:\W+(?:s'il (?:te|vous) pla[iî]t|stp|please|merci|maintenant|now))*\W*$", re.IGNORECASE
)
_YES = frozenset({"oui", "ouais", "yes", "yeah", "ok", "okay"})
_NO = frozenset({"non", "no", "annule", "annuler", "stop", "arrête", "arrete", "cancel"})
_WORD = re.compile(r"\w+")


def after_wake_word(sentence: str) -> str | None:
    """Ce qui suit « Hi Iris ».

    Args:
        sentence: Ce que l'oreille a écrit.

    Returns:
        La suite, vide si la personne n'a dit que cela. `None` : elle ne parle pas à Iris.
    """
    found = _TO_IRIS.match(sentence)
    return None if found is None else sentence[found.end() :].strip()


def who_to_call(words: str) -> str:
    """Le nom de la personne à appeler, tel qu'il a été entendu.

    Args:
        words: La demande, sans « Hi Iris ».

    Returns:
        Le nom, vide si la phrase ne demande pas d'appeler quelqu'un.
    """
    found = _CALL.fullmatch(words)
    return "" if found is None else _THEN.sub("", found["who"])


def is_yes(sentence: str) -> bool:
    """La réponse commence par « oui »."""
    return _first_word(sentence) in _YES


def is_no(sentence: str) -> bool:
    """La réponse commence par « non », « annule » ou « stop »."""
    return _first_word(sentence) in _NO


def _first_word(sentence: str) -> str:
    found = _WORD.search(sentence)
    return "" if found is None else found[0].lower()
