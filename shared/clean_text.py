"""Texte venu d'ailleurs (l'IA, un fichier, un compte), nettoyé avant d'être montré ou envoyé.

`one_line` est pour ce qu'on montre : il signale d'un « … » ce qu'il coupe. `clean_line` est pour ce
qu'on garde, compare ou renvoie : il n'ajoute aucun signe.
"""

from __future__ import annotations

import re

# Caractères invisibles qui changent l'ordre des lettres ou cachent du texte.
_HIDDEN = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f\u061c\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff"
    r"\U000e0000-\U000e007f]"
)
_EMPTY_LINES = re.compile(r"\n{3,}")
# Invisibles, mais ils tiennent ensemble un emoji de famille ou un mot persan. Ailleurs, entre deux
# lettres d'une adresse par exemple, ils cacheraient ce qui est écrit.
_JOINERS = "\u200c\u200d"
_LOOSE_JOINER = re.compile(
    rf"(?<![^\x00-\x7f{_JOINERS}])[{_JOINERS}]|[{_JOINERS}](?![^\x00-\x7f{_JOINERS}])"
)

# Signes que l'IA préfère et qu'un clavier ne tape pas : ils trahiraient le message d'une machine,
# et la voix d'Iris s'y arrête.
TYPED_SIGNS = str.maketrans({"\u2011": "-", "\u2019": "'"})


def without_hidden(text: str) -> str:
    """Le même texte sans ses caractères invisibles, retours à la ligne compris à la façon d'Unix.

    Args:
        text: Le texte.
    """
    return _HIDDEN.sub("", text.replace("\r\n", "\n"))


def one_line(text: str, longest: int) -> str:
    """Le texte sur une ligne, coupé s'il est trop long.

    Args:
        text: Le texte.
        longest: Longueur la plus grande.
    """
    text = " ".join(without_hidden(text).split())
    return text if len(text) <= longest else f"{text[: longest - 1].rstrip()}…"


def clean_line(value: object, max_chars: int) -> str:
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
    """Comme `clean_line`, en gardant les retours à la ligne."""
    if not isinstance(value, str):
        return ""
    text = "\n".join(clean_line(line, max_chars) for line in value.splitlines())
    return _EMPTY_LINES.sub("\n\n", text.strip())[:max_chars].rstrip(f" \n{_JOINERS}")
