"""Le petit programme où Iris ouvre les PDF, à l'abri.

Iris le lance (`shared/pdf_program.py`), lui pose une question sur un fichier, et il s'arrête dès
qu'il a répondu. Il n'ouvre ni fenêtre ni port. Si le PDF est piégé, c'est lui que le système
arrête, pas Iris.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from threading import Lock, Thread

from PySide6.QtCore import QCoreApplication

from shared.pdf_answers import answer
from shared.pdf_program import LONGEST_READING_S
from shared.process_limits import limit_this_process

# Sans compter le fichier. Mesuré : 440 Mo pour un cours de 300 pages scannées, dans un fichier de
# 170 Mo.
_MOST_MEMORY = 1024 * 1024 * 1024
# Iris l'arrête bien avant. Quatre pages scannées se lisent à la fois, et leurs calculs
# s'additionnent.
_MOST_WORK_S = 2 * int(LONGEST_READING_S)
# Entre deux signes de vie.
_BEAT_S = 1.0


def main() -> None:
    """Répond à la seule question posée."""
    try:
        question = sys.stdin.buffer.read()
        asked = json.loads(question[: question.index(b"\n")])
        # Avant d'ouvrir le fichier.
        limit_this_process(_memory_for(asked["path"]), _MOST_WORK_S, asked["iris"])
        app = QCoreApplication(sys.argv[:1])
        is_answering = Lock()
        Thread(target=_beat, args=(is_answering,), daemon=True).start()
        reply = answer(question)
        # Pour de bon : un signe de vie couperait la réponse en deux.
        is_answering.acquire()
        sys.stdout.buffer.write(reply + b"\n")
        del app
    except Exception:
        # Iris installée : une erreur qui sort d'ici ouvrirait une fenêtre sur l'écran.
        sys.exit(1)


def _memory_for(path: str | None) -> int:
    """Mémoire permise. Qt garde les images d'un livre scanné : son poids s'ajoute, sans excès."""
    weight = Path(path).stat().st_size if path and Path(path).is_file() else 0
    return _MOST_MEMORY + min(weight, _MOST_MEMORY)


def _beat(is_answering: Lock) -> None:
    """Dit à Iris que la lecture avance. Dans un piège, Qt ne rend pas la main, et il se tait."""
    while True:
        time.sleep(_BEAT_S)
        with is_answering:
            os.write(sys.stdout.fileno(), b"\n")


if __name__ == "__main__":
    main()
