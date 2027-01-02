"""Réunit les documents d'un cours (PDF, ce qui a été dit, photos, texte) en un seul cours."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path
from threading import Event

from PySide6.QtCore import QSizeF
from PySide6.QtGui import QImage

from modules.tutor.course import (
    COMBINED_KEY_MARK,
    MAX_PART_CHARS,
    Course,
    course_from_pdf,
    course_from_text,
    pdf_key,
    terms_of,
    text_key,
)
from modules.tutor.course_text import taught_pages
from modules.tutor.teacher_rules import SPOKEN_MARK
from shared.ask_ai import AiError
from shared.figure_explainer import MAX_FIGURES, explain_figures, with_note
from shared.figure_sheets import FigureDrawing, drawn_in, readable_picture
from shared.pdf_figures import figures_of
from shared.pdf_text.scanned_pages import read_pictures

logger = logging.getLogger(__name__)

# L'IA les regarde toutes en une seule demande.
MAX_PHOTOS = MAX_FIGURES
_MAX_PHOTO_BYTES = 30_000_000
# Assez pour lire les petites lettres d'une page photographiée.
_PHOTO_ROOM = QSizeF(2600, 2600)
# En dessous, la photo n'a presque rien d'écrit : seule l'IA peut dire ce qu'elle montre.
_MIN_PHOTO_CHARS = 40
# Mots qu'il faut lire sur une photo où l'IA ne voit qu'un décor : en dessous, ce sont les chiffres
# et les bouts de mots d'une affiche ou d'un fond d'écran.
_MIN_PHOTO_WORDS = 15
_WORD = re.compile(r"[^\W\d_]{3,}")
# Place gardée sur une page pour l'explication de son schéma.
_MAX_PAGE_CHARS = MAX_PART_CHARS - 1000
# Un mot dit deux fois dans un paragraphe compte double, pas davantage.
_MAX_REPEATS = 2
# Passer à une autre page doit valoir au moins un mot rare en commun : un mot banal ne suffit pas.
_MOVE_COST = 1.5

# Textes sources en français, à traduire avec `tr()`.
_UNREADABLE_PHOTO_TEXT = (
    "Iris n'arrive pas à ouvrir une de tes photos. Enregistre-la en JPEG ou en PNG, puis ajoute-la "
    "de nouveau."
)
_EMPTY_PHOTOS_TEXT = (
    "Iris ne trouve rien à apprendre sur ces photos. Essaie une photo plus nette, ou ajoute un "
    "autre document."
)


class DocumentError(Exception):
    """Un document ne peut pas servir. `text` le dit à l'élève (texte source en français)."""

    def __init__(self, text: str) -> None:
        """Garde le message, jamais le nom du fichier."""
        super().__init__(text)
        self.text = text


@dataclass(frozen=True)
class CourseDocuments:
    """Ce que l'élève a réuni pour un cours. Au moins un document n'est pas vide."""

    # Nom à donner au cours s'il n'y a pas de PDF, vide pour prendre sa première ligne.
    title: str = field(default="", repr=False)
    pdf: Path | None = field(default=None, repr=False)
    # Ce qui a été dit : un texte par enregistrement, un paragraphe par ligne.
    spoken: tuple[str, ...] = field(default=(), repr=False)
    photos: tuple[Path, ...] = field(default=(), repr=False)
    # Texte collé par l'élève.
    text: str = field(default="", repr=False)

    @property
    def key(self) -> str:
        """Voir `Course.key`. Un document seul a la même clé que s'il avait été ajouté seul.

        Raises:
            OSError: Un fichier a disparu.
        """
        others = [*self.spoken, *map(pdf_key, self.photos), *([self.text] if self.text else [])]
        if self.pdf is None:
            return text_key("\n\n".join(others))
        key = pdf_key(self.pdf)
        if not others:
            return key
        digest = hashlib.sha256("\n\n".join(others).encode()).hexdigest()
        return f"{key}{COMBINED_KEY_MARK}{digest}"


@dataclass
class _Photo:
    text: str
    explanation: str = ""

    @property
    def note(self) -> str:
        return with_note(self.text, self.explanation)


def course_from_documents(documents: CourseDocuments, cancelled: Event | None = None) -> Course:
    """Lit tout, et range ce qui a été dit et les photos à côté de la page dont ils parlent.

    Bloquant. Les photos sont montrées à l'IA : l'accord de l'élève doit être vérifié avant.

    Args:
        documents: Ce que l'élève a réuni.
        cancelled: Levé quand plus aucune image ne doit partir. Arrête aussi la lecture du PDF.

    Raises:
        PdfError: PDF qui ne donne pas son texte, ou lecture abandonnée.
        DocumentError: Photo illisible, ou qui n'apprend rien.
        AiError: L'IA n'a pas pu regarder une photo où rien n'est écrit.
        OSError: Un fichier a disparu.
    """
    key, cancelled = documents.key, cancelled or Event()
    # Une photo ne suit pas l'ordre du cours : chacune cherche sa page de son côté.
    alone = [[photo.note] for photo in _read_photos(documents.photos, cancelled)]
    spoken = [_marked(text) for text in documents.spoken if text]
    if documents.pdf is None:
        text = "\n".join(part for part in (documents.text, *map("\n".join, spoken)) if part)
        if not text:
            pages = tuple(photo for (photo,) in alone if photo)
            if not pages:
                raise DocumentError(_EMPTY_PHOTOS_TEXT)
            return Course(key, documents.title, pages)
        course = course_from_text(key, documents.title, text)
        return replace(course, pages=_placed(course.pages, alone))
    course = course_from_pdf(key, documents.pdf, cancelled)
    pasted = [line for line in documents.text.splitlines() if line.strip()]
    pages = _placed(course.pages, [pasted, *spoken, *alone])
    if max(map(len, pages)) <= _MAX_PAGE_CHARS:
        return replace(course, pages=pages)
    # Le professeur parle longtemps de chaque page : l'IA ne la lirait pas jusqu'au bout. Le cours
    # est redécoupé, et ses morceaux ne portent plus les numéros du PDF.
    explained = _with_schemas(documents.pdf, course.pages, cancelled)
    pages = _placed(explained, [pasted, *spoken, *alone])
    return course_from_text(key, course.title, "\n".join(page for page in pages if page))


