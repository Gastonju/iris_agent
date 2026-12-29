"""Nettoie un texte écrit par quelqu'un d'autre, avant de le montrer ou de l'envoyer à l'IA."""

from __future__ import annotations

import re

# Caractères invisibles qui changent l'ordre des lettres ou cachent du texte.
_HIDDEN = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f\u061c\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff"
    r"\U000e0000-\U000e007f]"
)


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
