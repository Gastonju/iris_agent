"""Retrouve une action ou un ETF avec quelques lettres de son nom, ou avec son code ISIN.

Le nom exact n'est pas nécessaire : « sp500 », « msci world acc » ou « total energies » suffisent.
Une marque ou un code court très connu mène droit à son titre. Une faute de frappe est rattrapée
seulement quand rien ne correspond à ce qui est écrit.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from difflib import get_close_matches
from itertools import accumulate

from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.security import Income, Security, SecurityKind
from modules.portfolio.use_cases.find_daily_bets import is_daily_bet
from modules.portfolio.use_cases.nicknames import NICKNAMES

MOST_RESULTS = 20
SHORTEST_TEXT = 2
_WHOLE_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
# Deux lettres de pays, puis assez de signes, dont un chiffre, pour ne pas être un mot.
_ISIN_START = re.compile(r"[A-Z]{2}(?=[A-Z]*[0-9])[A-Z0-9]{3,9}")
# « S&P » et « L'Oréal » s'écrivent souvent en un mot. Tout le reste sépare des mots.
_GLUED = re.compile(r"[&'’`]")
# « A.P. Moller » et « U.S. » aussi : un point entre deux lettres seules.
_INITIALS = re.compile(r"\b(\w)\.\s?(?=\w\b)")
_SEPARATORS = re.compile(r"[\W_]+")
# Lettres que la norme Unicode ne sait pas ramener à une lettre simple.
_LETTERS = str.maketrans({"ø": "o", "æ": "ae", "œ": "oe", "ł": "l", "đ": "d"})
# Mots que l'on tape pour un ETF, même quand son nom ne les contient pas.
_FUND_WORDS = {
    Income.KEPT: frozenset({"etf", "acc", "capitalisant"}),
    Income.PAID: frozenset({"etf", "dist", "distribuant"}),
    Income.UNKNOWN: frozenset({"etf"}),
}
# Plus court, un morceau se trouve par hasard au milieu d'un mot : « aple » dans « staples ».
_SHORTEST_INSIDE = 5
# Aussi court, un nom est sans doute complet : « BP » avant « BPER ».
_LONGEST_WHOLE = 3
# Ressemblance à partir de laquelle un mot est sans doute une faute de frappe, comme « nvdia ».
_LEAST_LIKENESS = 0.8
_SHORTEST_GUESSED = 4
_MOST_GUESSES = 3


@dataclass(frozen=True)
class SearchResult:
    """Ce que la recherche a trouvé.

    Attributes:
        securities: Les meilleurs titres, le plus probable en premier.
        total: Nombre de titres trouvés, y compris ceux qui ne sont pas dans `securities`.
        is_guess: Rien ne correspond à ce qui est écrit : ces noms y ressemblent seulement.
        is_mistyped_isin: Le texte a la forme d'un code ISIN, mais contient une erreur.
        is_unknown_isin: C'est un code ISIN correct, d'un titre absent de la liste.
    """

    securities: tuple[Security, ...] = ()
    total: int = 0
    is_guess: bool = False
    is_mistyped_isin: bool = False
    is_unknown_isin: bool = False


@dataclass(frozen=True, slots=True)
class _Entry:
    """Un titre, et son nom prêt à être comparé."""

    security: Security
    words: tuple[str, ...]
    # Le nom d'un seul tenant, et où y commence chaque mot : « sp500 » s'y trouve, même écrit
    # « S&P 500 ».
    glued: str
    starts: tuple[int, ...]
    fund_words: frozenset[str]
    # Les mots qui ne sont pas dans son nom, d'un seul tenant eux aussi.
    others: str


class SecuritySearch:
    """Recherche dans une liste de titres, assez rapide pour suivre la frappe."""

    def __init__(self, securities: Iterable[Security]) -> None:
        """Prépare la recherche. Prend un moment : à faire hors du fil Qt.

        Args:
            securities: Titres de la liste.
        """
        self._entries = [_entry(security) for security in securities]
        # Rangés par première lettre : elle est rarement fausse.
        self._vocabulary: dict[str, set[str]] = defaultdict(set)
        for entry in self._entries:
            for word in (*entry.words, *entry.security.aliases):
                self._vocabulary[word[0]].add(word)

    def find(self, text: str) -> SearchResult:
        """Cherche un titre.

        Args:
            text: Partie du nom, code ISIN, ou début de ce code.
        """
        code = "".join(text.split()).upper()
        if is_valid_isin(code):
            found = self._coded(code)
            return SearchResult(found, len(found), is_unknown_isin=not found)
        wanted = name_words(text)
        if sum(map(len, wanted)) < SHORTEST_TEXT:
            return SearchResult()
        if _ISIN_START.fullmatch(code) and (found := self._coded(code)):
            return SearchResult(found[:MOST_RESULTS], len(found))
        whole = "".join(wanted)
        found = self._named([{word} for word in wanted], whole)
        if whole in NICKNAMES:
            known = self._coded(NICKNAMES[whole])
            found = (*known, *(security for security in found if security not in known))
        if found:
            return SearchResult(found[:MOST_RESULTS], len(found))
        if _WHOLE_ISIN.fullmatch(code):
            return SearchResult(is_mistyped_isin=True)
        likely = self._named([self._likely(word) for word in wanted], whole)
        # Une faute de frappe ne doit jamais mener à un pari risqué que personne n'a demandé.
        found = tuple(s for s in likely if not is_daily_bet(s.name, s.kind))
        return SearchResult(found[:MOST_RESULTS], len(found), is_guess=bool(found))

    def _coded(self, start: str) -> tuple[Security, ...]:
        """Titres dont le code commence ainsi, les plus échangés en premier."""
        found = [e.security for e in self._entries if e.security.isin.startswith(start)]
        return tuple(sorted(found, key=_by_fame))

    def _named(self, wanted: Sequence[set[str]], whole: str) -> tuple[Security, ...]:
        """Titres dont le nom contient, pour chaque mot tapé, l'une de ses écritures."""
        # Ce premier tri, grossier et très rapide, écarte presque tous les titres.
        near = [
            entry
            for entry in self._entries
            if all(any(w in entry.glued or w in entry.others for w in word) for word in wanted)
        ]
        ranked = [
            (*distance, *_by_fame(entry.security), entry.security)
            for entry in near
            if (distance := _distance(entry, wanted, whole)) is not None
        ]
        # Le code, unique, départage toujours avant d'arriver au titre lui-même.
        return tuple(security for *_, security in sorted(ranked, key=lambda row: row[:-1]))

    def _likely(self, word: str) -> set[str]:
        """Le mot tapé, et ceux de la liste qui lui ressemblent."""
        if len(word) < _SHORTEST_GUESSED:
            return {word}
        known = self._vocabulary.get(word[0], ())
        swapped = {
            other
            for position in range(len(word) - 1)
            if (other := _swapped(word, position)) in self._vocabulary.get(other[0], ())
        }
        return {word, *swapped, *get_close_matches(word, known, _MOST_GUESSES, _LEAST_LIKENESS)}


