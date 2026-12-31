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
    r"(?:(?:est-ce que )?tu peux|peux[- ]tu|tu pourrais|pourrais[- ]tu|can you|could you|please"
    r"|je (?:veux|voudrais|dois)|j'aimerais|il faut|i want to|i need to)"
)
# « Appel », « called » : ce qu'écrit l'oreille quand elle entend « appelle » ou « call ».
_CALLING = (
    r"(?:r?appel(?:les?|l?er|l?ez)?(?!-| moi)|call(?:ed|s)?|t[ée]l[ée]phone[rz]?|phone"
    r"|passe[rz]? un (?:appel|coup de fil)|fais un appel)"
)
_CALL = re.compile(
    rf"\W*(?:{_ASKING}\W+)*{_CALLING}\W+(?:(?:à|a|au|to)\s+)?(?P<who>\w.*)",
    re.IGNORECASE | re.DOTALL,
)
_THEN = re.compile(
    r"(?:\W+(?:s'il (?:te|vous) pla[iî]t|stp|please|merci|maintenant|now))*\W*$", re.IGNORECASE
)
# « Ok » n'en est pas : on le dit à tout le monde. Un « oui » suivi d'autre chose non plus.
_YES_WORD = r"(?:oui|ouais|yes|yeah|yep)"
_YES = re.compile(
    rf"\W*{_YES_WORD}(?:\W+(?:{_YES_WORD}|vas[- ]y|merci|s'il (?:te|vous) pla[iî]t|stp|please"
    r"|c'est (?:ça|lui|elle)|bien sûr|appelle(?:[- ](?:le|la))?|call (?:him|her|them)))*\W*",
    re.IGNORECASE,
)
_FIRST_YES = re.compile(rf"\W*(?:{_YES_WORD}\W+)?", re.IGNORECASE)
# « Стоп » : l'oreille écrit parfois « Stop ! », dit seul, en lettres russes.
# N'importe où dans la phrase : arrêter pour rien vaut mieux qu'appeler contre l'avis de quelqu'un.
_NO = re.compile(
    r"\b(?:non|no|nope|annul\w*|stop(?:p|pe[nrz]?)?|\u0441\u0442\u043e\u043f|arr[eê]t\w*"
    r"|cancel\w*|wait|don'?t|never mind"
    r"|atten[ds]\w*|laisse(?:z)? tomber|n'appel\w*|pas (?:lui|elle|ça|maintenant|encore))\b",
    re.IGNORECASE,
)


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
    found = _CALL.fullmatch(_plain_quote(words))
    return "" if found is None else _THEN.sub("", found["who"])


def is_yes(sentence: str) -> bool:
    """La phrase dit « oui », et rien d'autre."""
    return _YES.fullmatch(sentence) is not None


def is_no(sentence: str) -> bool:
    """Un mot de refus est dans la phrase : « stop », « ah non », « attends », « pas lui »."""
    return _NO.search(_plain_quote(sentence)) is not None


def name_in_answer(sentence: str) -> str:
    """Le nom donné en réponse à « Qui veux-tu appeler ? » : « Oui, Thomas Petit. ».

    Args:
        sentence: La réponse, sans « Hi Iris ».
    """
    answer = sentence[found.end() :] if (found := _FIRST_YES.match(sentence)) else sentence
    return who_to_call(answer) or answer.strip(" .,!?")


def _plain_quote(sentence: str) -> str:
    return sentence.replace("\u2019", "'")
