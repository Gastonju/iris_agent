"""Implémentation SQLite du port `ConsentRepository`.

Utilise le module standard `sqlite3` (pas encore SQLCipher : `sqlcipher3`
n'est toujours pas disponible pour Python 3.11+, voir `registry.md`).
Acceptable pour l'instant car cette table ne contient que des booléens et des
dates, aucune donnée financière ou de santé — à revisiter dès qu'un futur
module stockera une donnée sensible dans ce fichier.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from shared.iris_memory.constants import IRIS_MEMORY_DB_PATH
from shared.iris_memory.entities.consent import ConsentFeature, ConsentRecord

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS user_consent (
    feature TEXT PRIMARY KEY,
    granted INTEGER NOT NULL,
    updated_at TEXT NOT NULL
)
"""


class SqliteConsentRepository:
    """Stocke les consentements dans un fichier SQLite local."""

    def __init__(self, db_path: Path = IRIS_MEMORY_DB_PATH) -> None:
        """Initialise le dépôt et crée la table si absente.

        Args:
            db_path: Chemin du fichier SQLite (injectable, utile en test).
        """
        self._db_path = db_path
        with self._connect() as connection:
            connection.execute(_CREATE_TABLE_SQL)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path)

    def get(self, feature: ConsentFeature) -> ConsentRecord | None:
        """Lit l'état actuel d'un consentement.

        Args:
            feature: Fonctionnalité concernée.

        Returns:
            L'enregistrement le plus récent, ou `None` si jamais statué.
        """
        with self._connect() as connection:
            row = connection.execute(
                "SELECT granted, updated_at FROM user_consent WHERE feature = ?",
                (feature.value,),
            ).fetchone()
        if row is None:
            return None
        granted, updated_at = row
        return ConsentRecord(
            feature=feature, granted=bool(granted), updated_at=datetime.fromisoformat(updated_at)
        )

    def set(self, feature: ConsentFeature, *, granted: bool) -> None:
        """Enregistre l'état d'un consentement.

        Args:
            feature: Fonctionnalité concernée.
            granted: `True` si l'utilisateur a accordé le consentement.
        """
        now = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO user_consent (feature, granted, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT(feature) DO UPDATE SET granted = excluded.granted,"
                " updated_at = excluded.updated_at",
                (feature.value, int(granted), now),
            )
