"""Texte venu d'ailleurs (l'IA, un fichier, un compte), ramené à des lettres qui se lisent."""

from __future__ import annotations

import re

_EMPTY_LINES = re.compile(r"\n{3,}")
# Invisibles, mais ils tiennent ensemble un emoji de famille ou un mot persan. Ailleurs, entre deux
# lettres d'une adresse par exemple, ils cacheraient ce qui est écrit.
_JOINERS = "\u200c\u200d"
_LOOSE_JOINER = re.compile(
    rf"(?<![^\x00-\x7f{_JOINERS}])[{_JOINERS}]|[{_JOINERS}](?![^\x00-\x7f{_JOINERS}])"
)


def one_line(value: object, max_chars: int) -> str:
    """Texte sur une ligne, sans caractère invisible.

    Le nettoyer une deuxième fois n'y change rien : un titre envoyé puis relu reste le même.

    Args:
        value: Valeur reçue, de n'importe quel type.
        max_chars: Longueur gardée.

    Returns:
        Le texte, vide si ce n'en est pas un.
    """
    if not isinstance(value, str):
        return ""
    # Un caractère de contrôle, ou un signe qui retourne le sens de lecture, disparaît.
    seen = "".join(
        char if char.isprintable() or char in _JOINERS else " " if char.isspace() else ""
        for char in value
    )
    line = " ".join(_LOOSE_JOINER.sub("", seen).split())
    return line[:max_chars].rstrip(f" {_JOINERS}")


def several_lines(value: object, max_chars: int) -> str:
    """Comme `one_line`, en gardant les retours à la ligne."""
    if not isinstance(value, str):
        return ""
    text = "\n".join(one_line(line, max_chars) for line in value.splitlines())
    return _EMPTY_LINES.sub("\n\n", text.strip())[:max_chars].rstrip(f" \n{_JOINERS}")
