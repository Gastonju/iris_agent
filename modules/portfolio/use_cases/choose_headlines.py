"""Choisit quelques titres qui résument ce dont on parle, sans répéter la même histoire."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence

from modules.portfolio.entities.news import Headline

SHOWN = 3
_SHORTEST_WORD = 4
# Deux titres qui partagent plus du tiers de leurs mots racontent la même chose.
_SAME_STORY = 1 / 3
# Un titre qui parle d'argent passe devant : les autres racontent souvent un fait divers.
_BUSINESS = re.compile(
    r"(?i)\b(?:billions?|bonds?|budgets?|contracts?|deals?|demand|earnings|econom\w+|exports?"
    r"|factor(?:y|ies)|funding|imports?|inflation|invest\w*|markets?|orders?|output|prices?"
    r"|production|profits?|rates?|revenues?|sales|shares?|spending|stocks?|suppl(?:y|ies)"
    r"|tariffs?|trade|\d ?bn)\b"
)


def choose_headlines(found: Sequence[Headline], count: int = SHOWN) -> tuple[Headline, ...]:
    """Garde les titres dont les mots reviennent le plus dans les autres : l'histoire principale.

    Ceux qui parlent d'argent passent d'abord.

    Args:
        found: Titres sur un même sujet.
        count: Nombre de titres voulus, au plus.

    Returns:
        Des titres de sites différents sur des histoires différentes, le plus récent en premier.
    """
    words = {headline: _words(headline.title) for headline in found}
    known = Counter(word for own in words.values() for word in own)

    def weight(headline: Headline) -> tuple[bool, float, str]:
        own = words[headline]
        shared = sum(known[word] - 1 for word in own) / len(own) if own else 0.0
        return _BUSINESS.search(headline.title) is None, -shared, headline.address

    chosen: list[Headline] = []
    for headline in sorted(words, key=weight):
        if len(chosen) == count:
            break
        if all(
            headline.site != other.site and not _is_same_story(words[headline], words[other])
            for other in chosen
        ):
            chosen.append(headline)
    return tuple(sorted(chosen, key=lambda headline: headline.day, reverse=True))


def _words(title: str) -> frozenset[str]:
    return frozenset(
        word for word in re.findall(r"\w+", title.lower()) if len(word) >= _SHORTEST_WORD
    )


def _is_same_story(first: frozenset[str], second: frozenset[str]) -> bool:
    every = first | second
    return not every or len(first & second) / len(every) > _SAME_STORY