def _marked(text: str) -> list[str]:
    """Paragraphes dits. La marque est sur la même ligne : seule, elle passerait pour un en-tête."""
    return [f"{SPOKEN_MARK} {line}" for line in text.splitlines() if line.strip()]


def _with_schemas(pdf: Path, pages: tuple[str, ...], cancelled: Event) -> tuple[str, ...]:
    """Les pages et leurs schémas expliqués, ou telles quelles si l'IA ne répond pas."""
    try:
        figures = figures_of(pdf)
        figures.explain(cancelled=cancelled)
    except (AiError, OSError) as error:
        logger.info("Schémas du cours non regardés : %s.", type(error).__name__)
        return pages
    return figures.added_to(pages)


# ─── Ranger à côté de la bonne page ──────────────────────────────────────────


def _placed(pages: tuple[str, ...], groups: Iterable[Sequence[str]]) -> tuple[str, ...]:
    """Ajoute à la fin de chaque page ce qui en parle.

    Args:
        pages: Pages du cours.
        groups: Suites de paragraphes. L'ordre d'une suite est celui du cours : son troisième
            paragraphe ne parle pas d'une page d'avant le deuxième.
    """
    # Ni la page de titre, ni le plan, ni les sources : ce qu'on y ajoute ne serait pas étudié.
    taught = [
        (number, set(terms_of(page))) for number, page in enumerate(taught_pages(pages)) if page
    ]
    added = list(pages)
    for paragraphs in groups:
        paragraphs = [paragraph for paragraph in paragraphs if paragraph]
        for paragraph, place in zip(paragraphs, _places(paragraphs, taught), strict=True):
            added[place] = f"{added[place]}\n{paragraph}".strip()
    return tuple(added)


def _places(paragraphs: Sequence[str], pages: Sequence[tuple[int, set[str]]]) -> list[int]:
    """Page de chaque paragraphe : la suite de pages, sans retour en arrière, aux mots les plus
    proches."""
    if not paragraphs:
        return []
    uses = Counter(term for _, terms in pages for term in terms)
    weights = {term: math.log(1 + len(pages) / count) for term, count in uses.items()}
    # Pour chaque page, le meilleur total si le paragraphe en cours s'y trouve.
    totals = [0.0] * len(pages)
    origins: list[list[int]] = []
    for paragraph in paragraphs:
        said = Counter(terms_of(paragraph))
        best_before, best = -math.inf, 0
        origin, reached = [], []
        for index, (_, terms) in enumerate(pages):
            if totals[index] - _MOVE_COST > best_before:
                best_before, best = totals[index] - _MOVE_COST, index
            stays = totals[index] >= best_before
            origin.append(index if stays else best)
            common = (
                weights[term] * min(n, _MAX_REPEATS) for term, n in said.items() if term in terms
            )
            reached.append((totals[index] if stays else best_before) + sum(common))
        totals = reached
        origins.append(origin)
    # Le premier paragraphe peut commencer n'importe où, sans rien coûter.
    last = max(range(len(totals)), key=totals.__getitem__)
    places = [last]
    for origin in reversed(origins[1:]):
        places.append(origin[places[-1]])
    return [pages[index][0] for index in reversed(places)]


# ─── Photos ──────────────────────────────────────────────────────────────────


def _read_photos(paths: Sequence[Path], cancelled: Event) -> list[_Photo]:
    """Ce qui est écrit sur chaque photo, et ce que l'IA y voit."""
    pictures = [_picture(path) for path in paths]
    found = [_Photo(text.strip()) for text in read_pictures(pictures)]
    drawings = [
        FigureDrawing(number, partial(drawn_in, picture))
        for number, picture in enumerate(pictures, start=1)
    ]
    if not drawings:
        return found
    try:
        explanations = explain_figures(drawings, [photo.text for photo in found], cancelled)
    except AiError as error:
        if any(len(photo.text) < _MIN_PHOTO_CHARS for photo in found):
            raise
        logger.info("Photos non regardées, leur texte suffit : %s.", error.problem)
        return found
    for number, explanation in explanations.items():
        photo = found[number - 1]
        photo.explanation = explanation
        if not explanation and len(_WORD.findall(photo.text)) < _MIN_PHOTO_WORDS:
            photo.text = ""
    return found


def _picture(path: Path) -> QImage:
    is_light = path.stat().st_size <= _MAX_PHOTO_BYTES
    picture = readable_picture(path.read_bytes(), room=_PHOTO_ROOM) if is_light else None
    if picture is None:
        raise DocumentError(_UNREADABLE_PHOTO_TEXT)
    return picture
