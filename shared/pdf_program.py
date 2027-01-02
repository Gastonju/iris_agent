"""Fait ouvrir un PDF par un petit programme à part, `iris_pdf.py`.

Un PDF de 2 Ko fabriqué exprès peut remplir la mémoire ou occuper le PC pendant des heures. Le
lecteur de PDF de Qt ne sait pas s'arrêter : il emporte le programme où il tourne. Ici, c'est le
petit programme qui tombe, et Iris répond que le fichier ne se lit pas.

Iris et lui se parlent en JSON, par l'entrée et la sortie du petit programme : le nom du fichier ne
se voit pas dans la liste des programmes ouverts, et rien n'est écrit sur le disque. Ce qu'il sait
faire est dans `pdf_answers.py`.
"""

from __future__ import annotations

import atexit
import json
import logging
import subprocess
import sys
import time
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from threading import Event, Lock
from typing import Any, TypeVar

from shared.pdf_text.pdf_file import PdfError, PdfProblem

logger = logging.getLogger(__name__)

READER_PROGRAM = "iris-pdf"
_SCRIPT = Path(__file__).resolve().parents[1] / "iris_pdf.py"
# Mesuré : un cours de 300 pages scannées prend une minute et demie sur un PC rapide.
LONGEST_COURSE_S = 300.0
# Le temps qu'un abandon met à arrêter le petit programme, au plus.
_GLANCE_S = 0.2
# Les petits programmes ouverts. Une seule porte pour en lancer un et pour les fermer tous : sans
# elle, une lecture qui attendait son tour en lancerait un pendant qu'Iris quitte.
_DOOR = Lock()
_readers: set[subprocess.Popen[bytes]] = set()
_is_quitting = Event()

_T = TypeVar("_T")


class PdfQuestion(StrEnum):
    """Ce qu'Iris demande au petit programme."""

    STATEMENT = "statement"
    TEXT = "text"
    FIGURES = "figures"
    DRAWINGS = "drawings"


def ask_pdf_program(
    question: PdfQuestion,
    pdf: Path | bytes,
    understand: Callable[[Any], _T],
    *,
    longest_s: float,
    cancelled: Event | None = None,
    **details: object,
) -> _T:
    """Pose une question sur un PDF. Bloquant : jamais sur le fil Qt.

    Args:
        question: Ce qu'il faut y lire.
        pdf: Fichier, ou son contenu.
        understand: Range la réponse. Une erreur de valeur, de type ou de clé la fait refuser.
        longest_s: Au-delà, le petit programme est arrêté.
        cancelled: Arrête le petit programme aussitôt. Déjà levé, rien n'est lancé.
        details: Ce qui précise la question, en JSON.

    Raises:
        PdfError: PDF illisible ou piégé, petit programme absent, ou lecture abandonnée.
    """
    is_file = isinstance(pdf, Path)
    header = {"question": question, "path": str(pdf) if is_file else None, **details}
    content = b"" if isinstance(pdf, Path) else pdf
    reply = _run(json.dumps(header).encode() + b"\n" + content, longest_s, cancelled or Event())
    try:
        found = json.loads(reply)
        if "problem" in found:
            raise PdfError(PdfProblem(found["problem"]))
        return understand(found)
    except (ValueError, TypeError, KeyError) as error:
        raise PdfError(PdfProblem.UNREADABLE) from error


def read_pdf_safely(
    pdf: Path | bytes, *, with_formulas: bool = True, cancelled: Event | None = None
) -> tuple[str, ...]:
    """Comme `read_pdf`, dans le petit programme : 300 pages et cinq minutes au plus.

    Args:
        pdf: Fichier à lire, ou son contenu.
        with_formulas: Remet les formules dans l'ordre, ce qui prend presque tout le temps.
        cancelled: Arrête la lecture.

    Raises:
        PdfError: Fichier absent, abîmé, protégé, sans texte, trop long ou piégé, petit programme
            absent, ou lecture abandonnée.
    """
    return ask_pdf_program(
        PdfQuestion.TEXT,
        pdf,
        lambda found: tuple(str(page) for page in found["pages"]),
        longest_s=LONGEST_COURSE_S,
        cancelled=cancelled,
        with_formulas=with_formulas,
    )


def _run(question: bytes, longest_s: float, cancelled: Event) -> bytes:
    """Lance le petit programme, et attend sa réponse. Il ne survit jamais à cette fonction."""
    reader = _start(cancelled)
    try:
        reply = _reply_of(reader, question, longest_s, cancelled)
    finally:
        reader.kill()
        reader.communicate()
        with _DOOR:
            _readers.discard(reader)
    if reader.returncode != 0:
        logger.warning("Le lecteur de PDF s'est arrêté : code %#x.", reader.returncode & 0xFFFFFFFF)
        raise PdfError(PdfProblem.UNREADABLE)
    return reply


def _start(cancelled: Event) -> subprocess.Popen[bytes]:
    program, script = Path(sys.executable), [str(_SCRIPT)]
    if getattr(sys, "frozen", False):
        # Iris installée : il est dans le même dossier qu'elle.
        program, script = program.with_name(READER_PROGRAM + program.suffix), []
    with _DOOR:
        if cancelled.is_set() or _is_quitting.is_set():
            raise PdfError(PdfProblem.UNREADABLE)
        try:
            reader = subprocess.Popen(
                [str(program), *script],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as error:
            # Un antivirus l'a peut-être retiré : le fichier, lui, n'y est pour rien.
            logger.warning("Le lecteur de PDF ne démarre pas : %s.", type(error).__name__)
            raise PdfError(PdfProblem.NO_READER) from error
        _readers.add(reader)
    return reader


@atexit.register
def _stop_all() -> None:
    """Iris quitte : aucun petit programme ne lui survit, et plus aucun ne démarre."""
    with _DOOR:
        _is_quitting.set()
        for reader in _readers:
            reader.kill()


def _reply_of(
    reader: subprocess.Popen[bytes], question: bytes, longest_s: float, cancelled: Event
) -> bytes:
    deadline = time.monotonic() + longest_s
    unsent: bytes | None = question
    while True:
        try:
            return reader.communicate(unsent, timeout=_GLANCE_S)[0]
        except subprocess.TimeoutExpired:
            # La question ne se donne qu'une fois.
            unsent = None
        if cancelled.is_set():
            raise PdfError(PdfProblem.UNREADABLE)
        if time.monotonic() > deadline:
            logger.warning("Lecture d'un PDF arrêtée au bout de %.0f s.", longest_s)
            raise PdfError(PdfProblem.TOO_LONG)
