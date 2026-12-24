"""Fil à part qui regarde la page de cours, de l'allumage à l'arrêt du Tutor."""

from __future__ import annotations

import logging
import queue
import threading
from collections.abc import Callable
from dataclasses import replace

from modules.tutor.companion import NOTHING, Companion, Sight
from modules.tutor.page import PageReader
from shared.module_status import ModuleStatus

logger = logging.getLogger(__name__)

_TICK_S = 0.5
_STOP_TIMEOUT_S = 5

CreateReader = Callable[[], PageReader | None]


class TutorSession:
    """Ne sert qu'une fois : rallumer le Tutor en crée une nouvelle."""

    def __init__(
        self,
        create_reader: CreateReader,
        *,
        on_status: Callable[[ModuleStatus], None],
        on_sight: Callable[[Sight], None],
    ) -> None:
        """Prépare la session, arrêtée jusqu'à `start`.

        Args:
            create_reader: Construit l'accès aux pages, dans le fil qui s'en servira.
            on_status: Prévenu, depuis le fil, que le suivi marche ou n'existe pas ici.
            on_sight: Prévenu, depuis le fil, de ce qu'il faut afficher.
        """
        self._create_reader = create_reader
        self._on_status = on_status
        self._on_sight = on_sight
        self._commands: queue.SimpleQueue[Callable[[Companion], None]] = queue.SimpleQueue()
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name="tutor", daemon=True)

    def start(self) -> None:
        """Démarre."""
        self._thread.start()

    def stop(self) -> None:
        """Arrête le fil."""
        self._stopping.set()
        if self._thread.is_alive():
            self._thread.join(_STOP_TIMEOUT_S)

    def post(self, command: Callable[[Companion], None]) -> None:
        """Fait exécuter `command` par le fil, seul à pouvoir toucher au suivi."""
        self._commands.put(command)

    def _run(self) -> None:
        reader = self._create_reader()
        if reader is None:
            logger.info("Le suivi des pages de cours n'existe pas encore sur ce système.")
            self._on_status(ModuleStatus.UNAVAILABLE)
            return
        self._on_status(ModuleStatus.RUNNING)
        companion = Companion(reader)
        shown = NOTHING
        while not self._stopping.wait(_TICK_S):
            while not self._commands.empty():
                self._commands.get()(companion)
            sight = companion.tick()
            # L'élève a cliqué pendant la lecture : ce relevé ignore encore son choix, et ferait
            # réapparaître ce qu'il vient de fermer.
            is_outdated = not self._commands.empty() and sight.attempt is None
            if sight != shown and not is_outdated:
                # Une réponse ne se signale qu'une fois.
                shown = replace(sight, attempt=None)
                self._on_sight(sight)
