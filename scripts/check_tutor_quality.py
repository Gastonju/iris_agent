"""Montre ce qu'Iris tire d'un cours, pour juger si c'est pertinent.

Usage :
    python scripts/check_tutor_quality.py                        (cours inventé, plein de pièges)
    python scripts/check_tutor_quality.py C:/chemin/cours.pdf
    python scripts/check_tutor_quality.py C:/chemin/cours.pdf --ai outline cards questions --from 15

Sans `--ai`, rien ne part sur Internet : le script montre seulement les lignes écartées. Avec
`--ai`, chaque mot ajouté coûte une demande du quota de Groq (4 000 à 7 000 jetons).
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtGui import QGuiApplication  # noqa: E402

from modules.tutor.course import Course, CoursePart, course_from_pdf, part_from  # noqa: E402
from modules.tutor.course_text import taught_pages  # noqa: E402
from modules.tutor.lesson import StudyMode  # noqa: E402
from modules.tutor.teacher import PLAIN_SIGNS, Teacher  # noqa: E402
from shared.ask_ai import AiError, Effort, ask_ai  # noqa: E402
from tests._noisy_course import DRESSING, PAGES  # noqa: E402

logger = logging.getLogger(__name__)


def _show_removed(course: Course) -> None:
    kept = taught_pages(course.pages)
    for number, (page, text) in enumerate(zip(course.pages, kept, strict=True), start=1):
        left = Counter(line.strip() for line in text.splitlines())
        removed = Counter(line.strip() for line in page.splitlines() if line.strip()) - left
        if removed:
            logger.info("Page %d, écarté : %s", number, " | ".join(removed))


def _outline(teacher: Teacher, course: Course, part: CoursePart) -> list[str]:
    lines: list[str] = []
    for theme in teacher.outline(course.title, part, []):
        lines += ["", f"# {theme.title} — {theme.goal}"]
        for idea in theme.ideas:
            lines += [
                f"- [{idea.kind}, p. {idea.page}] {idea.title} : {idea.text}",
                *([f"    formule : {idea.formula}"] if idea.formula else []),
                f"    question : {idea.question or '—'}",
                f"    cours : « {idea.source} »",
            ]
    return lines


def _cards(teacher: Teacher, course: Course, part: CoursePart) -> list[str]:
    deck = teacher.make_cards(course.title, part, [], [])
    return [
        f"Matière : {deck.subject}",
        *(f"- [p. {card.page}] {card.question}\n    {card.answer}" for card in deck.cards),
    ]


def _questions(teacher: Teacher, course: Course, part: CoursePart) -> list[str]:
    step = teacher.practise(StudyMode.PROGRESSIVE, course.title, [], [], part)
    return [f"- {step.question}"]


_CHECKS: dict[str, Callable[[Teacher, Course, CoursePart], list[str]]] = {
    "outline": _outline,
    "cards": _cards,
    "questions": _questions,
}


class _Recorder:
    """L'IA, en gardant sa réponse brute : elle montre ce qu'Iris a refusé."""

    def __init__(self) -> None:
        self.answer: dict[str, Any] = {}

    def __call__(
        self,
        rules: str,
        text: str,
        schema: dict[str, Any],
        *,
        max_tokens: int,
        effort: Effort = "medium",
    ) -> dict[str, Any]:
        self.answer = ask_ai(rules, text, schema, max_tokens=max_tokens, effort=effort)
        return self.answer


def _questions_in(answer: object) -> Iterator[tuple[str, str]]:
    """Chaque question d'une réponse brute, et la phrase qui doit la prouver."""
    if isinstance(answer, dict):
        if isinstance(answer.get("question"), str):
            yield answer["question"], str(answer.get("exact_quote", ""))
        for value in answer.values():
            yield from _questions_in(value)
    elif isinstance(answer, list):
        for value in answer:
            yield from _questions_in(value)


def _check(names: Sequence[str], course: Course, first: int, language: str) -> None:
    part = part_from(course, first)
    if part is None:
        logger.info("Rien à lire à partir de cette page.")
        return
    logger.info("Pages %d à %d, %d caractères.", part.first, part.last, len(part.text))
    for name in names:
        started = time.monotonic()
        try:
            ai = _Recorder()
            text = "\n".join(_CHECKS[name](Teacher(language, ai), course, part))
        except AiError as error:
            wait = "" if error.retry_after_s is None else f", attendre {error.retry_after_s:.0f} s"
            logger.info("\n=== %s : pas de réponse (%s%s)", name, error.problem, wait)
            continue
        logger.info("\n=== %s (%.0f s)\n%s", name, time.monotonic() - started, text)
        for question, proof in _questions_in(ai.answer):
            if question and " ".join(question.translate(PLAIN_SIGNS).split()) not in text:
                logger.info("Refusé par Iris : %s\n    preuve : « %s »", question, proof)
        if course.pages is PAGES:
            found = [word for word in DRESSING if word in text.split("cours : «")[0]]
            logger.info("Pièges tombés dedans : %s", ", ".join(found) or "aucun")


def main() -> None:
    """Lit le cours, puis montre ce qui en est écarté ou ce que l'IA en fait."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", nargs="?", type=Path, help="Cours, inventé par défaut.")
    parser.add_argument("--ai", nargs="+", choices=sorted(_CHECKS), default=[])
    parser.add_argument("--from", dest="first", type=int, default=1, help="Première page.")
    parser.add_argument("--language", choices=("fr", "en"), default="fr")
    args = parser.parse_args()
    # Lire un PDF demande Qt, même sans fenêtre.
    app = QGuiApplication(sys.argv[:1])
    course = Course("essai", "Statistique inférentielle", PAGES, is_numbered=True)
    if args.pdf is not None:
        course = course_from_pdf("essai", args.pdf)
    if args.ai:
        _check(args.ai, course, args.first, args.language)
    else:
        _show_removed(course)
    app.quit()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    main()
