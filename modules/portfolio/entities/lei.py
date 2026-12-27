"""Code LEI : le numéro d'identité mondial d'une société, écrit dans son rapport officiel."""

from __future__ import annotations

import re

_SHAPE = re.compile(r"[A-Z0-9]{18}[0-9]{2}")
_MODULUS = 97


def is_valid_lei(text: str) -> bool:
    """Vérifie la forme du code et ses deux chiffres de contrôle.

    Args:
        text: Code à vérifier, en majuscules et sans espace.
    """
    if not _SHAPE.fullmatch(text):
        return False
    # Norme ISO 17442 : A vaut 10, B vaut 11…, et le nombre entier laisse un reste de 1.
    return int("".join(str(int(char, 36)) for char in text)) % _MODULUS == 1
