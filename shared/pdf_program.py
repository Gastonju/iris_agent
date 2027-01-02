"""Fait ouvrir un PDF par un petit programme à part, `iris_pdf.py`.

Un PDF de 2 Ko fabriqué exprès peut remplir la mémoire ou occuper le PC pendant des heures. Le
lecteur de PDF de Qt ne sait pas s'arrêter : il emporte le programme où il tourne. Ici, c'est le
petit programme qui tombe, et Iris répond que le fichier ne se lit pas.

Iris et lui se parlent en JSON, par l'entrée et la sortie du petit programme : le nom du fichier ne
se voit pas dans la liste des programmes ouverts, et rien n'est écrit sur le disque. Ce qu'il sait
faire est dans `pdf_answers.py`.

Pendant qu'il travaille, il envoie une ligne vide par seconde. Pris dans un piège, il ne le peut
plus : son silence le distingue d'un long document sur un PC lent.
"""

from __future__ import annotations

import atexit
import json
import logging
import os
import subprocess
import sys
from collections.abc import Callable
from contextlib import suppress
from enum import StrEnum
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event, Lock, Thread
from typing import IO, Any, TypeVar, cast

from shared.pdf_text.pdf_file import PdfError, PdfProblem
from shared.process_limits import tie_to_this_process

logger = logging.getLogger(__name__)

READER_PROGRAM = "iris-pdf"
_SCRIPT = Path(__file__).resolve().parents[1] / "iris_pdf.py"
# Sans un signe de vie pendant ce temps, il est pris dans un piège. Mesuré sur des documents
# honnêtes : 4 s au plus, 13 s pour la même page sur un PC ralenti.
_LONGEST_SILENCE_S = 60.0
# Même s'il avance. Mesuré : un cours de 300 pages scannées prend une minute et demie sur un PC
# rapide, et un PC lent peut mettre dix fois plus.
LONGEST_READING_S = 30 * 60.0
# Le temps qu'un abandon met à arrêter le petit programme, au plus.
_GLANCE_S = 0.2
# Sa sortie fermée, il n'a plus qu'à finir de s'arrêter.
_LAST_BREATH_S = 5.0
# Les petits programmes ouverts. Une seule porte pour en lancer un et pour les fermer tous : sans
# elle, une lecture qui attendait son tour en lancerait un pendant qu'Iris quitte.
_DOOR = Lock()
# Avec ce qui lie chacun à Iris, à garder tant qu'il travaille.
_readers: dict[subprocess.Popen[bytes], object] = {}
_is_quitting = Event()

_T = TypeVar("_T")


class PdfQuestion(StrEnum):
    """Ce qu'Iris demande au petit programme."""

    STATEMENT = "statement"
    TEXT = "text"
    FIGURES = "figures"
    DRAWINGS = "drawings"
    PASSAGE = "passage"


def ask_pdf_program(
    question: PdfQuestion,
    pdf: Path | bytes,
    understand: Callable[[Any], _T],
    *,
    cancelled: Event | None = None,
    longest_s: float = LONGEST_READING_S,
    **details: object,
) -> _T:
    """Pose une question sur un PDF. Bloquant : jamais sur le fil Qt.

    Args:
        question: Ce qu'il faut y lire.
        pdf: Fichier, ou son contenu.
        understand: Range la réponse. Une erreur de valeur, de type ou de clé la fait refuser.
        cancelled: Arrête le petit programme aussitôt. Déjà levé, rien n'est lancé.
        longest_s: Au-delà, il est arrêté même s'il avance.
        details: Ce qui précise la question, en JSON.

    Raises:
        PdfError: PDF illisible ou piégé, petit programme absent, ou lecture abandonnée.
    """
    is_file = isinstance(pdf, Path)
    path = str(pdf) if is_file else None
    header = {"question": question, "path": path, "iris": os.getpid(), **details}
    content = b"" if isinstance(pdf, Path) else pdf
    reply = _run(json.dumps(header).encode() + b"\n" + content, cancelled or Event(), longest_s)
    try:
        found = json.loads(reply)
        if "problem" in found:
            raise PdfError(PdfProblem(found["problem"]))
        return understand(found)
    except (ValueError, TypeError, KeyError) as error:
        raise PdfError(PdfProblem.UNREADABLE) from error


