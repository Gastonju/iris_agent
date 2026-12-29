"""Le calendrier d'Iris : agendas importés ou lus en ligne, évènements ajoutés, et export."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from pathlib import Path

from modules.planner.planner_db import PlannerDb
from modules.planner.task_list import TaskList
from shared.agenda import FILE_ACCOUNT, OWN_AGENDA, Agenda, Event, EventKey

# « Compte » des agendas importés d'un fichier.
_FILES = ""
# Un seul exemplaire de chaque évènement : un agenda partagé entre deux comptes arrive deux fois.
# `MAX` garde celui dont le changement va le plus loin : la réunion que l'utilisateur organise avant
# l'invitation reçue sur un autre de ses comptes, puis un compte avant un fichier importé.
_READ_ONLY, _IN_FILE, _IN_ACCOUNT, _TELLS_GUESTS = range(4)
_EVENTS_SQL = """
    SELECT title, place, starts, ends, is_all_day, account, calendar_id, event_id, MAX(reach)
    FROM (
        SELECT title, place, starts, ends, is_all_day,
            ? AS account, agenda AS calendar_id, '' AS event_id, ? AS reach
        FROM events WHERE account = ?
        UNION ALL
        SELECT title, place, starts, ends, is_all_day,
            account, calendar_id, event_id,
            CASE
                WHEN event_id = '' THEN ?
                WHEN (account, calendar_id, event_id) IN
                    (SELECT account, calendar_id, event_id FROM online_meetings) THEN ?
                ELSE ?
            END AS reach
        FROM online_events
    )
    WHERE starts < ? AND ends >= ?
    GROUP BY title, place, starts, ends, is_all_day
    ORDER BY starts, ends, title
