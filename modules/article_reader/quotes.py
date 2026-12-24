"""Retrouve dans un texte la phrase que l'IA dit avoir recopiée.

Ce qui est rendu vient toujours du texte, jamais de l'IA : une phrase inventée
n'est pas retrouvée.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from functools import cached_property

from modules.article_reader.formulas import formula_spans, hide_latex, without_latex

# En dessous, une citation se retrouverait par hasard n'importe où.
_MIN_QUOTE_CHARS = 8
# Comptés avec les lettres d'une formule : `A(t) = gA(t)` n'a que cinq lettres.
_MATH_SIGNS = frozenset("=<>≤≥+-−()/")
# Recherche approchée : assez de lettres, et presque toutes au même endroit dans l'ordre.
_MIN_CLOSE_CHARS = 12
_MIN_CLOSE_SHARE = 0.8
_MIN_BLOCK_CHARS = 2
_GRAM_CHARS = 3
# Fin du dernier mot, et le signe que le français en sépare (« 18 % », « 3 € », « ? »).
_QUOTE_TAIL = re.compile(r"\S*(?:\s[%‰€$£?!]\S*)?")

# Texte réduit à l'essentiel, avec la position d'origine de chaque caractère.
_Reduced = tuple[str, list[int]]


class QuoteFinder:
    """Cherche des citations dans un texte."""

    def __init__(self, text: str) -> None:
        """Retient le texte, préparé à la première recherche."""
        self._text = text

    def find(self, quote: str) -> tuple[int, int] | None:
        """Début et fin de la phrase dans le texte, `None` si elle n'y est pas.

        Tolère une mise en page, des accents ou des symboles écrits autrement.
        """
        plain = without_latex(quote)
        span = (
            _exact(self._letters, _reduce(quote)[0])
            or _exact(self._signs, _reduce(quote, _MATH_SIGNS)[0])
            or _exact(self._plain_letters, _reduce(plain)[0])
            or _exact(self._plain_signs, _reduce(plain, _MATH_SIGNS)[0])
            or _close(self._plain_letters, _reduce(plain)[0])
        )
        return self._whole_formulas(*self._whole_words(*span)) if span is not None else None

    @cached_property
    def _letters(self) -> _Reduced:
        return _reduce(self._text)

    @cached_property
    def _signs(self) -> _Reduced:
        return _reduce(self._text, _MATH_SIGNS)

    @cached_property
    def _plain_text(self) -> str:
        """Texte sans les commandes LaTeX, chaque caractère gardant sa place."""
        return hide_latex(self._text)

    @cached_property
    def _plain_letters(self) -> _Reduced:
        return self._letters if self._plain_text == self._text else _reduce(self._plain_text)

    @cached_property
    def _plain_signs(self) -> _Reduced:
        if self._plain_text == self._text:
            return self._signs
        return _reduce(self._plain_text, _MATH_SIGNS)

    @cached_property
    def _formulas(self) -> list[tuple[int, int]]:
        return formula_spans(self._text)

    def _whole_formulas(self, start: int, end: int) -> tuple[int, int]:
        """Une formule coupée ne pourrait pas être dessinée."""
        for first, last in self._formulas:
            if first < start < last:
                start = first
            if first < end < last:
                end = last
        return start, end

    def _whole_words(self, start: int, end: int) -> tuple[int, int]:
        """Garde ce qui touche la phrase : un signe moins, un guillemet, un « % »."""
        while start > 0 and not self._text[start - 1].isspace():
            start -= 1
        tail = _QUOTE_TAIL.match(self._text, end)
        return start, tail.end() if tail else end


def _reduce(text: str, signs: frozenset[str] = frozenset()) -> _Reduced:
    """Garde lettres, chiffres et `signs`, sans accent ni casse."""
    kept: list[str] = []
    offsets: list[int] = []
    for offset, character in enumerate(text):
        for part in unicodedata.normalize("NFKD", character).casefold():
            if part.isalnum() or part in signs:
                kept.append("-" if part == "−" else part)
                offsets.append(offset)
    return "".join(kept), offsets


def _exact(source: _Reduced, wanted: str) -> tuple[int, int] | None:
    characters, offsets = source
    found = characters.find(wanted) if len(wanted) >= _MIN_QUOTE_CHARS else -1
    return (offsets[found], offsets[found + len(wanted) - 1] + 1) if found >= 0 else None


def _close(source: _Reduced, wanted: str) -> tuple[int, int] | None:
    """Passage le plus ressemblant, s'il l'est assez."""
    characters, offsets = source
    if len(wanted) < _MIN_CLOSE_CHARS:
        return None
    grams = {wanted[i : i + _GRAM_CHARS] for i in range(len(wanted) - _GRAM_CHARS + 1)}
    width = 2 * len(wanted)
    start = max(
        range(0, max(1, len(characters) - len(wanted)), len(wanted) // 2),
        key=lambda i: sum(gram in characters[i : i + width] for gram in grams),
    )
    window = characters[start : start + width]
    matcher = SequenceMatcher(None, window, wanted, autojunk=False)
    blocks = [block for block in matcher.get_matching_blocks() if block.size >= _MIN_BLOCK_CHARS]
    if sum(block.size for block in blocks) < _MIN_CLOSE_SHARE * len(wanted):
        return None
    first, last = blocks[0].a, blocks[-1].a + blocks[-1].size
    if (last - first) * _MIN_CLOSE_SHARE > len(wanted):
        return None
    return offsets[start + first], offsets[start + last - 1] + 1
