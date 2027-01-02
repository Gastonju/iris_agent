"""Le petit programme où Iris lit les relevés en PDF, à l'abri (`shared/pdf_statement.py`).

Iris le lance, lui donne un fichier à lire, et il s'arrête dès qu'il a répondu. Il n'ouvre ni
fenêtre ni port. Si le PDF est piégé, c'est lui que le système arrête, pas Iris.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QCoreApplication

from shared.pdf_statement import MOST_MEMORY, MOST_WORK_S, answer
from shared.process_limits import limit_this_process


def main() -> None:
    """Répond à la seule question posée."""
    # Avant d'ouvrir le fichier.
    limit_this_process(MOST_MEMORY, MOST_WORK_S)
    app = QCoreApplication(sys.argv[:1])
    sys.stdout.buffer.write(answer(sys.stdin.buffer.read()))
    del app


if __name__ == "__main__":
    main()