def read_pdf_safely(
    pdf: Path | bytes,
    *,
    with_formulas: bool = True,
    every_page: bool = False,
    cancelled: Event | None = None,
) -> tuple[str, ...]:
    """Comme `read_pdf`, dans le petit programme.

    Args:
        pdf: Fichier à lire, ou son contenu.
        with_formulas: Remet les formules dans l'ordre, ce qui prend presque tout le temps.
        every_page: Lit aussi les pages au-delà de la trois-centième.
        cancelled: Arrête la lecture.

    Raises:
        PdfError: Fichier absent, abîmé, protégé, sans texte, trop long ou piégé, petit programme
            absent, ou lecture abandonnée.
    """
    return ask_pdf_program(
        PdfQuestion.TEXT,
        pdf,
        lambda found: tuple(str(page) for page in found["pages"]),
        cancelled=cancelled,
        with_formulas=with_formulas,
        every_page=every_page,
    )


def _run(question: bytes, cancelled: Event, longest_s: float) -> bytes:
    """Lance le petit programme, et attend sa réponse. Il ne survit jamais à cette fonction."""
    reader = _start(cancelled)
    try:
        reply = _reply_of(reader, question, cancelled, longest_s)
        if not reply:
            with suppress(subprocess.TimeoutExpired):
                reader.wait(_LAST_BREATH_S)
    finally:
        reader.kill()
        reader.wait()
        with _DOOR:
            del _readers[reader]
    if not reply:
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
        _readers[reader] = tie_to_this_process(reader.pid)
    return reader


@atexit.register
def _stop_all() -> None:
    """Iris quitte : aucun petit programme ne lui survit, et plus aucun ne démarre."""
    with _DOOR:
        _is_quitting.set()
        for reader in _readers:
            reader.kill()


def _reply_of(
    reader: subprocess.Popen[bytes], question: bytes, cancelled: Event, longest_s: float
) -> bytes:
    """Sa réponse, vide s'il s'est arrêté sans en donner."""
    lines: SimpleQueue[bytes] = SimpleQueue()
    to_reader, from_reader = cast(IO[bytes], reader.stdin), cast(IO[bytes], reader.stdout)
    # À part : il peut ne jamais lire sa question, ni rien répondre.
    Thread(target=_give, args=(to_reader, question), name="pdf-question", daemon=True).start()
    Thread(target=_hear, args=(from_reader, lines), name="pdf-reply", daemon=True).start()
    # Comptés en coups d'œil, pas à l'horloge : un PC mis en veille n'a pas attendu.
    waited = silence = 0.0
    while True:
        line = None
        with suppress(Empty):
            line = lines.get(timeout=_GLANCE_S)
        # Même si la réponse vient d'arriver : plus personne ne l'attend.
        if cancelled.is_set():
            raise PdfError(PdfProblem.UNREADABLE)
        if line is not None and (line.strip() or not line):
            return line
        waited += _GLANCE_S
        silence = silence + _GLANCE_S if line is None else 0.0
        if silence > _LONGEST_SILENCE_S or waited > longest_s:
            logger.warning("Lecture d'un PDF arrêtée au bout de %.0f s.", waited)
            raise PdfError(PdfProblem.TOO_LONG)


def _give(to_reader: IO[bytes], question: bytes) -> None:
    # Arrêté avant d'avoir tout lu : rien à faire de plus.
    with suppress(OSError), to_reader:
        to_reader.write(question)


def _hear(from_reader: IO[bytes], lines: SimpleQueue[bytes]) -> None:
    """Passe chaque ligne reçue, puis rien quand le petit programme s'est arrêté."""
    with from_reader:
        for line in from_reader:
            lines.put(line)
    lines.put(b"")
