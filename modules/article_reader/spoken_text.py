"""Un résumé ou une explication sous la forme où une voix peut le lire."""

from __future__ import annotations

import re

from modules.article_reader.formulas import split_formulas
from modules.article_reader.french_numbers import with_numbers_in_words
from modules.article_reader.reading import Reading
from modules.article_reader.spoken_formula import spoken_formula

_PAUSE_SIGNS_RE = re.compile(r"[()\[\];:→]|\s[-–—]\s")
_SILENT_SIGNS_RE = re.compile(r"[*_`#«»“”\"]")
_ENDINGS = (".", "!", "?", "…")


def spoken_sentences(reading: Reading) -> tuple[str, ...]:
    """Idée principale puis chaque point, dans l'ordre affiché."""
    texts = (reading.headline, *(point.text for point in reading.points))
    spoken = (_spoken(text, reading.language) for text in texts)
    return tuple(text for text in spoken if text)


def _spoken(text: str, language: str) -> str:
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
