"""Reconnaît une page de cours et l'exercice en cours, sans rien envoyer nulle part."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from modules.tutor.page import FIELD_MARK, AnswerField, Page

# Un mot seul ne suffit pas : un article peut parler d'examen, un mail d'un exercice.
_MIN_CLUES = 2
_CLUES = tuple(
    re.compile(pattern, re.IGNORECASE | re.MULTILINE)
    for pattern in (
        # « ex. 3.14 » dans un cours en anglais, mais pas « par ex. 3 personnes ».
        r"\b(exercices?|exercises?)\b|\bex\.\s*\d+\.\d",
        r"\b(question|problème|problem)\s*(n°|#)?\s*\d",
        r"\b(chapitre|chapter|leçon|lesson)\s*(n°|#)?\s*\d",
        # En début de ligne : « au cours de » et « le cours de l'action » sont partout.
        r"^cours (de|d'|du|sur|en)\b|\blecture (notes|slides)\b|^lecture\s*(n°|#)?\s*\d",
        r"\b(TD|TP)\s*(n°)?\s*\d",
        r"\b(énoncé|corrigé|problem set|homework|devoir maison)\b",
        r"\b(théorème|theorem|démonstration|lemme|lemma|corollaire|corollary)\b",
        r"\b(ta|votre|your) (réponse|answer)\b",
        r"\b(QCM|quiz|partiel|annales)\b",
        r"\b(révisions?|programme de (seconde|première|terminale))\b",
        r"\b(syllabus|ECTS|semestre|semester|licence \d|learning (objectives|outcomes)"
        r"|objectifs (d'apprentissage|pédagogiques))\b",
    )
)
# Le nom d'un fichier suffit souvent : « QE_Macro_Lecture_chapter4_2026.pdf », « TD3-corrige.pdf ».
# Un seul exercice doit être numéroté : « exercice 2025 » est une année de comptes.
_FILE_NAME = re.compile(r"([^\\/]+)\.(?:pdf|docx?|odt|pptx?)\b", re.IGNORECASE)
_COURSE_FILE = re.compile(
    r"\b(cours|lectures?|lesson|leçon|polycopié|poly|syllabus|corrig[ée]|[ée]noncé|annales|quiz"
    r"|exercices|exercises|homework|pset|problem set|midterm|r[ée]visions|study guide"
    r"|(exercice|exercise|chapitre|chapter|chap|ch|leçon|td|tp|cm|exam|s[ée]ance)\s*\d{1,2})\b",
    re.IGNORECASE,
)
# Ce qui sépare les mots d'un nom de fichier : ponctuation, « MacroLecture », « chapter4 ».
_WORD_BREAK = re.compile(r"[\W_]+|(?<=[a-zà-ÿ])(?=[A-Z])|(?<=[^\W\d_])(?=\d)")
_STUDY_SITES = re.compile(
    r"\b(khan academy|coursera|openclassrooms|leetcode|moodle|edx|udemy|quizlet|brilliant"
    r"|kartable|codewars|hackerrank)\b",
    re.IGNORECASE,
)
# Des messages personnels, qui peuvent aussi parler d'un cours.
_MESSAGING_SITES = re.compile(
    r"\b(gmail|outlook|courrier|proton mail|yahoo mail|messenger|whatsapp|telegram|discord|slack"
    r"|teams)\b",
    re.IGNORECASE,
)

_NUMBERED = r"^[^\w\n]{0,3}(?:%s)\s*(?:n°|no\.?|#)?\s*\d{1,3}(?!\d)(?:[.-]\d+)*"
# Un exercice contient souvent plusieurs questions : il passe d'abord.
_HEADERS = tuple(
    re.compile(_NUMBERED % words, re.IGNORECASE | re.MULTILINE)
    for words in ("exercice|exercise|exo|problème|problem", "question")
)
_MAX_EXERCISE_CHARS = 4000
_BLANK = "____"

_BROWSER_SUFFIX = re.compile(
    r"\s+[-–—]\s+(?:(?:[^-–—]+\s+-\s+)?Microsoft\W+Edge|Google Chrome|Brave|Vivaldi|Opera"
    r"|(?:Mozilla )?Firefox(?: [^-–—]*)?|Word|Adobe Acrobat.*|LibreOffice \w+)\s*$",
    re.IGNORECASE,
)
_FILE_SUFFIX = re.compile(r"\.(pdf|docx?|odt|pptx?|html?)$", re.IGNORECASE)
_UNREAD_COUNT = re.compile(r"^\(\d+\+?\)\s*")


@dataclass(frozen=True)
class Exercise:
    """Un exercice de la page, ou la page entière s'il n'y en a pas de numéroté."""

    # « Exercice 1 », ou le titre de la page.
    name: str
    text: str = field(repr=False)
    fields: tuple[AnswerField, ...] = ()
    # Faux pour un simple texte de cours : il n'y a rien à y résoudre.
    is_solvable: bool = True

    def statement(self) -> str:
        """Énoncé sans ce que l'élève a écrit."""
        return self.text.replace(FIELD_MARK, _BLANK)

    def with_answers(self) -> str:
        """Énoncé avec les réponses de l'élève à leur place."""
        pieces = self.text.split(FIELD_MARK)
        answers = [f"[{answer.value or _BLANK}]" for answer in self.fields]
        return "".join(
            piece + (answers[index] if index < len(answers) else "")
            for index, piece in enumerate(pieces)
        )


