"""Texte d'une annonce de résultats : le titre, les points forts et les prévisions.

Le document vient de la société : c'est elle qui parle, à son avantage. Rien n'est réécrit.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser

_HEADLINE_CHARS = 300
_HIGHLIGHTS_CHARS = 3_000
_OUTLOOK_CHARS = 2_000
_BLOCKS = frozenset("p div li tr h1 h2 h3 h4 h5 h6 br table title".split())
_HIDDEN = frozenset(("script", "style", "title", "ix:header"))

_HEADLINE = re.compile(
    r"\b(results?|quarter|reports?|reported|announces?|fiscal|earnings|revenues?|sales)\b", re.I
)
_HEADLINE_WORDS = 5
# Le nom du fichier ou de l'annexe, écrit tout en haut de la page.
_PAGE_LABEL = re.compile(r"^(ex(hibit)?[-\s.]*99|document\b|for (immediate )?release)", re.I)
_OUTLOOK_TITLE = re.compile(r"\b(outlook|guidance|forecast|financial targets)\b", re.I)
_OUTLOOK_SENTENCE = re.compile(
    r"\b(expects?|anticipates?|forecasts?|projects?|reaffirm\w*|reiterat\w*|rais(?:es|ed|ing)"
    r"|lower(?:s|ed|ing))\b.{0,200}\b(quarter|year|fiscal|20\d\d)\b",
    re.I,
)
_TITLE_CHARS = 90
# Tout ce qui suit est juridique, ou un tableau que les comptes donnent déjà.
_END = re.compile(
    r"^(about\s+\S|forward[- ]looking|(cautionary|safe harbor|note (on|regarding))\b"
    r"|([\w ]{0,40} )?non-gaap (financial )?(measures?|information|disclosures?)\b|"
    r"(unaudited |condensed |consolidated )+(statements?|balance|income|results)|"
    r"(investor|media)( relations)?( and media)? contacts?)",
    re.I,
)
_CALL = re.compile(r"\b(conference call|webcast|dial[- ]?in|replay)\b", re.I)
# Le premier paragraphe : « … today announced financial results … ».
_LEDE = re.compile(r"\btoday\b", re.I)
_LEDE_BLOCKS = 10
# Puce de liste, souvent seule dans sa case de tableau.
_BULLET = re.compile(r"^(?:[•·●▪◦■§*–—-]+|o(?=\s|$))\s*")
_LETTER = re.compile(r"\w")
_SENTENCE_WORDS = 6
_WORD = re.compile(r"[A-Za-z]{2,}")


@dataclass(frozen=True)
class Announcement:
    """Ce que la société a mis en avant. `outlook` est vide si elle ne prévoit rien."""

    headline: str
    highlights: str
    outlook: str


def read_announcement(page: bytes) -> Announcement | None:
    """Extrait l'essentiel d'une annonce.

    Args:
        page: Document HTML tel que la société l'a déposé.

    Returns:
        Le texte, ou `None` si la page n'a pas la forme d'une annonce de résultats.
    """
    reader = _BlockReader()
    reader.feed(page.decode("utf-8", "replace"))
    reader.close()
    blocks = [block for block in reader.finished() if not _PAGE_LABEL.match(block)]
    first = next((i for i, block in enumerate(blocks) if _is_headline(block)), None)
    if first is None:
        return None
    body = blocks[first + 1 :]
    end = next((i for i, block in enumerate(body) if _END.match(block)), len(body))
    sentences = [block for block in body[:end] if _is_sentence(block)]
    return Announcement(
        headline=blocks[first][:_HEADLINE_CHARS],
        highlights=_join(sentences, _HIGHLIGHTS_CHARS),
        outlook=_outlook(body),
    )


def _is_headline(block: str) -> bool:
    return len(_WORD.findall(block)) >= _HEADLINE_WORDS and bool(_HEADLINE.search(block))


def _is_sentence(block: str) -> bool:
    """Une phrase ou un point de liste, pas une ligne de tableau ni un numéro de téléphone."""
    return len(_WORD.findall(block)) >= _SENTENCE_WORDS and not _CALL.search(block)


def _outlook(blocks: list[str]) -> str:
    """Prévisions : le passage sous leur titre, sinon les phrases qui en donnent.

    Un sous-titre de l'annonce peut aussi parler de prévisions : la recherche commence après
    le premier paragraphe.
    """
    lede = next((i for i, block in enumerate(blocks[:_LEDE_BLOCKS]) if _LEDE.search(block)), -1)
    for index, block in enumerate(blocks[lede + 1 :], lede + 1):
        if len(block) <= _TITLE_CHARS and _OUTLOOK_TITLE.search(block):
            section = []
            for line in blocks[index + 1 :]:
                if _END.match(line) or _CALL.search(line):
                    break
                section.append(line)
            if text := _join(section, _OUTLOOK_CHARS):
                return text
    found = [b for b in blocks if _is_sentence(b) and _OUTLOOK_SENTENCE.search(b)]
    return _join(found, _OUTLOOK_CHARS)


def _join(blocks: list[str], limit: int) -> str:
    """Met bout à bout des blocs entiers, sans dépasser la limite."""
    text = ""
    for block in blocks:
        longer = f"{text}\n{block}" if text else block[:limit]
        if len(longer) > limit:
            break
        text = longer
    return text


class _BlockReader(HTMLParser):
    """Découpe une page en blocs de texte : paragraphes, points de liste, lignes de tableau."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._blocks: list[str] = []
        self._parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _HIDDEN:
            self._hidden += 1
        self._split(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in _HIDDEN and self._hidden:
            self._hidden -= 1
        self._split(tag)

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self._parts.append(data)

    def finished(self) -> list[str]:
        """Blocs lus, sans vide ni répétition immédiate."""
        self._split("p")
        return self._blocks

    def _split(self, tag: str) -> None:
        if tag in ("td", "th"):
            self._parts.append(" ")
        if tag not in _BLOCKS:
            return
        text = _BULLET.sub("", " ".join("".join(self._parts).split()))
        self._parts.clear()
        if _LETTER.search(text) and (not self._blocks or self._blocks[-1] != text):
            self._blocks.append(text)
