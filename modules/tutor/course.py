"""Cours de l'élève (PDF, texte collé, page web), découpé en parties assez courtes pour l'IA."""

from __future__ import annotations

import hashlib
import logging
import math
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from threading import Event, Lock

from modules.tutor.abbreviations import abbreviations
from modules.tutor.course_text import taught_pages
from shared.ask_ai import AiError
from shared.figure_explainer import MAX_WAIT_S
from shared.pdf_figures import figures_of
from shared.pdf_program import read_pdf_safely
from shared.pdf_text.pdf_file import PdfError, PdfProblem
from shared.pdf_text.pdf_formulas import without_shuffled_formulas
from shared.plain_text import plain
from shared.web_figures import web_figures
from shared.web_file import web_pdf

logger = logging.getLogger(__name__)

# Ce que l'IA lit en une fois. Avec les consignes et sa réponse, plus long dépasserait
# ce que Groq accepte par minute (8 000 jetons).
MAX_PART_CHARS = 7000
# Pour une question précise, quelques pages bien choisies valent mieux que beaucoup.
_MAX_ANSWER_PAGES_CHARS = 4000
# Un texte collé n'a pas de pages : on en fait des morceaux de cette taille.
_CHUNK_CHARS = 2500
_MAX_TITLE_CHARS = 80
# Entre la clé d'un PDF et l'empreinte des documents ajoutés à côté (voir `CourseDocuments.key`).
COMBINED_KEY_MARK = "|+"
_WEB_ADDRESS = re.compile(r"https?://", re.IGNORECASE)
_MIN_WORD_CHARS = 4
# « modèle » et « model », « technologie » et « technology » : même début, même mot.
_STEM_CHARS = 5
# À mots égaux, la page que l'élève étudie l'emporte.
_CURRENT_PART_WEIGHT = 1.5
_PDF_LOCK = Lock()
# Le dernier PDF lu : son chemin, sa date et sa taille, et son texte ou ce qui a empêché de le lire.
_last_pdf: dict[tuple[Path, int, int], tuple[str, ...] | PdfProblem] = {}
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
    # Son PDF, où regarder ses schémas : un fichier ou une adresse web. Vide pour un texte.
    pdf: str = field(default="", repr=False)


@dataclass(frozen=True)
class CoursePart:
    """Pages étudiées en une fois. `first` et `last` commencent à 1."""

    first: int
    last: int
    text: str = field(repr=False)
    # Sigles de ces pages, et leur sens trouvé dans tout le cours.
    abbreviations: Mapping[str, str] = field(default_factory=dict, repr=False)


def pdf_key(path: Path) -> str:
    """Reconnaît un PDF sans le lire : son nom et sa taille.

    Raises:
        OSError: Fichier disparu.
    """
    return f"{path.name}|{path.stat().st_size}"


def text_key(text: str) -> str:
    """Reconnaît un texte collé."""
    return hashlib.sha256(text.encode()).hexdigest()


def course_from_pdf(key: str, path: Path, cancelled: Event | None = None) -> Course:
    """Lit un PDF. Bloquant : voir `pdf_pages`."""
    title = " ".join(path.stem.replace("_", " ").split())
    pages = pdf_pages(path, cancelled)
    return Course(key, title[:_MAX_TITLE_CHARS], pages, is_numbered=True, pdf=str(path))


def pdf_pages(path: Path, cancelled: Event | None = None) -> tuple[str, ...]:
    """Texte d'un PDF, page par page. Retenu : Iris le lit dès que l'élève l'ajoute. Bloquant.

    Args:
        path: Le PDF.
        cancelled: Arrête la lecture.

    Raises:
        PdfError: PDF illisible, protégé, scanné, trop long ou piégé, ou lecture abandonnée.
        OSError: Fichier disparu.
    """
    state = path.stat()
    version = (path, state.st_mtime_ns, state.st_size)
    # L'élève crée son cours pendant qu'Iris lit encore : la seconde demande attend la première.
    with _PDF_LOCK:
        known = _last_pdf.pop(version, None)
        _last_pdf.clear()
        if isinstance(known, PdfProblem):
            # Il a déjà attendu. Un échec ne se répète qu'une fois : s'il insiste, Iris relit.
            raise PdfError(known)
        try:
            pages = known or read_pdf_safely(path, cancelled=cancelled)
        except PdfError as error:
            if cancelled is None or not cancelled.is_set():
                _last_pdf[version] = error.problem
            raise
        _last_pdf[version] = pages
        return pages


