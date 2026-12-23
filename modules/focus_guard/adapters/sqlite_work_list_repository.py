"""Implémentation SQLite du port `WorkListRepository`.

Fichier propre à cette liste (`constants.WORK_LIST_DB_PATH`), pas `settings.json` :
un titre de page est une donnée personnelle. Pas encore chiffré, même raison que
`sqlite_activity_repository.py`.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from modules.focus_guard.constants import WORK_LIST_DB_PATH


class SqliteWorkListRepository:
    """Stocke les pages et applis marquées « C'est du travail »."""

    def __init__(self, db_path: Path = WORK_LIST_DB_PATH) -> None:
        """Initialise le dépôt et crée la table si absente.

        Args:
            db_path: Chemin du fichier SQLite (injectable, utile en test).
        """
        self._db_path = db_path
        with self._connect() as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS work_list (key TEXT PRIMARY KEY)")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path)

    def load(self) -> set[str]:
        """Toutes les clés enregistrées."""
        with self._connect() as connection:
            return {key for (key,) in connection.execute("SELECT key FROM work_list")}

    def add(self, key: str) -> None:
        """Enregistre une clé (sans effet si elle l'est déjà)."""
        with self._connect() as connection:
            connection.execute("INSERT OR IGNORE INTO work_list (key) VALUES (?)", (key,))

    def remove(self, key: str) -> None:
        """Oublie une clé (sans effet si elle est absente)."""
        with self._connect() as connection:
            connection.execute("DELETE FROM work_list WHERE key = ?", (key,))
