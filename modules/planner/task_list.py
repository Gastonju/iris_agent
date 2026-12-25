"""Les tâches de l'utilisateur : ce qu'il a à faire, ses devoirs et ses examens."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from uuid import uuid4

from modules.planner.planner_db import PlannerDb
from shared.task_kind import TaskKind


@dataclass(frozen=True)
class Task:
    """Une chose à faire. `due` est son dernier jour, ou le jour de l'examen."""

    id: int
    title: str = field(repr=False)
    kind: TaskKind
    due: date | None
    is_done: bool
    # Nom unique au monde, donné aux autres agendas : ils reconnaissent la tâche exportée deux fois.
    uid: str = field(default="", compare=False)


class TaskList:
    """Liste des tâches. Chaque méthode peut lever `sqlite3.Error` (disque plein, fichier abîmé)."""

    def __init__(self, db: PlannerDb) -> None:
        """Prépare la liste.

        Args:
            db: Fichier où elle est gardée.
        """
        self._db = db
        # Appelé après chaque changement : les agendas en ligne doivent suivre.
        self.on_changed: Callable[[], None] = lambda: None

    def all(self) -> tuple[Task, ...]:
        """Toutes les tâches, la plus urgente d'abord, celles sans date à la fin."""
        if not self._db.exists:
            return ()
        with self._db.connection() as connection:
            rows = connection.execute(
                "SELECT id, title, kind, due, is_done, uid FROM tasks ORDER BY due IS NULL, due, id"
            ).fetchall()
        return tuple(
            Task(number, title, TaskKind(kind), _day(due), bool(is_done), uid)
            for number, title, kind, due, is_done, uid in rows
        )

    def add(self, title: str, kind: TaskKind, due: date | None) -> None:
        """Ajoute une tâche."""
        with self._db.connection() as connection:
            connection.execute(
                "INSERT INTO tasks (uid, title, kind, due) VALUES (?, ?, ?, ?)",
                (f"{uuid4()}@iris-agent", title, kind, _text(due)),
            )
        self.on_changed()

    def change(self, task_id: int, title: str, kind: TaskKind, due: date | None) -> None:
        """Remplace le contenu d'une tâche."""
        with self._db.connection() as connection:
            connection.execute(
                "UPDATE tasks SET title = ?, kind = ?, due = ? WHERE id = ?",
                (title, kind, _text(due), task_id),
            )
        self.on_changed()

    def set_done(self, task_id: int, is_done: bool) -> None:
        """Coche ou décoche une tâche."""
        with self._db.connection() as connection:
            connection.execute("UPDATE tasks SET is_done = ? WHERE id = ?", (is_done, task_id))
        self.on_changed()

    def remove(self, task_id: int) -> None:
        """Supprime une tâche pour de bon. À n'appeler qu'après confirmation."""
        with self._db.connection() as connection:
            connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        self.on_changed()


def _text(day: date | None) -> str | None:
    return None if day is None else day.isoformat()


def _day(text: str | None) -> date | None:
    return None if text is None else date.fromisoformat(text)
