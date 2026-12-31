"""Compare des textes comme une personne les lit : à une majuscule ou un accent oublié près."""

from __future__ import annotations

import re
import unicodedata

from shared.plain_text import plain

# « 2h » et « 2 h » sont les mêmes mots.
_WORD = re.compile(r"[0-9]+|[^\W0-9]+")


def is_same_text(one: str, other: str) -> bool:
    """Le même texte, à une majuscule, une espace ou un accent oublié près.

    Deux accents différents font deux noms (« Hà » et « Hạ »), et hors de l'alphabet latin un signe
    en moins est une autre lettre (« たいき » et « だいき »).
    """
    one, other = ("".join(unicodedata.normalize("NFC", t.lower()).split()) for t in (one, other))
    bare = plain(one)
    is_accent_forgotten = bare.isascii() and bare == plain(other) and bare in (one, other)
    return one == other or is_accent_forgotten


def has_words(text: str, words: str) -> bool:
    """Ces mots sont dans le texte, entiers et à la suite : « Pau » n'est pas dans « Paul »."""
    whole, wanted = (" ".join(_WORD.findall(plain(one))) for one in (text, words))
    return wanted != "" and f" {wanted} " in f" {whole} "
