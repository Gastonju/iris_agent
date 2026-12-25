"""Cours de l'élève (PDF, texte collé, page web), découpé en parties assez courtes pour l'IA."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

from shared.ask_ai import AiError
from shared.pdf_figures import figures_of
from shared.pdf_text.pdf_file import read_pdf
from shared.pdf_text.pdf_formulas import without_shuffled_formulas
from shared.plain_text import plain

logger = logging.getLogger(__name__)

# Ce que l'IA lit en une fois. Avec les consignes et sa réponse, plus long dépasserait
# ce que Groq accepte par minute (8 000 jetons).
_MAX_PART_CHARS = 7000
# Pour une question précise, quelques pages bien choisies valent mieux que beaucoup.
_MAX_ANSWER_PAGES_CHARS = 4000
# Un texte collé n'a pas de pages : on en fait des morceaux de cette taille.
_CHUNK_CHARS = 2500
_MAX_TITLE_CHARS = 80
_MIN_WORD_CHARS = 4
# « modèle » et « model », « technologie » et « technology » : même début, même mot.
_STEM_CHARS = 5
# À mots égaux, la page que l'élève étudie l'emporte.
_CURRENT_PART_WEIGHT = 1.5
# « k* », « G(E) », ou un sigle.
_NOTATION = re.compile(r"\b[^\W\d_]\*|\b[A-Z]\([A-Z]\)|\b[A-Z0-9]*[A-Z][A-Z0-9]+\b")


@dataclass(frozen=True)
class Course:
    """Un cours entier."""

    # Reconnaît le même cours s'il est ajouté deux fois.
    key: str = field(repr=False)
    title: str = field(repr=False)
    pages: tuple[str, ...] = field(repr=False)
    # Vrai si ce sont les pages du document, faux pour des morceaux découpés par Iris.
    is_numbered: bool = False
    # Son PDF, où regarder ses schémas. `None` pour un texte.
    file: Path | None = field(default=None, repr=False)


@dataclass(frozen=True)
class CoursePart:
    """Pages étudiées en une fois. `first` et `last` commencent à 1."""

    first: int
    last: int
    text: str = field(repr=False)


def pdf_key(path: Path) -> str:
    """Reconnaît un PDF sans le lire : son nom et sa taille.

    Raises:
        OSError: Fichier disparu.
    """
    return f"{path.name}|{path.stat().st_size}"


def text_key(text: str) -> str:
    """Reconnaît un texte collé."""
    return hashlib.sha256(text.encode()).hexdigest()


def course_from_pdf(key: str, path: Path) -> Course:
    """Lit un PDF. Bloquant.

    Raises:
        PdfError: PDF illisible, protégé ou scanné.
    """
    title = " ".join(path.stem.replace("_", " ").split())
    return Course(key, title[:_MAX_TITLE_CHARS], read_pdf(path), is_numbered=True, file=path)


def course_from_text(key: str, title: str, text: str) -> Course:
    """Découpe un texte sans pages, entre deux lignes quand c'est possible.

    Args:
        key: Voir `Course.key`.
        title: Titre, vide pour prendre la première ligne du texte.
        text: Texte du cours, non vide.
    """
    text = without_shuffled_formulas(text).strip()
    title = " ".join((title or text.partition("\n")[0]).split())
    chunks: list[str] = []
    while text:
        cut = len(text) if len(text) <= _CHUNK_CHARS else text.rfind("\n", 1, _CHUNK_CHARS)
        cut = cut if cut > 0 else _CHUNK_CHARS
        chunks.append(text[:cut].strip())
        text = text[cut:].strip()
    return Course(key, title[:_MAX_TITLE_CHARS], tuple(chunks))


def part_from(course: Course, first: int) -> CoursePart | None:
    """Pages à étudier à partir de la page `first`, `None` à la fin du cours."""
    pages = list(enumerate(course.pages, start=1))[first - 1 :]
    pages = [(number, text) for number, text in pages if text]
    chosen = _fitting(pages, _MAX_PART_CHARS)
    if not chosen:
        return None
    return CoursePart(chosen[0][0], chosen[-1][0], _marked(chosen))


def with_figures(course: Course, first: int) -> Course:
    """Le même cours, où l'IA a expliqué les schémas de la partie qui commence page `first`.

    Bloquant. Sans PDF ou sans réponse de l'IA, le cours reste tel quel : son texte suffit pour
    réviser.
    """
    part = part_from(course, first)
    if part is None or course.file is None:
        return course
    try:
        if pdf_key(course.file) != course.key:
            # Le fichier a changé : ses pages ne sont plus celles du cours.
            return course
        figures = figures_of(course.file)
        figures.explain(range(first, part.last + 1))
    except (AiError, OSError) as error:
        logger.info("Schémas du cours non regardés : %s.", type(error).__name__)
        return course
    return replace(course, pages=figures.added_to(course.pages))


def pages_around(course: Course, page: int) -> CoursePart | None:
    """Une page et ses voisines, pour expliquer ce qui en vient."""
    # La page d'abord : elle doit rester si tout ne tient pas. Puis surtout ce qui la précède,
    # où sont définis les mots et les lettres qu'elle emploie.
    order = (page + shift for shift in (0, -1, -2, 1, -3, -4, 2, -5, 3))
    near = [(n, course.pages[n - 1]) for n in order if 1 <= n <= len(course.pages)]
    chosen = sorted(_fitting([page for page in near if page[1]], _MAX_ANSWER_PAGES_CHARS))
    return CoursePart(chosen[0][0], chosen[-1][0], _marked(chosen)) if chosen else None


def part_about(course: Course, first: int, question: str) -> CoursePart | None:
    """Pages où se trouve la réponse à une question, `None` si le cours n'en parle pas.

    Args:
        course: Cours.
        first: Début de la partie que l'élève étudie : sa question porte le plus souvent dessus.
        question: Ce que demande l'élève.
    """
    current = part_from(course, first)
    page = _page_about(course, question, current)
    if page is None:
        return None
    if current is not None and current.first <= page <= current.last:
        return current
    return pages_around(course, page)


def _page_about(course: Course, question: str, current: CoursePart | None) -> int | None:
    asked = set(_terms(question))
    found = [Counter(term for term in _terms(text) if term in asked) for text in course.pages]
    pages_with = Counter(term for terms in found for term in terms)
    # Un mot rare désigne la page. Écrit une seule fois, il n'y est peut-être que cité.
    scores = [
        sum(math.log(1 + len(found) / pages_with[t]) * min(n, 2) for t, n in terms.items())
        for terms in found
    ]
    if current is not None:
        for index in range(current.first - 1, current.last):
            scores[index] *= _CURRENT_PART_WEIGHT
    best = max(range(len(scores)), key=scores.__getitem__, default=0)
    return best + 1 if scores and scores[best] else None


def _fitting(pages: Sequence[tuple[int, str]], room: int) -> list[tuple[int, str]]:
    """Premières pages qui tiennent dans `room` caractères. Une page trop longue est coupée."""
    chosen: list[tuple[int, str]] = []
    for number, text in pages:
        if chosen and len(text) > room:
            break
        chosen.append((number, text[:room]))
        room -= len(text)
        if room <= 0:
            break
    return chosen


def _marked(pages: Sequence[tuple[int, str]]) -> str:
    return "\n\n".join(f"[Page {number}]\n{text}" for number, text in pages)


def _terms(text: str) -> list[str]:
    """Mots de `text`, réduits à leur début, et ses notations : « k* », « G(E) », « IV »."""
    text = text.replace("^{*}", "*")
    words = re.findall(r"[^\W_]+", plain(text))
    stems = [word[:_STEM_CHARS] for word in words if len(word) >= _MIN_WORD_CHARS]
    return stems + _NOTATION.findall(text)