def page_title(window_title: str) -> str:
    """Titre de la page, sans le nom du navigateur ni celui du profil."""
    title = _UNREAD_COUNT.sub("", window_title.replace("\u200b", ""))
    title = _BROWSER_SUFFIX.sub("", title).strip()
    file_name = _FILE_SUFFIX.sub("", title)
    # Seul un nom de fichier s'écrit avec « _ » à la place des espaces.
    return title if file_name == title else " ".join(file_name.replace("_", " ").split())


def is_course_file(window_title: str) -> bool:
    """Cette fenêtre montre un document dont le nom annonce un cours."""
    file = _FILE_NAME.search(window_title)
    return file is not None and bool(_COURSE_FILE.search(_WORD_BREAK.sub(" ", file.group(1))))


def is_study_page(page: Page) -> bool:
    """Cette page est un cours, un exercice ou un sujet."""
    if _MESSAGING_SITES.search(page.title):
        return False
    if _STUDY_SITES.search(page.title):
        return True
    content = f"{page.title}\n{page.text}"
    return sum(clue.search(content) is not None for clue in _CLUES) >= _MIN_CLUES


def current_exercise(page: Page) -> Exercise:
    """Exercice où se trouve l'élève : celui qu'il remplit, sinon celui qu'il voit."""
    blocks = _exercise_blocks(page.text)
    if not blocks:
        text = page.text[:_MAX_EXERCISE_CHARS]
        fields = page.fields[: text.count(FIELD_MARK)]
        return Exercise(page_title(page.title), text, fields, is_solvable=bool(fields))
    position = _position_of_the_student(page, [start for start, _ in blocks])
    start, end = next((block for block in reversed(blocks) if block[0] <= position), blocks[0])
    text = page.text[start:end].strip()[:_MAX_EXERCISE_CHARS]
    first = page.text.count(FIELD_MARK, 0, start)
    header = next(match for pattern in _HEADERS if (match := pattern.match(text)))
    return Exercise(
        " ".join(header.group().split()),
        text,
        page.fields[first : first + text.count(FIELD_MARK)],
    )


def _exercise_blocks(text: str) -> list[tuple[int, int]]:
    """Début et fin de chaque exercice numéroté."""
    for pattern in _HEADERS:
        starts = [match.start() for match in pattern.finditer(text)]
        if starts:
            return list(zip(starts, [*starts[1:], len(text)], strict=True))
    return []


def _position_of_the_student(page: Page, starts: list[int]) -> int:
    marks = [match.start() for match in re.finditer(FIELD_MARK, page.text)]
    for mark, answer in zip(marks, page.fields, strict=False):
        if answer.has_focus:
            return mark
    first_seen, last_seen = page.visible
    # Le premier exercice dont on voit le début, sinon celui qui occupe tout l'écran.
    return next((start for start in starts if first_seen <= start < last_seen), first_seen)
