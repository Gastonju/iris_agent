"""Texte venu d'ailleurs (l'IA, un fichier), ramené à des lettres qui se lisent."""

from __future__ import annotations

import re

from shared.actions import MAX_SHORT_CHARS

_EMPTY_LINES = re.compile(r"\n{3,}")


def one_line(value: object, max_chars: int = MAX_SHORT_CHARS) -> str:
    """Texte sur une ligne, sans caractère invisible.

    Args:
        value: Valeur reçue, de n'importe quel type.
        max_chars: Longueur gardée.

    Returns:
        Le texte, vide si ce n'en est pas un.
    """
    if not isinstance(value, str):
        return ""
    # Un caractère de contrôle, ou un signe invisible qui retourne le sens de lecture, disparaît.
    seen = "".join(char if char.isprintable() else " " if char.isspace() else "" for char in value)
    return " ".join(seen.split())[:max_chars].strip()


def several_lines(value: object, max_chars: int) -> str:
    """Comme `one_line`, en gardant les retours à la ligne."""
    if not isinstance(value, str):
        return ""
    text = "\n".join(one_line(line, max_chars) for line in value.splitlines())
    return _EMPTY_LINES.sub("\n\n", text.strip())[:max_chars].strip()