"""


class PlannerCalendar:
    """Évènements importés ou lus en ligne. Toute méthode peut lever `sqlite3.Error`."""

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
                _EVENTS_SQL,
                (
                    FILE_ACCOUNT,
                    _IN_FILE,
                    _FILES,
                    _READ_ONLY,
                    _TELLS_GUESTS,
                    _IN_ACCOUNT,
                    (last + timedelta(days=1)).isoformat(),
                    first.isoformat(),
                ),
            ).fetchall()
        return tuple(
            Event(
                title,
                place,
                datetime.fromisoformat(starts),
                datetime.fromisoformat(ends),
                bool(is_all_day),
                None if reach == _READ_ONLY else EventKey(calendar_id, event_id, account),
                reach == _TELLS_GUESTS,
            )
            for (
                title,
                place,
                starts,
                ends,
                is_all_day,
                account,
                calendar_id,
                event_id,
                reach,
            ) in rows
        )

    def agendas(self) -> tuple[tuple[str, int], ...]:
        """Nom et nombre d'évènements de chaque agenda importé d'un fichier."""
        if not self._db.exists:
            return ()
        with self._db.connection() as connection:
            rows = connection.execute(
                "SELECT agenda, COUNT(*) FROM events WHERE account = ?"
                " GROUP BY agenda ORDER BY agenda",
                (_FILES,),
            ).fetchall()
        return tuple((name, count) for name, count in rows)

    def read_file(self, path: Path) -> tuple[Agenda, ...]:
        """Lit un fichier d'agenda, sans rien enregistrer. Peut durer plusieurs secondes.

        Raises:
            OSError: Le fichier ne s'ouvre pas.
            ValueError: Ce n'est pas un agenda, ou il est trop gros.
        """
        # Chargé ici : ses bibliothèques retarderaient d'une demi-seconde le démarrage d'Iris.
        from modules.planner.calendar_file import read_agendas, uid_of

        own_uids = {task.uid for task in self._tasks.all()}
        own_uids |= {uid_of(event) for event in self._own_events()}
        return read_agendas(path, date.today(), own_uids)

    def keep(self, agenda: Agenda) -> None:
        """Enregistre un agenda lu dans un fichier, à la place de celui du même nom."""
        with self._db.connection() as connection:
            _delete_file(connection, agenda.name)
            _insert_file(connection, agenda.name, agenda.events)

    def remove(self, name: str) -> None:
        """Retire un agenda importé d'un fichier. À n'appeler qu'après confirmation."""
        with self._db.connection() as connection:
            _delete_file(connection, name)

    def keep_account(self, account: str, agendas: Sequence[Agenda]) -> None:
        """Remplace tout ce qui vient d'un compte en ligne. Aucun agenda : le compte est vidé.

        Un évènement ajouté dans Iris, puis retrouvé dans ce compte, ne reste que dans le compte.
        """
        if not agendas and not self._db.exists:
            return
        with self._db.connection() as connection:
            connection.execute("DELETE FROM online_events WHERE account = ?", (account,))
            connection.execute("DELETE FROM online_meetings WHERE account = ?", (account,))
            # Leur place avant qu'Iris sache les changer.
            connection.execute("DELETE FROM events WHERE account = ?", (account,))
            connection.executemany(
                "INSERT INTO online_events VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (account, *_key_columns(event), *_columns(event))
                    for agenda in agendas
                    for event in agenda.events
                ],
            )
            connection.executemany(
                "INSERT OR IGNORE INTO online_meetings VALUES (?, ?, ?)",
                [
                    (account, *_key_columns(event))
                    for agenda in agendas
                    for event in agenda.events
                    if event.key is not None and event.tells_guests
                ],
            )
            _drop_own_copies(connection, account)

    def add(self, event: Event, account: str = "") -> None:
        """Ajoute un évènement que l'utilisateur vient de demander.

        Args:
            event: Évènement. Dans un compte en ligne, il y est déjà et sa `key` le dit.
            account: Place de ce compte, dont la copie remplace celle d'Iris. Vide : l'évènement
                n'existe que dans Iris.
        """
        with self._db.connection() as connection:
            if account:
                _insert_online(connection, account, event)
                _drop_own_copies(connection, account)
            else:
                _insert_file(connection, OWN_AGENDA, [event])

    def replace_event(self, before: Event, after: Event | None) -> None:
        """Change un évènement dans Iris, ou l'en retire si `after` est `None`.

        Un compte en ligne n'en sait rien : voir `AgendaSync.change_event`.
        """
        key = before.key
        if key is None:
            raise ValueError("évènement en lecture seule")
        with self._db.connection() as connection:
            if key.account == FILE_ACCOUNT:
                # Sans numéro, par son contenu : ses doubles, montrés une seule fois, partent aussi.
                connection.execute(
                    "DELETE FROM events WHERE account = ? AND title = ? AND place = ?"
                    " AND starts = ? AND ends = ? AND is_all_day = ?",
                    (_FILES, *_columns(before)),
                )
                _insert_file(connection, key.calendar_id, [] if after is None else [after])
                return
            connection.execute(
                "DELETE FROM online_events WHERE account = ? AND calendar_id = ? AND event_id = ?",
                (key.account, key.calendar_id, key.event_id),
            )
            if after is not None:
                _insert_online(connection, key.account, after)

    def export(self, path: Path) -> int:
        """Écrit dans un fichier .ics les tâches datées à faire et les évènements ajoutés dans Iris.

        Returns:
            Leur nombre. À 0, aucun fichier n'est créé.

        Raises:
            OSError: Le fichier ne peut pas être écrit.
        """
        from modules.planner.calendar_file import write_dates

        now = datetime.now().astimezone()
        return write_dates(path, self._tasks.all(), self._own_events(), now)

    def _own_events(self) -> tuple[Event, ...]:
        """Évènements ajoutés dans Iris et qui n'existent que là, une seule fois chacun."""
        if not self._db.exists:
            return ()
        with self._db.connection() as connection:
            rows = connection.execute(
                "SELECT DISTINCT title, place, starts, ends, is_all_day FROM events"
                " WHERE account = ? AND agenda = ? ORDER BY starts, ends, title",
                (_FILES, OWN_AGENDA),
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


def _delete_file(connection: sqlite3.Connection, name: str) -> None:
    connection.execute("DELETE FROM events WHERE account = ? AND agenda = ?", (_FILES, name))


def _insert_file(connection: sqlite3.Connection, name: str, events: Sequence[Event]) -> None:
    connection.executemany(
        "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(_FILES, name, *_columns(event)) for event in events],
    )


def _insert_online(connection: sqlite3.Connection, account: str, event: Event) -> None:
    connection.execute(
        "INSERT INTO online_events VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (account, *_key_columns(event), *_columns(event)),
    )


def _drop_own_copies(connection: sqlite3.Connection, account: str) -> None:
    """Retire d'Iris les évènements que ce compte a aussi : supprimés là-bas, ils reviendraient.

    Sauf ceux d'un agenda en lecture seule : l'utilisateur n'y décide de rien.
    """
    connection.execute(
        "DELETE FROM events WHERE account = ? AND agenda = ?"
        " AND (title, place, starts, ends, is_all_day) IN"
        " (SELECT title, place, starts, ends, is_all_day FROM online_events"
        " WHERE account = ? AND event_id <> '')",
        (_FILES, OWN_AGENDA, account),
    )


def _key_columns(event: Event) -> tuple[str, str]:
    return ("", "") if event.key is None else (event.key.calendar_id, event.key.event_id)


def _columns(event: Event) -> tuple[str, str, str, str, bool]:
    return (
        event.title,
        event.place,
        event.starts.isoformat(),
        event.ends.isoformat(),
        event.is_all_day,
    )
