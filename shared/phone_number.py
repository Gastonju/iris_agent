"""Numéro de téléphone écrit à la main, mis sous la forme internationale qu'attend un lien."""

from __future__ import annotations

import re

_FRANCE = "FR"
# `[0-9]` partout : pour Python, `\d` accepte aussi les chiffres arabes, qu'un lien refuse.
# Outre-mer, l'indicatif n'est pas +33 : la Réunion, Mayotte, les Antilles, la Guyane et
# Saint-Pierre ont chacun le leur.
_FRENCH_LOCAL = re.compile(r"0(?!262|263|269|508|590|594|596|639|69[0-4]|69[67])[1-9][0-9]{8}")
# « +33 06 » : le zéro du numéro local, écrit après l'indicatif.
_FRENCH_WITH_ZERO = re.compile(r"330(?=[1-9][0-9]{8}$)")
# Norme E.164 : quinze chiffres au plus, et aucun indicatif ne commence par zéro.
_INTERNATIONAL = re.compile(r"\+[1-9][0-9]{6,14}")
_FRENCH = re.compile(r"\+33[1-9][0-9]{8}")
_NOT_A_DIGIT = re.compile(r"[^0-9]")


def is_international(phone: str) -> bool:
    """Le numéro commence par « + » et un indicatif : il désigne la même ligne partout."""
    # Il manque souvent deux chiffres à un numéro français mal recopié.
    pattern = _FRENCH if phone.startswith("+33") else _INTERNATIONAL
    return pattern.fullmatch(phone) is not None


def tidy_phone(text: str, country: str) -> str:
    """Retire les espaces et met l'indicatif quand il ne fait aucun doute.

    Args:
        text: Numéro tel qu'il est écrit.
        country: Pays du PC, en deux lettres. Un numéro local d'un autre pays que la France reste
            tel quel : deviner enverrait le message à quelqu'un d'autre.

    Returns:
        « +33612345678 », ou les seuls chiffres si l'indicatif n'est pas connu. Vide si une lettre
        s'y trouve : le numéro est mal recopié, et sans elle il serait celui de quelqu'un d'autre.
    """
    written = text.strip()
    if any(letter.isalpha() for letter in written):
        return ""
    if written.startswith(("+", "00")):
        # « +33 (0)6 » : ce zéro ne se compose pas depuis l'étranger.
        written = written.replace("(0)", "")
    digits = _NOT_A_DIGIT.sub("", written)
    if written.startswith("+") or digits.startswith("00"):
        digits = digits if written.startswith("+") else digits[2:]
        return f"+{_FRENCH_WITH_ZERO.sub('33', digits)}" if digits else ""
    if country == _FRANCE and _FRENCH_LOCAL.fullmatch(digits):
        return f"+33{digits[1:]}"
    return digits
