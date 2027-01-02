"""Trouve les exercices d'une page de cours, celui en cours, et le nom de cette page."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from threading import Event

from modules.tutor.page import FIELD_MARK, AnswerField, Page
from modules.tutor.study_signs import is_exercise_file
from shared.pdf_program import read_pdf_safely
from shared.pdf_text.pdf_file import PdfError

# Edge colle les lignes d'un PDF en ligne : « …of growthProblem 2. ». D'où la majuscule.
_LINE_START = r"(?:^[^\w\n]{0,3}|(?<=[\w.:;?!)])(?-i:(?=[A-Z])))"
_NUMBERED = _LINE_START + r"(?:%s)\s*(?:n°|no\.?|#)?\s*\d{1,3}(?!\d)(?:[.-]\d+)*"
# Un exercice contient souvent plusieurs questions : il passe d'abord.
_HEADERS = tuple(
    re.compile(_NUMBERED % words, re.IGNORECASE | re.MULTILINE)
    for words in ("exercice|exercise|exo|problème|problem", "question")
)
# « 3. », « 3) », « (R3) » : assez pour numéroter les exercices d'une feuille de TD, mais un cours
# numérote aussi son plan.
_BARE_NUMBER = re.compile(r"^[^\w\n]{0,2}([A-Z]?)(\d{1,2})[ \t]?[.):](?!\d)", re.MULTILINE)
# « Exercice 1 ........ 12 » : une ligne de sommaire.
_SUMMARY_LINE = re.compile(r"[^\n]*(?:\.{4}|…{2})")
# « a) », « ii. », « 2) » : les questions d'un même exercice.
_QUESTION = re.compile(r"^[^\w\n]{0,2}(?:[a-h]|[ivx]{1,4}|[IVX]{1,4}|\d)[ \t]?[.)]", re.MULTILINE)
_MAX_EXERCISE_CHARS = 6000
_MAX_HEADING_CHARS = 90
_MAX_INTRO_CHARS = 2500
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
    # Place dans le texte de la page.
    start: int = 0
    # PDF de cet ordinateur d'où vient l'exercice.
    pdf: Path | None = field(default=None, repr=False)
    # Début de la feuille, s'il faut l'avoir lu pour comprendre l'exercice.
    intro: str = field(default="", repr=False)

    @property
    def heading(self) -> str:
        """Début de l'énoncé, pour reconnaître l'exercice dans une liste."""
        first, second, *_ = (*self.text.replace(FIELD_MARK, _BLANK).splitlines(), "", "")
        # « Exercice 1 » seul sur sa ligne : la suivante en dit plus.
        is_name_only = len(first.strip()) <= len(self.name) + 1
        line = " ".join((f"{first} {second}" if is_name_only else first).split())
        if len(line) <= _MAX_HEADING_CHARS:
            return line
        return f"{line[: _MAX_HEADING_CHARS - 1].rstrip()}…"

    @property
    def has_several_questions(self) -> bool:
        """Réussir une question ne finit pas l'exercice."""
        # Pas la première ligne : « 3. » y est le numéro de l'exercice.
        return len(_QUESTION.findall(self.text.partition("\n")[2])) > 1

    def statement(self) -> str:
        """Énoncé sans ce que l'élève a écrit."""
        return self.text.replace(FIELD_MARK, _BLANK)

    def with_answers(self) -> str:
        """Énoncé avec les réponses de l'élève à leur place."""
        text = f"{self.intro}\n\n{self.text}" if self.intro else self.text
        pieces = text.split(FIELD_MARK)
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


def exercises_of(page: Page, cancelled: Event | None = None) -> tuple[Exercise, ...]:
    """Exercices numérotés de la page, dans l'ordre. Sans numéro, la page entière.

    Un PDF de cet ordinateur est lu dans son fichier : le navigateur n'en donne pas toujours
    toutes les pages, ni les retours à la ligne.

    Args:
        page: La page affichée.
        cancelled: Arrête la lecture du PDF.
    """
    if page.pdf is not None and (text := _text_of(page.pdf, cancelled)):
        page = replace(page, text=text, fields=())
    found, intro = _headers(page.text), ""
    if not found and is_exercise_file(page.title):
        found = _bare_numbers(page.text)
        # « (R3) Liste des stations » : la base de données est décrite en haut de la feuille.
        intro = page.text[: found[0][1]].strip()[-_MAX_INTRO_CHARS:] if found else ""
    if not found:
        text = page.text[:_MAX_EXERCISE_CHARS]
        fields = page.fields[: text.count(FIELD_MARK)]
        name = page_title(page.title)
        return (Exercise(name, text, fields, is_solvable=bool(fields), pdf=page.pdf),)
    ends = [start for _, start in found[1:]] + [len(page.text)]
    return tuple(
        _exercise(page, name, start, end, intro.replace(FIELD_MARK, _BLANK))
        for (name, start), end in zip(found, ends, strict=True)
    )


