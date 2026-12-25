"""Code ISIN : le numéro d'identité mondial d'un titre."""

from __future__ import annotations

import re

_SHAPE = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")


def is_valid_isin(text: str) -> bool:
    """Vérifie la forme du code et son chiffre de contrôle, qui trahit une faute de frappe.

    Args:
        text: Code à vérifier, en majuscules et sans espace.
    """
    if not _SHAPE.fullmatch(text):
        return False
    # Norme ISO 6166 : A vaut 10, B vaut 11..., puis un chiffre sur deux est doublé.
    digits = "".join(str(int(char, 36)) for char in text)
    total = 0
    for position, digit in enumerate(reversed(digits)):
        value = int(digit) * (2 if position % 2 else 1)
        total += value // 10 + value % 10
    return total % 10 == 0
