"""Les tâches de l'utilisateur (SQLite local).

Fichier propre à ce module, créé à la première tâche. Pas encore chiffré, comme
les autres bases d'Iris. Rien ne quitte l'ordinateur.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from shared.app_paths import app_data_dir
from shared.task_kind import TaskKind

_DB_NAME = "planner.db"
_CREATE_TABLE_SQL = """
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        kind TEXT NOT NULL,
        due TEXT,
        is_done INTEGER NOT NULL DEFAULT 0
    )
"""


@dataclass(frozen=True)
class Task:
    """Une chose à faire. `due` est son dernier jour, ou le jour de l'examen."""

    id: int
    title: str = field(repr=False)
    kind: TaskKind
    due: date | None
    is_done: bool


class TaskList:
    """Liste des tâches. Chaque méthode peut lever `sqlite3.Error` (disque plein, fichier abîmé)."""

    def __init__(self, path: Path | None = None) -> None:
        """Prépare la liste, sans créer de fichier.

        Args:
            path: Fichier SQLite (dossier de données d'Iris par défaut).
        """
        self._chosen_path = path

    def all(self) -> tuple[Task, ...]:
        """Toutes les tâches, la plus urgente d'abord, celles sans date à la fin."""
        if not self._path.exists():
            return ()
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id, title, kind, due, is_done FROM tasks ORDER BY due IS NULL, due, id"
            ).fetchall()
        return tuple(
            Task(number, title, TaskKind(kind), _day(due), bool(is_done))
            for number, title, kind, due, is_done in rows
        )

    def add(self, title: str, kind: TaskKind, due: date | None) -> None:
        """Ajoute une tâche."""
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO tasks (title, kind, due) VALUES (?, ?, ?)", (title, kind, _text(due))
            )

    def change(self, task_id: int, title: str, kind: TaskKind, due: date | None) -> None:
        """Remplace le contenu d'une tâche."""
        with self._connection() as connection:
            connection.execute(
                "UPDATE tasks SET title = ?, kind = ?, due = ? WHERE id = ?",
                (title, kind, _text(due), task_id),
            )

    def set_done(self, task_id: int, is_done: bool) -> None:
        """Coche ou décoche une tâche."""
        with self._connection() as connection:
            connection.execute("UPDATE tasks SET is_done = ? WHERE id = ?", (is_done, task_id))

    def remove(self, task_id: int) -> None:
        """Supprime une tâche pour de bon. À n'appeler qu'après confirmation."""
        with self._connection() as connection:
            connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))

    @property
    def _path(self) -> Path:
        return self._chosen_path or app_data_dir() / _DB_NAME

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """Ouvre la base, enregistre à la fin, et la ferme toujours."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self._path)) as connection, connection:
            connection.execute(_CREATE_TABLE_SQL)
            yield connection


def _text(day: date | None) -> str | None:
    return None if day is None else day.isoformat()


def _day(text: str | None) -> date | None:
    return None if text is None else date.fromisoformat(text)
