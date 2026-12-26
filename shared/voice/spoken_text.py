"""Un texte affiché, sous la forme où une voix peut le lire."""

from __future__ import annotations

import re

from shared.formulas import split_formulas
from shared.voice.french_numbers import with_numbers_in_words
from shared.voice.spoken_formula import spoken_formula

_PAUSE_SIGNS_RE = re.compile(r"[()\[\];:→]|\s[-–—]\s")
_SILENT_SIGNS_RE = re.compile(r"[*_`#«»“”\"]")
_ENDINGS = (".", "!", "?", "…")


def spoken(text: str, language: str) -> str:
    """`text` comme il se dit : formules et nombres en mots, sans signes. Vide si rien ne se lit."""
    words = " ".join(
        spoken_formula(content, language) if is_formula else _without_signs(content)
        for content, is_formula in split_formulas(text)
    )
    if language == "fr":
        words = with_numbers_in_words(words)
    words = re.sub(r"\s+(?=[.,])", "", " ".join(words.split()))
    words = re.sub(r"(?:,\s*)+(?=[.,!?…])|^[,\s]+", "", words)
    if not any(character.isalnum() for character in words):
        return ""
    # Sans point final, la voix s'arrête comme au milieu d'une phrase.
    return words if words.endswith(_ENDINGS) else f"{words.rstrip(', ')}."


def _without_signs(text: str) -> str:
    return _PAUSE_SIGNS_RE.sub(", ", _SILENT_SIGNS_RE.sub("", text))
