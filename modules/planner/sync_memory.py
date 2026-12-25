"""Ce qu'Iris retient d'un compte en ligne : son agenda « Iris » et les tâches envoyées."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from modules.planner.planner_db import PlannerDb


@dataclass(frozen=True)
class SentTask:
    """Une tâche telle qu'elle a été envoyée. Un changement se voit par comparaison."""

    event_id: str = field(repr=False)
    title: str = field(repr=False)
    due: date


class SyncMemory:
    """Mémoire d'un compte. Tout peut lever `sqlite3.Error`."""

    def __init__(self, db: PlannerDb, account: str) -> None:
        """Prépare la mémoire.

        Args:
            db: Fichier du module.
            account: Compte concerné, le même après une déconnexion puis une reconnexion.
        """
        self._db, self._account = db, account

    @property
    def calendar_id(self) -> str | None:
        """Agenda « Iris » du compte, `None` s'il n'est pas encore créé."""
        with self._db.connection() as connection:
            row = connection.execute(
                "SELECT calendar_id FROM iris_calendars WHERE account = ?", (self._account,)
            ).fetchone()
        return None if row is None else str(row[0])

    @calendar_id.setter
    def calendar_id(self, calendar_id: str) -> None:
        with self._db.connection() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO iris_calendars VALUES (?, ?)", (self._account, calendar_id)
            )

    def forget_calendar(self) -> None:
        """Oublie l'agenda « Iris » et tout ce qui y a été envoyé."""
        with self._db.connection() as connection:
            connection.execute("DELETE FROM iris_calendars WHERE account = ?", (self._account,))
            connection.execute("DELETE FROM sent_tasks WHERE account = ?", (self._account,))

    def sent(self) -> dict[str, SentTask]:
        """Tâches envoyées, par nom unique."""
        with self._db.connection() as connection:
            rows = connection.execute(
                "SELECT uid, event_id, title, due FROM sent_tasks WHERE account = ?",
                (self._account,),
            ).fetchall()
        return {
            uid: SentTask(event_id, title, date.fromisoformat(due))
            for uid, event_id, title, due in rows
        }

    def remember(self, uid: str, sent: SentTask) -> None:
        """Retient qu'une tâche vient d'être envoyée."""
        with self._db.connection() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO sent_tasks VALUES (?, ?, ?, ?, ?)",
                (self._account, uid, sent.event_id, sent.title, sent.due.isoformat()),
            )

    def forget(self, uid: str) -> None:
        """Retient qu'une tâche n'est plus dans l'agenda en ligne."""
        with self._db.connection() as connection:
            connection.execute(
                "DELETE FROM sent_tasks WHERE account = ? AND uid = ?", (self._account, uid)
            )
