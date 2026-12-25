"""Le calendrier d'Iris : agendas importés, et export des tâches."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from modules.planner.planner_db import PlannerDb
from modules.planner.task_list import TaskList
from shared.agenda import Agenda, Event


class PlannerCalendar:
    """Les évènements importés. Tout ce qui touche au fichier peut lever `sqlite3.Error`."""

    def __init__(self, db: PlannerDb, tasks: TaskList) -> None:
        """Prépare le calendrier.

        Args:
            db: Fichier où les agendas importés sont gardés.
            tasks: Tâches à exporter.
        """
        self._db, self._tasks = db, tasks

    def events(self, first: date, last: date) -> tuple[Event, ...]:
        """Évènements qui touchent la période, du premier au dernier jour compris."""
        if not self._db.exists:
            return ()
        with self._db.connection() as connection:
            rows = connection.execute(
                "SELECT title, place, starts, ends, is_all_day FROM events"
                " WHERE starts < ? AND ends >= ? ORDER BY starts, ends, title",
                ((last + timedelta(days=1)).isoformat(), first.isoformat()),
            ).fetchall()
        return tuple(
            Event(
                title,
                place,
                datetime.fromisoformat(starts),
                datetime.fromisoformat(ends),
                bool(is_all_day),
            )
            for title, place, starts, ends, is_all_day in rows
        )

    def agendas(self) -> tuple[tuple[str, int], ...]:
        """Nom et nombre d'évènements de chaque agenda importé."""
        if not self._db.exists:
            return ()
        with self._db.connection() as connection:
            rows = connection.execute(
                "SELECT agenda, COUNT(*) FROM events GROUP BY agenda ORDER BY agenda"
            ).fetchall()
        return tuple((name, count) for name, count in rows)

    def read_file(self, path: Path) -> tuple[Agenda, ...]:
        """Lit un fichier d'agenda, sans rien enregistrer. Peut durer plusieurs secondes.

        Raises:
            OSError: Le fichier ne s'ouvre pas.
            ValueError: Ce n'est pas un agenda, ou il est trop gros.
        """
        # Chargé ici : ses bibliothèques retarderaient d'une demi-seconde le démarrage d'Iris.
        from modules.planner.calendar_file import read_agendas

        own_uids = {task.uid for task in self._tasks.all()}
        return read_agendas(path, date.today(), own_uids)

    def keep(self, agenda: Agenda) -> None:
        """Enregistre un agenda, à la place de celui du même nom."""
        rows = [
            (agenda.name, e.title, e.place, e.starts.isoformat(), e.ends.isoformat(), e.is_all_day)
            for e in agenda.events
        ]
        with self._db.connection() as connection:
            connection.execute("DELETE FROM events WHERE agenda = ?", (agenda.name,))
            connection.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)", rows)

    def remove(self, name: str) -> None:
        """Retire un agenda importé. À n'appeler qu'après confirmation."""
        with self._db.connection() as connection:
            connection.execute("DELETE FROM events WHERE agenda = ?", (name,))

    def export(self, path: Path) -> int:
        """Écrit les tâches datées qui restent à faire dans un fichier .ics.

        Returns:
            Leur nombre. À 0, aucun fichier n'est créé.

        Raises:
            OSError: Le fichier ne peut pas être écrit.
        """
        from modules.planner.calendar_file import write_tasks

        return write_tasks(path, self._tasks.all(), datetime.now().astimezone())
