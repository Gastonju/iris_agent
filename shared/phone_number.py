"""Numéro de téléphone écrit à la main, mis sous la forme internationale qu'attend un lien."""

from __future__ import annotations

import re

_FRANCE = "FR"
# `[0-9]` partout : pour Python, `\d` accepte aussi les chiffres arabes, qu'un lien refuse.
_FRENCH_LOCAL = re.compile(r"0[1-9][0-9]{8}")
# Norme E.164 : quinze chiffres au plus, et aucun indicatif ne commence par zéro.
_INTERNATIONAL = re.compile(r"\+[1-9][0-9]{6,14}")
_NOT_A_DIGIT = re.compile(r"[^0-9]")


def is_international(phone: str) -> bool:
    """Le numéro commence par « + » et un indicatif : il désigne la même ligne partout."""
    return _INTERNATIONAL.fullmatch(phone) is not None


def tidy_phone(text: str, country: str) -> str:
    """Retire les espaces et met l'indicatif quand il ne fait aucun doute.

    Args:
        text: Numéro tel qu'il est écrit.
        country: Pays du PC, en deux lettres. Un numéro local d'un autre pays que la France reste
            tel quel : deviner enverrait le message à quelqu'un d'autre.

    Returns:
        « +33612345678 », ou les seuls chiffres si l'indicatif n'est pas connu.
    """
    is_marked = text.strip().startswith("+")
    # « +33 (0)6 » : ce zéro ne se compose pas depuis l'étranger.
    digits = _NOT_A_DIGIT.sub("", text.replace("(0)", "") if is_marked else text)
    if is_marked:
        return f"+{digits}" if digits else ""
    if digits.startswith("00"):
        return f"+{digits[2:]}"
    if country == _FRANCE and _FRENCH_LOCAL.fullmatch(digits):
        return f"+33{digits[1:]}"
    return digits
