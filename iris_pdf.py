"""Le petit programme où Iris ouvre les relevés et les cours en PDF, à l'abri.

Iris le lance (`shared/pdf_program.py`), lui pose une question sur un fichier, et il s'arrête dès
qu'il a répondu. Il n'ouvre ni fenêtre ni port. Si le PDF est piégé, c'est lui que le système
arrête, pas Iris.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QCoreApplication

from shared.pdf_answers import answer
from shared.pdf_program import LONGEST_COURSE_S
from shared.process_limits import limit_this_process

# Mesuré : 440 Mo pour un cours de 300 pages scannées, dans un fichier de 170 Mo. Un fichier plus
# lourd en demande davantage.
_MOST_MEMORY = 1024 * 1024 * 1024
# Iris l'arrête à temps. Ceci ne sert que si elle a été fermée de force avant lui ; quatre pages
# scannées se lisent à la fois, et leurs calculs s'additionnent.
_MOST_WORK_S = 2 * int(LONGEST_COURSE_S)


def main() -> None:
    """Répond à la seule question posée."""
    try:
        # Avant d'ouvrir le fichier.
        limit_this_process(_MOST_MEMORY, _MOST_WORK_S)
        app = QCoreApplication(sys.argv[:1])
        sys.stdout.buffer.write(answer(sys.stdin.buffer.read()))
        del app
    except Exception:
        # Iris installée : une erreur qui sort d'ici ouvrirait une fenêtre sur l'écran.
        sys.exit(1)


if __name__ == "__main__":
    main()
