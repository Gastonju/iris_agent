"""Retire d'un cours ce qui n'est pas à apprendre : auteur, dates, sources, en-têtes, plan.

Sans ce tri, l'IA en tire des questions : elle interroge sur le nom du professeur ou sur la date
d'un devoir. Tout se passe sur l'ordinateur. Dans le doute, une ligne est gardée.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from functools import lru_cache

from shared.plain_text import plain

# Un en-tête ou un pied de page se répète, au bord des pages.
_EDGE_LINES = 6
_MIN_REPEATS = 4
_MIN_REPEATED_SHARE = 0.5
# Une page de titre est courte. Plus longue, elle enseigne déjà quelque chose.
_MAX_TITLE_PAGE_CHARS = 350
# Une longue ligne est une phrase du cours, même si elle parle d'un devoir.
_MAX_NOTICE_CHARS = 130
_MIN_WORDS_AROUND_ADDRESS = 4

_NUMBER = re.compile(r"\d+")
_WORD = re.compile(r"[^\W\d_]{2,}")

# Ces motifs lisent un texte sans accents ni majuscules (voir `plain`).
_SIGNATURE = re.compile(
    r"@|\b(?:19|20)\d\d\b|\b(?:prof|professeur|enseignante?|equipe pedagogique|auteure?|universite|"
    r"university|faculte|faculty|departement|department|instructor|lecturer|author|semest(?:re|er)|"
    r"autumn|fall|spring)\b"
)
_CREDIT = re.compile(
    r"^\W*(?:sources?|credits?|references?|(?:recommended |required |further )?readings?|"
    r"lectures? (?:conseillees?|recommandees?|obligatoires?)|copyright|©)\s*(?::|©|\(c\)|\d{4})"
)
_NOTICE = re.compile(
    r"\b(?:moodle|homework|deadline|office hours|handed out|date limite|a rendre|controle continu|"
    r"examen final|final exam|midterm|ects|prochaine seance|next (?:meetings?|lecture|class))\b"
)
_ADDRESS = re.compile(r"\S*(?:@|https?://|www\.)\S+")
_WHOLE_PAGE = re.compile(
    r"(?:\d+[.)]?\s*)?(?:references?(?: bibliographiques)?|bibliograph(?:ie|y)|webographie|"
    r"further reading|sommaire|table des matieres|table of contents|contents|outline|agenda|"
    r"plan(?: du (?:cours|chapitre))?|remerciements|acknowledge?ments)\s*:?"
)


@lru_cache(maxsize=4)
def taught_pages(pages: tuple[str, ...]) -> tuple[str, ...]:
    """Pages d'un cours, sans ce qui n'est pas à apprendre.

    Args:
        pages: Texte de chaque page.

    Returns:
        Autant de pages, vides quand il n'y a rien à y apprendre. Le cours tel quel si le tri ne
        laisse rien.
    """
    repeated = _repeated_lines(pages)
    kept = [_taught(page, repeated, is_first=index == 0) for index, page in enumerate(pages)]
    return tuple(kept) if any(kept) else pages


def _taught(page: str, repeated: frozenset[str], *, is_first: bool) -> str:
    lines = _without_edges(page.splitlines(), repeated)
    heading = next((plain(line).strip() for line in lines if line.strip()), "")
    if _WHOLE_PAGE.fullmatch(heading):
        return ""
    if is_first and _is_title_page("\n".join(lines)):
        return ""
    return "\n".join(line for line in lines if not _is_dressing(line)).strip()


def _is_title_page(page: str) -> bool:
    return len(page) <= _MAX_TITLE_PAGE_CHARS and _SIGNATURE.search(plain(page)) is not None


def _is_dressing(line: str) -> bool:
    """Source, adresse, devoir à rendre : rien qu'un élève doive retenir."""
    text = plain(line)
    if _CREDIT.match(text):
        return True
    if _ADDRESS.search(text):
        return len(_WORD.findall(_ADDRESS.sub(" ", text))) < _MIN_WORDS_AROUND_ADDRESS
    return len(text) <= _MAX_NOTICE_CHARS and _NOTICE.search(text) is not None


def _repeated_lines(pages: Sequence[str]) -> frozenset[str]:
    """En-têtes et pieds de page, numéros compris."""
    counts = Counter(
        form for page in pages for form in {_form(line) for line in _edges(page.splitlines())}
    )
    enough = max(_MIN_REPEATS, _MIN_REPEATED_SHARE * sum(1 for page in pages if page.strip()))
    return frozenset(form for form, count in counts.items() if count >= enough)


def _edges(lines: Sequence[str]) -> list[str]:
    filled = [line for line in lines if line.strip()]
    if len(filled) <= 2 * _EDGE_LINES:
        return filled
    return filled[:_EDGE_LINES] + filled[-_EDGE_LINES:]


def _without_edges(lines: list[str], repeated: frozenset[str]) -> list[str]:
    """Retire les en-têtes, au bord seulement : « 0 » au milieu d'une formule reste."""
    start, end = 0, len(lines)
    removed = 0
    while start < end and removed < _EDGE_LINES and _is_edge(lines[start], repeated):
        removed += bool(lines[start].strip())
        start += 1
    removed = 0
    while end > start and removed < _EDGE_LINES and _is_edge(lines[end - 1], repeated):
        removed += bool(lines[end - 1].strip())
        end -= 1
    return lines[start:end]


def _is_edge(line: str, repeated: frozenset[str]) -> bool:
    return not line.strip() or _form(line) in repeated


def _form(line: str) -> str:
    """La même ligne d'une page à l'autre, quel que soit le numéro qu'elle porte."""
    return _NUMBER.sub("#", " ".join(plain(line).split()))