def current_exercise(page: Page, exercises: tuple[Exercise, ...]) -> Exercise:
    """Exercice où se trouve l'élève : celui qu'il remplit, sinon celui qu'il voit.

    Args:
        page: La page affichée.
        exercises: Ses exercices, voir `exercises_of`.
    """
    if page.pdf is not None:
        # Un navigateur ne dit pas quelle partie d'un PDF est à l'écran.
        return exercises[0]
    position = _position_of_the_student(page, [exercise.start for exercise in exercises])
    started = [exercise for exercise in exercises if exercise.start <= position]
    return started[-1] if started else exercises[0]


def as_written_in_pdf(exercise: Exercise, cancelled: Event | None = None) -> Exercise:
    """Le même exercice, lu dans son fichier : à l'écran, un navigateur mélange les formules.

    Bloquant : jamais sur le fil Qt.

    Args:
        exercise: L'exercice, tel que la page le montre.
        cancelled: Arrête la lecture.
    """
    if exercise.pdf is None:
        return exercise
    try:
        text = "\n".join(read_pdf_safely(exercise.pdf, cancelled=cancelled))
    except PdfError:
        return exercise
    written = exercises_of(Page(exercise.pdf.name, text))
    same = next((other for other in written if other.name == exercise.name), None)
    return exercise if same is None else replace(exercise, text=same.text, intro=same.intro)


def _text_of(pdf: Path, cancelled: Event | None) -> str:
    """Texte d'un PDF, vide s'il n'est pas lisible."""
    try:
        return _text_of_version(pdf, pdf.stat().st_mtime_ns, cancelled)
    except OSError:
        return ""


@lru_cache(maxsize=8)
def _text_of_version(pdf: Path, version: int, cancelled: Event | None) -> str:
    """Gardé en mémoire : les exercices de la page sont cherchés deux fois par seconde.

    `cancelled` compte aussi : ce qu'un Tutor éteint n'a pas fini de lire, le suivant le relit.
    """
    del version
    try:
        return "\n".join(read_pdf_safely(pdf, with_formulas=False, cancelled=cancelled))
    except PdfError:
        return ""


def _exercise(page: Page, name: str, start: int, end: int, intro: str) -> Exercise:
    text = page.text[start:end].strip()[:_MAX_EXERCISE_CHARS]
    first = page.text.count(FIELD_MARK, 0, start)
    fields = page.fields[first : first + text.count(FIELD_MARK)]
    return Exercise(name, text, fields, start=start, pdf=page.pdf, intro=intro)


def _headers(text: str) -> list[tuple[str, int]]:
    """Nom et début de chaque exercice. Chaque nom est différent."""
    for pattern in _HEADERS:
        matches = (match for match in pattern.finditer(text) if not _is_in_summary(match))
        if found := _named_once((" ".join(m.group().split()), m.start()) for m in matches):
            return found
    return []


def _is_in_summary(header: re.Match[str]) -> bool:
    return _SUMMARY_LINE.match(header.string, header.end()) is not None


def _named_once(headers: Iterator[tuple[str, int]]) -> list[tuple[str, int]]:
    """Un titre répété en haut de chaque page ne recommence pas l'exercice."""
    found: list[tuple[str, int]] = []
    counts: dict[str, int] = {}
    previous = ""
    for name, start in headers:
        if name == previous:
            continue
        previous = name
        counts[name] = counts.get(name, 0) + 1
        # Chaque chapitre a son « Exercice 1 ».
        found.append((name if counts[name] == 1 else f"{name} ({counts[name]})", start))
    return found


def _bare_numbers(text: str) -> list[tuple[str, int]]:
    """« 1. », « 2. »… dans l'ordre : les questions 1, 2, 3 d'un exercice sont ignorées."""
    found: list[tuple[str, int]] = []
    letter = ""
    for match in _BARE_NUMBER.finditer(text):
        if int(match[2]) != len(found) + 1 or (found and match[1] != letter):
            continue
        letter = match[1]
        found.append((f"Question {letter}{match[2]}", match.start()))
    return found if len(found) > 1 else []


def _position_of_the_student(page: Page, starts: list[int]) -> int:
    marks = [match.start() for match in re.finditer(FIELD_MARK, page.text)]
    for mark, answer in zip(marks, page.fields, strict=False):
        if answer.has_focus:
            return mark
    first_seen, last_seen = page.visible
    # Le premier exercice dont on voit le début, sinon celui qui occupe tout l'écran.
    return next((start for start in starts if first_seen <= start < last_seen), first_seen)
