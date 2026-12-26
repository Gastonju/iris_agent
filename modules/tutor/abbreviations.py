"""Sens des sigles d'un cours, retrouvé dans le cours lui-même.

Un sigle est souvent défini bien avant les pages envoyées à l'IA. Sans son sens, elle en invente
un.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence

from shared.formulas import formula_spans

_ABBREVIATION = re.compile(r"\b[A-Z]{2,5}\b")
_WORD = re.compile(r"[^\W\d_]+")
# « produit intérieur brut », « taux de rendement interne » : les petits mots ne comptent pas.
_LONGEST_SMALL_WORD = 2
_SMALL_WORDS = frozenset(("des", "les", "une", "par", "sur", "the", "and", "for"))
# « NB » écrit une fois n'est pas un sigle du cours.
_MIN_USES = 2
# Des initiales se suivent parfois par hasard, surtout s'il n'y en a que deux.
_MIN_TIMES, _MIN_TIMES_FOR_TWO_LETTERS = 2, 3


def abbreviations(text: str, pages: Sequence[str]) -> dict[str, str]:
    """Sens des sigles de `text`, avec les mots du cours. Un sigle jamais expliqué n'y est pas.

    Args:
        text: Pages où chercher les sigles.
        pages: Toutes les pages du cours.
    """
    uses = Counter(name for page in pages for name in _ABBREVIATION.findall(_words_only(page)))
    found: dict[str, str] = {}
    words = [word.lower() for word in _WORD.findall("\n".join(pages)) if _counts(word)]
    initials = "".join(word[0] for word in words)
    for name in sorted(set(_ABBREVIATION.findall(_words_only(text)))):
        if uses[name] < _MIN_USES:
            continue
        min_times = _MIN_TIMES if len(name) > 2 else _MIN_TIMES_FOR_TWO_LETTERS
        starts = (m.start() for m in re.finditer(f"(?={name.lower()})", initials))
        meanings = Counter(" ".join(words[start : start + len(name)]) for start in starts)
        for meaning, times in meanings.most_common(1):
            if times >= min_times:
                found[name] = meaning
    return found


def _words_only(page: str) -> str:
    """Page sans ses formules : dans « AG(E) », A et G sont deux grandeurs."""
    for start, end in reversed(formula_spans(page)):
        page = f"{page[:start]} {page[end:]}"
    return page


def _counts(word: str) -> bool:
    return len(word) > _LONGEST_SMALL_WORD and word.lower() not in _SMALL_WORDS
