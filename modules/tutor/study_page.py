"""Trouve l'exercice en cours dans une page de cours, et le nom de cette page."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from modules.tutor.page import FIELD_MARK, AnswerField, Page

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
    r"|(?:Mozilla )?Firefox(?: [^-–—]*)?)\s*$",
    re.IGNORECASE,
)
# Site ou logiciel qui montre le document : son nom n'aide pas l'élève à reconnaître son cours.
_VIEWER_SUFFIX = re.compile(
    r"\s+[-–—|]\s+(?:Word|PowerPoint|OneNote|Adobe Acrobat.*|LibreOffice \w+|YouTube"
    r"|Google (?:Docs|Slides|Drive)|Wikip[ée]dia)\s*$",
    re.IGNORECASE,
)
_FILE_SUFFIX = re.compile(r"\.(pdf|docx?|odt|pptx?|odp|ipynb|html?)$", re.IGNORECASE)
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
    title = _VIEWER_SUFFIX.sub("", _BROWSER_SUFFIX.sub("", title)).strip()
    file_name = _FILE_SUFFIX.sub("", title)
    # Seul un nom de fichier s'écrit avec « _ » à la place des espaces.
    return title if file_name == title else " ".join(file_name.replace("_", " ").split())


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