def course_from_web(title: str, text: str, address: str, cancelled: Event | None = None) -> Course:
    """Cours affiché par un navigateur, avec ses schémas si son site les donne. Bloquant.

    Args:
        title: Titre de la page.
        text: Son texte, tel que le navigateur le donne.
        address: Son adresse.
        cancelled: Levé quand plus aucune image ne doit partir. Arrête aussi la lecture.
    """
    try:
        pages = read_pdf_safely(_web_pdf(address), cancelled=cancelled)
    except (OSError, PdfError):
        # Une page ordinaire, ou un PDF que le site ne donne qu'au navigateur.
        figures = web_figures(address)
        try:
            figures.explain(cancelled=cancelled)
        except AiError as error:
            logger.info("Schémas de la page non regardés : %s.", error.problem)
        return course_from_text(title, title, *figures.added_to([text]))
    return Course(title, title[:_MAX_TITLE_CHARS], pages, is_numbered=True, pdf=address)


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
    """Pages à étudier à partir de la page `first`, `None` à la fin du cours.

    Sans l'habillage du cours (voir `taught_pages`) : l'IA en ferait des questions.
    """
    pages = list(enumerate(taught_pages(course.pages), start=1))[first - 1 :]
    pages = [(number, text) for number, text in pages if text]
    chosen = _fitting(pages, MAX_PART_CHARS)
    return _part(course, chosen)


def with_figures(
    course: Course,
    first: int,
    patience_s: float = MAX_WAIT_S,
    cancelled: Event | None = None,
) -> Course:
    """Le même cours, où l'IA a expliqué les schémas de la partie qui commence page `first`.

    Bloquant. Sans PDF ou sans réponse de l'IA, le cours reste tel quel : son texte suffit pour
    réviser.

    Args:
        course: Cours.
        first: Première page de la partie.
        patience_s: Temps à attendre que l'IA puisse regarder des images, au plus.
        cancelled: Levé quand plus aucune image ne doit partir.
    """
    part = part_from(course, first)
    if part is None or not course.pdf:
        return course
    try:
        pdf = _pdf_of(course)
        if pdf is None:
            return course
        figures = figures_of(pdf)
        pages = range(first, part.last + 1)
        figures.explain(pages, patience_s=patience_s, cancelled=cancelled)
    except (AiError, OSError) as error:
        logger.info("Schémas du cours non regardés : %s.", type(error).__name__)
        return course
    return replace(course, pages=figures.added_to(course.pages))


@lru_cache(maxsize=1)
def _web_pdf(address: str) -> bytes:
    """PDF d'un site, retenu : son texte est lu d'abord, puis ses schémas.

    Raises:
        OSError: Le site ne donne pas de PDF.
    """
    pdf = web_pdf(address)
    if pdf is None:
        raise FileNotFoundError
    return pdf


def _pdf_of(course: Course) -> Path | bytes | None:
    """PDF du cours, `None` si le fichier a changé.

    Raises:
        OSError: Fichier disparu, ou site qui ne le donne plus.
    """
    if _WEB_ADDRESS.match(course.pdf):
        return _web_pdf(course.pdf)
    path = Path(course.pdf)
    # Un fichier qui a changé n'a plus les pages du cours.
    return path if pdf_key(path) == course.key.partition(COMBINED_KEY_MARK)[0] else None


def pages_with(course: Course, numbers: Iterable[int]) -> CoursePart | None:
    """Pages demandées, dans l'ordre du cours. Les dernières manquent si tout ne tient pas."""
    wanted = [(n, course.pages[n - 1]) for n in sorted(set(numbers)) if 1 <= n <= len(course.pages)]
    chosen = _fitting([page for page in wanted if page[1]], _MAX_ANSWER_PAGES_CHARS)
    return _part(course, chosen)


def pages_around(course: Course, page: int) -> CoursePart | None:
    """Une page et ses voisines, pour expliquer ce qui en vient."""
    # La page d'abord : elle doit rester si tout ne tient pas. Puis surtout ce qui la précède,
    # où sont définis les mots et les lettres qu'elle emploie.
    order = (page + shift for shift in (0, -1, -2, 1, -3, -4, 2, -5, 3))
    near = [(n, course.pages[n - 1]) for n in order if 1 <= n <= len(course.pages)]
    chosen = sorted(_fitting([page for page in near if page[1]], _MAX_ANSWER_PAGES_CHARS))
    return _part(course, chosen)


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
    asked = set(terms_of(question))
    found = [Counter(term for term in terms_of(text) if term in asked) for text in course.pages]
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


def _part(course: Course, pages: Sequence[tuple[int, str]]) -> CoursePart | None:
    if not pages:
        return None
    text = _marked(pages)
    return CoursePart(pages[0][0], pages[-1][0], text, abbreviations(text, course.pages))


def _marked(pages: Sequence[tuple[int, str]]) -> str:
    return "\n\n".join(f"[Page {number}]\n{text}" for number, text in pages)


def terms_of(text: str) -> list[str]:
    """Mots de `text`, réduits à leur début, et ses notations : « k* », « G(E) », « IV »."""
    text = text.replace("^{*}", "*")
    words = re.findall(r"[^\W_]+", plain(text))
    stems = [word[:_STEM_CHARS] for word in words if len(word) >= _MIN_WORD_CHARS]
    return stems + _NOTATION.findall(text)
