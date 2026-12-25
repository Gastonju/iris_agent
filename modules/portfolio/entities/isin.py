"""Code ISIN : le numéro d'identité mondial d'un titre."""

from __future__ import annotations

import re

_SHAPE = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")


def is_valid_isin(text: str) -> bool:
    """Vérifie la forme du code et son chiffre de contrôle, qui trahit une faute de frappe.

    Args:
        text: Code à vérifier, en majuscules et sans espace.
    """
    return bool(_SHAPE.fullmatch(text)) and _checksum(text) == 0


def isin_from_national_code(country: str, code: str) -> str:
    """Complète le code national d'un titre pour en faire un code ISIN.

    Args:
        country: Pays, en deux lettres.
        code: Code national sur neuf caractères, comme le CUSIP américain.
    """
    return f"{country}{code}{-_checksum(f'{country}{code}0') % 10}"


def _checksum(text: str) -> int:
    # Norme ISO 6166 : A vaut 10, B vaut 11..., puis un chiffre sur deux est doublé.
    digits = "".join(str(int(char, 36)) for char in text)
    total = 0
    for position, digit in enumerate(reversed(digits)):
        value = int(digit) * (2 if position % 2 else 1)
        total += value // 10 + value % 10
    return total % 10
