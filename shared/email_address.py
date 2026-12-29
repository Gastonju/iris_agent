"""Adresse e-mail écrite à la main : un message peut-il lui être adressé ?"""

from __future__ import annotations

import re

_MAX_CHARS = 254
_WORD = r"[A-Za-z0-9_+'-]+"
_LABEL = r"[A-Za-z0-9-]+"
# Une adresse avec un accent est presque toujours mal écrite.
_EMAIL = re.compile(rf"{_WORD}(\.{_WORD})*@{_LABEL}(\.{_LABEL})+")


def is_email(text: str) -> bool:
    """L'adresse est bien formée, comme « prenom@exemple.fr ».

    Args:
        text: Ce que la personne a écrit, sans espace autour.
    """
    return len(text) <= _MAX_CHARS and _EMAIL.fullmatch(text) is not None
