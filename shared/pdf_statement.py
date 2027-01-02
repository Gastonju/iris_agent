"""Lit un relevé en PDF dans un petit programme à part, `iris_pdf.py`.

Un PDF de 2 Ko fabriqué exprès peut remplir la mémoire ou occuper le PC pendant des heures. Le
lecteur de PDF de Qt ne sait pas s'arrêter : il emporte le programme où il tourne. Ici, c'est le
petit programme qui tombe, et Iris répond que le fichier ne se lit pas.

Iris et lui se parlent en JSON, par l'entrée et la sortie du petit programme : le nom du fichier ne
se voit pas dans la liste des programmes ouverts, et rien n'est écrit sur le disque.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from shared.pdf_text.pdf_file import PdfError, PdfProblem, read_pdf
from shared.pdf_text.pdf_table import read_pdf_table
from shared.pdf_text.pdf_words import TooManyPagesError, pages_without_words
from shared.table_problem import FileProblem, TableFileError

logger = logging.getLogger(__name__)

READER_PROGRAM = "iris-pdf"
_SCRIPT = Path(__file__).resolve().parents[1] / "iris_pdf.py"
# Mesuré : 60 pages de 90 opérations prennent 36 s et 52 Mo ; des pages scannées à 600 points par
# pouce, 280 Mo.
_LONGEST_S = 120
MOST_MEMORY = 600 * 1024 * 1024
# Iris arrête le petit programme à temps. Ceci ne sert que si elle a été fermée avant lui ; quatre
# pages scannées se lisent à la fois, et leurs calculs s'additionnent.
MOST_WORK_S = 2 * _LONGEST_S
_MOST_PAGES = 60
_MOST_SIGNS = 1_000_000


@dataclass(frozen=True)
class PdfStatement:
    """Ce qu'un relevé en PDF contient."""

    rows: list[list[str]] = field(repr=False)
    # Pages faites d'une image, à partir de 1 : leurs opérations manquent dans `rows`.
    unread_pages: tuple[int, ...] = ()


def read_pdf_statement(path: Path, today: date | None) -> PdfStatement:
    """Lit un relevé en PDF. Bloquant, deux minutes au plus : jamais sur le fil Qt.

    Args:
        path: Le PDF.
        today: Pour un relevé de compte, la date du jour : ses colonnes sont retrouvées, et ses
            pages illisibles nommées. Sans elle, chaque ligne est un seul texte.

    Raises:
        TableFileError: Il est trop long, protégé, abîmé, fait d'images, ou piégé.
    """
    asked = {"path": str(path), "today": None if today is None else today.isoformat()}
    reply = _ask(json.dumps(asked).encode())
    try:
        found = json.loads(reply)
        if "problem" in found:
            raise TableFileError(FileProblem(found["problem"]))
        rows = [[str(cell) for cell in row] for row in found["rows"]]
        return PdfStatement(rows, tuple(int(page) for page in found["unread_pages"]))
    except (ValueError, TypeError, KeyError) as error:
        raise TableFileError(FileProblem.UNREADABLE) from error


def answer(question: bytes) -> bytes:
    """Ce que le petit programme répond à `read_pdf_statement`."""
    asked = json.loads(question)
    today = None if asked["today"] is None else date.fromisoformat(asked["today"])
    reply: dict[str, object]
    try:
        found = _read(Path(asked["path"]), today)
        reply = {"rows": found.rows, "unread_pages": found.unread_pages}
    except TooManyPagesError:
        reply = {"problem": FileProblem.TOO_LONG}
    except PdfError as error:
        is_locked = error.problem is PdfProblem.PROTECTED
        reply = {"problem": FileProblem.PROTECTED if is_locked else FileProblem.UNREADABLE}
    return json.dumps(reply).encode()


def _ask(question: bytes) -> bytes:
    """Lance le petit programme, et attend sa réponse."""
    program, script = Path(sys.executable), [str(_SCRIPT)]
    if getattr(sys, "frozen", False):
        # Iris installée : il est dans le même dossier qu'elle.
        program, script = program.with_name(READER_PROGRAM + program.suffix), []
    try:
        done = subprocess.run(
            [str(program), *script],
            input=question,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=_LONGEST_S,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        logger.warning("Lecture d'un PDF arrêtée au bout de %s s.", _LONGEST_S)
        raise TableFileError(FileProblem.TOO_LONG) from None
    except OSError as error:
        logger.warning("Le lecteur de PDF ne démarre pas : %s.", type(error).__name__)
        raise TableFileError(FileProblem.UNREADABLE) from error
    if done.returncode != 0:
        logger.warning("Le lecteur de PDF s'est arrêté : code %#x.", done.returncode & 0xFFFFFFFF)
        raise TableFileError(FileProblem.UNREADABLE)
    return done.stdout


def _read(path: Path, today: date | None) -> PdfStatement:
    if today is not None:
        return PdfStatement(read_pdf_table(path, today, _MOST_PAGES), pages_without_words(path))
    pages = read_pdf(path, with_formulas=False, max_pages=_MOST_PAGES + 1)
    if len(pages) > _MOST_PAGES or sum(map(len, pages)) > _MOST_SIGNS:
        raise TooManyPagesError
    return PdfStatement([[line] for page in pages for line in page.splitlines() if line.strip()])
