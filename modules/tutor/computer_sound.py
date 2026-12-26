"""Son que joue l'ordinateur : une vidéo de cours, dans n'importe quel navigateur.

Windows : `windows_computer_sound.py`. Linux et macOS : pas encore implémenté.
"""

from __future__ import annotations

import logging
import platform
from threading import Event, Thread

from modules.tutor.sound_queue import SoundQueue

logger = logging.getLogger(__name__)


def can_listen_to_computer() -> bool:
    """Iris sait écouter ce que joue cet ordinateur."""
    return platform.system() == "Windows"


class ComputerSound:
    """Voir `SoundSource`. Rien n'est écouté avant `start`, ni après `stop`."""

    duration_s = 0.0

    def __init__(self) -> None:
        """Prépare l'écoute, arrêtée."""
        self._stopped = Event()

    def start(self, queue: SoundQueue) -> None:
        """Voir `SoundSource.start`."""
        Thread(target=self._run, args=(queue,), name="computer-sound", daemon=True).start()

    def stop(self) -> None:
        """Voir `SoundSource.stop`. Le fil termine la file en s'arrêtant."""
        self._stopped.set()

    def _run(self, queue: SoundQueue) -> None:
        from modules.tutor.windows_computer_sound import listen

        try:
            listen(queue.add, self._stopped)
        except OSError as error:
            logger.warning("Le son de l'ordinateur n'a pas pu être écouté : %s.", error)
            queue.end(failed=True)
        else:
            queue.end()
