"""Découpe un texte et retrouve les passages utiles à une question, sans IA."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field

from modules.article_reader.reading import SourceText

_PASSAGE_CHARS = 1_500
_MIN_WORD_CHARS = 3
# Rapproche « marge » et « marges », « commande » et « commandes ».
_STEM_CHARS = 7
_WORD_RE = re.compile(r"\w+")
_PAGE_RE = re.compile(r"\bp(?:ages?|\.)\s*(\d{1,5})", re.IGNORECASE)


@dataclass(frozen=True)
class Passage:
    """Extrait d'un texte. `page` vaut 0 si elle est inconnue."""

    page: int
    text: str = field(repr=False)


def split_text(text: str, max_chars: int) -> Iterator[tuple[int, int]]:
    """Découpe en morceaux `(début, fin)`, de préférence à la fin d'une phrase."""
    start = 0
    while len(text) - start > max_chars:
        limit = start + max_chars
        # Pas de coupure dans la première moitié : elle ferait des morceaux minuscules.
        floor = start + max_chars // 2
        cuts = (text.rfind(mark, floor, limit) for mark in ("\n\n", ". ", ".\n", "\n", " "))
        end = next((cut + 1 for cut in cuts if cut >= 0), limit)
        yield start, end
        start = end
    yield start, len(text)


def asked_pages(question: str) -> set[int]:
    """Pages nommées dans une question : « page 12 », « p. 12 »."""
    return {int(number) for number in _PAGE_RE.findall(question)}


def relevant_passages(source: SourceText, query: str, max_chars: int) -> list[Passage]:
    """Choisit les passages qui partagent le plus de mots rares avec `query`.

    Args:
        source: Texte complet.
        query: Question et mots à chercher. « page 12 » prend cette page en priorité.
        max_chars: Taille maximale de l'ensemble.

    Returns:
        Les passages, dans l'ordre du texte. Tout le texte s'il est assez court,
        son début si aucun mot ne correspond.
    """
    passages = [
        Passage(number if source.numbered else 0, page[start:end])
        for number, page in enumerate(source.pages, start=1)
        for start, end in split_text(page, _PASSAGE_CHARS)
        if page[start:end].strip()
    ]
    if sum(len(passage.text) for passage in passages) <= max_chars:
        return passages
    pages = asked_pages(query) if source.numbered else set()
    wanted = set(_stems(query))
    counts = [Counter(_stems(passage.text)) for passage in passages]
    rarity = {
        stem: math.log(1 + len(passages) / found)
        for stem in wanted
        if (found := sum(stem in count for count in counts))
    }

    def _score(index: int) -> float:
        if passages[index].page in pages:
            return math.inf
        count = counts[index]
        return sum(value * count[stem] / (count[stem] + 1) for stem, value in rarity.items())

    kept: list[int] = []
    size = 0
    for index in sorted(range(len(passages)), key=_score, reverse=True):
        size += len(passages[index].text)
        if size > max_chars:
            break
        kept.append(index)
    return [passages[index] for index in sorted(kept)]


def _stems(text: str) -> list[str]:
    """Mots sans accent, sans casse et sans pluriel, coupés à leur début."""
    decomposed = unicodedata.normalize("NFKD", text).casefold()
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return [
        word.rstrip("sx")[:_STEM_CHARS]
        for word in _WORD_RE.findall(plain)
        if len(word) >= _MIN_WORD_CHARS
    ]
