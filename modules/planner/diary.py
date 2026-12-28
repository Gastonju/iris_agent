"""Ce qu'un autre module peut ajouter à l'agenda et à « À faire », sur un clic de la personne.

`main.py` le donne à qui en a besoin : les deux modules ne se connaissent pas.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from datetime import date

from modules.planner.agenda_sync import AgendaSync
from modules.planner.task_list import TaskList
from shared.agenda import Event, Saved
from shared.task_kind import TaskKind

logger = logging.getLogger(__name__)


class PlannerDiary:
    """L'agenda et la liste des tâches, en ajout seulement."""

    def __init__(self, agenda: AgendaSync, tasks: TaskList) -> None:
        """Relie les deux.

        Args:
            agenda: Où vont les évènements, dans le compte connecté ou dans Iris.
            tasks: Où vont les tâches.
        """
        self._agenda, self._tasks = agenda, tasks

    def add_event(self, event: Event, on_saved: Callable[[Saved], None]) -> None:
        """Voir `AgendaSync.add_event`."""
        self._agenda.add_event(event, on_saved)

    def add_task(self, title: str, kind: TaskKind, due: date | None) -> bool:
        """Ajoute une tâche. Rend faux si elle n'a pas pu être enregistrée."""
        try:
            self._tasks.add(title, kind, due)
        except sqlite3.Error as error:
            logger.warning("Tâche non enregistrée : %s.", type(error).__name__)
            return False
        return True
