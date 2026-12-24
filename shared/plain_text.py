"""Texte ramené à ses lettres de base, pour comparer ou chercher des mots."""

from __future__ import annotations

import unicodedata


def plain(text: str) -> str:
    """Rend `text` en minuscules et sans accents : les oublier est courant quand on tape vite."""
    letters = unicodedata.normalize("NFD", text.lower())
    return "".join(char for char in letters if not unicodedata.combining(char))