def _swapped(word: str, position: int) -> str:
    """Le mot, deux lettres voisines échangées : « lmvh » devient « lvmh »."""
    return f"{word[:position]}{word[position + 1]}{word[position]}{word[position + 2 :]}"


def _entry(security: Security) -> _Entry:
    words = name_words(security.name)
    fund_words = _FUND_WORDS[security.income] if security.income else frozenset()
    starts = accumulate(map(len, words), initial=0)
    others = " ".join((*security.aliases, *fund_words))
    return _Entry(security, words, "".join(words), tuple(starts), fund_words, others)


def name_words(text: str) -> tuple[str, ...]:
    """Mots d'un nom, sans accent, majuscule ni ponctuation.

    Args:
        text: Le nom, ou ce qui a été tapé.
    """
    letters = unicodedata.normalize("NFKD", text.casefold().translate(_LETTERS))
    plain = "".join(char for char in letters if not unicodedata.combining(char))
    glued = _INITIALS.sub(r"\1", _GLUED.sub("", plain))
    return tuple(filter(None, _SEPARATORS.split(glued)))


def _distance(entry: _Entry, wanted: Sequence[set[str]], whole: str) -> tuple[int, bool] | None:
    """Éloignement d'un nom, `None` s'il manque un des mots tapés.

    Args:
        entry: Le titre.
        wanted: Pour chaque mot tapé, ses écritures possibles.
        whole: Tout ce qui a été tapé, sans espace.

    Returns:
        Le nombre de mots tapés trouvés ailleurs qu'au début d'un mot, puis vrai si le nom ne
        commence pas par le premier. Un ETF commence par celui de son gérant : il n'en dit rien.
    """
    is_fund = entry.security.kind is SecurityKind.FUND
    is_first = not is_fund and _is_first(entry, wanted[0] | {whole})
    # « jp morgan » est bien le début de « JPMorgan ».
    if _starts_a_word(entry, [whole]):
        return 0, not is_first
    far = 0
    for spellings in wanted:
        if _starts_a_word(entry, spellings) or not spellings.isdisjoint(entry.fund_words):
            continue
        if _starts(entry.security.aliases, spellings):
            # Le nom d'un ETF dit ce qu'il contient : un autre mot y est souvent une erreur.
            far += is_fund
        elif any(_is_inside(entry, word) for word in spellings):
            far += 1
        else:
            return None
    return far, not is_first


def _starts_a_word(entry: _Entry, spellings: Iterable[str]) -> bool:
    """Vrai si l'une de ces écritures part du début d'un mot, quitte à finir dans le suivant."""
    wanted = tuple(spellings)
    return any(entry.glued.startswith(wanted, start) for start in entry.starts)


def _starts(words: Iterable[str], spellings: Iterable[str]) -> bool:
    starts = tuple(spellings)
    return any(word.startswith(starts) for word in words)


def _is_inside(entry: _Entry, word: str) -> bool:
    """Vrai si ce morceau est au milieu d'un mot, et assez long pour ne pas y être par hasard."""
    if len(word) < _SHORTEST_INSIDE and not any(char.isdecimal() for char in word):
        return False
    return any(word in name_word for name_word in entry.words)


def _is_first(entry: _Entry, spellings: set[str]) -> bool:
    """Vrai si le nom, ou un autre nom, commence par ce mot, entier s'il est très court."""
    firsts = (*entry.words[:1], *entry.security.aliases)
    whole = {word for word in spellings if len(word) <= _LONGEST_WHOLE}
    return not whole.isdisjoint(firsts) or _starts(firsts, spellings - whole)


def _by_fame(security: Security) -> tuple[int, int, str, str]:
    """Les titres les plus connus s'échangent partout."""
    return -security.places, len(security.name), security.name, security.isin
