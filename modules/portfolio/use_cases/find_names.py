"""Cherche des sociétés dans des titres de presse, d'après leur nom, sans deviner.

Mieux vaut manquer un article que d'en attribuer un à la mauvaise société : un nom qui est aussi un
mot ordinaire (« Gap », « Celsius ») n'est pas cherché. Un nom d'un seul mot peut aussi être celui
d'un film, d'une ville ou d'une personne : il ne compte que dans un titre qui parle de bourse.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping

_SHORTEST_NAME = 5
_SHORTEST_TICKER = 2
_STOCK_WORDS = frozenset(
    """
    acquire acquires acquisition analyst analysts buyback ceo cfo dividend earnings eps guidance ipo
    investor investors merger nasdaq nyse outlook profit profits q1 q2 q3 q4 quarter quarterly
    revenue revenues sales share shareholder shareholders shares stake stock stocks takeover
    valuation
    """.split()
)
_LEGAL_WORDS = frozenset(
    """
    ab ag aps as asa bhd bv class co common company corp corporation de group gmbh holding holdings
    inc incorporated kgaa lda limited llc ltd nv ojsc oy oyj pcl plc psc pt sa sab sarl sas se sl
    slu spa srl stock tbk the uab
    """.split()
)


def find_names(
    names: Mapping[str, str], tickers: Mapping[str, str], titles: Collection[str]
) -> dict[str, tuple[str, ...]]:
    """Trouve les titres qui citent chaque société.

    Args:
        names: Nom de chaque société, par numéro ou code.
        tickers: Son code en bourse, si on le connaît.
        titles: Tous les titres lus : ils disent aussi quels mots sont ordinaires.

    Returns:
        Les titres de chaque société citée. Les autres sont absentes.
    """
    ordinary = {word for title in titles for word in _split(title) if word.islower()}
    found = {}
    for company, name in names.items():
        wanted = short_name(name)
        if len(" ".join(wanted)) < _SHORTEST_NAME or _is_ordinary(wanted, ordinary):
            continue
        ticker = tickers.get(company, "")
        citing = tuple(
            title
            for title in titles
            if _cites(words := _split(title), wanted)
            and (len(wanted) > 1 or _is_about_stocks(words, ticker))
        )
        if citing:
            found[company] = citing
    return found


def short_name(name: str) -> tuple[str, ...]:
    """Mots d'un nom de société tel que la presse l'écrit, en minuscules, sans sa forme juridique.

    Args:
        name: Nom officiel, comme « APPLIED OPTOELECTRONICS, INC. ».
    """
    # « S.A. » et « N.V. » : sans leurs points, ils se reconnaissent.
    words = [word.lower() for word in _split(re.sub(r"(?<=\b\w)\.", "", name))]
    while words and words[-1] in _LEGAL_WORDS:
        words.pop()
    while words and words[0] == "the":
        words.pop(0)
    return tuple(words)


def _is_ordinary(wanted: tuple[str, ...], ordinary: Collection[str]) -> bool:
    return all(word in ordinary for word in wanted)


def _cites(title: list[str], wanted: tuple[str, ...]) -> bool:
    """Vrai si le nom y est en entier, et commence par une majuscule, comme un nom."""
    size = len(wanted)
    return any(
        tuple(word.lower() for word in title[start : start + size]) == wanted
        and not title[start].islower()
        for start in range(len(title) - size + 1)
    )


def _is_about_stocks(title: list[str], ticker: str) -> bool:
    """Vrai si un titre parle de bourse, ou donne le code de cette société."""
    if len(ticker) >= _SHORTEST_TICKER and ticker in title:
        return True
    return any(word.lower() in _STOCK_WORDS for word in title)


def _split(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:[&'’-][^\W_]+)*", text)
