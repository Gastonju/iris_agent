"""Fichier SQLite du module Planner : les tâches, les agendas, et ce qui a été envoyé en ligne.

Créé au premier ajout. Pas encore chiffré, comme les autres bases d'Iris. Les accès aux comptes
n'y sont jamais : ils vont dans le trousseau du système.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from shared.app_paths import app_data_dir

_DB_NAME = "planner.db"
_CREATE_TABLES_SQL = (
    """
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY,
        uid TEXT NOT NULL,
        title TEXT NOT NULL,
        kind TEXT NOT NULL,
        due TEXT,
        is_done INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS events (
        account TEXT NOT NULL,
        agenda TEXT NOT NULL,
        title TEXT NOT NULL,
        place TEXT NOT NULL,
        starts TEXT NOT NULL,
        ends TEXT NOT NULL,
        is_all_day INTEGER NOT NULL
    )
    """,
    # À part des agendas importés : ce qui vient d'un compte est relu et remplacé en entier.
    """
    CREATE TABLE IF NOT EXISTS online_events (
        account TEXT NOT NULL,
        calendar_id TEXT NOT NULL,
        event_id TEXT NOT NULL,
        title TEXT NOT NULL,
        place TEXT NOT NULL,
        starts TEXT NOT NULL,
        ends TEXT NOT NULL,
        is_all_day INTEGER NOT NULL
    )
    """,
    # Ceux d'`online_events` dont les invités reçoivent un mail à chaque changement.
    """
    CREATE TABLE IF NOT EXISTS online_meetings (
        account TEXT NOT NULL,
        calendar_id TEXT NOT NULL,
        event_id TEXT NOT NULL,
        PRIMARY KEY (account, calendar_id, event_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS iris_calendars (
        account TEXT PRIMARY KEY,
        calendar_id TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sent_tasks (
        account TEXT NOT NULL,
        uid TEXT NOT NULL,
        event_id TEXT NOT NULL,
        title TEXT NOT NULL,
        due TEXT NOT NULL,
        PRIMARY KEY (account, uid)
    )
    """,
)


class PlannerDb:
    """Accès au fichier. Tout peut lever `sqlite3.Error` (disque plein, fichier abîmé)."""

    def __init__(self, path: Path | None = None) -> None:
        """Prépare l'accès, sans créer de fichier.

        Args:
            path: Fichier SQLite (dossier de données d'Iris par défaut).
        """
        self._chosen_path = path

    @property
    def exists(self) -> bool:
        """Faux tant que rien n'a été enregistré."""
        return self._path.exists()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Ouvre le fichier, enregistre à la fin, et le ferme toujours."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self._path)) as connection, connection:
            for sql in _CREATE_TABLES_SQL:
                connection.execute(sql)
            yield connection

    @property
    def _path(self) -> Path:
        return self._chosen_path or app_data_dir() / _DB_NAME
