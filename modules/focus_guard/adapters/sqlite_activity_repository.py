"""Implémentation SQLite du port `ActivityRepository`.

Fichier SQLite propre à Focus Guard (`constants.ACTIVITY_DB_PATH`), distinct
de `iris_memory.db`. Comme `shared/iris_memory`, pas encore SQLCipher
(`sqlcipher3` indisponible pour Python 3.11+) — acceptable ici aussi : la
table ne contient que des durées et des libellés d'application, aucune
donnée financière ou de santé.
"""

from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

from modules.focus_guard.constants import ACTIVITY_DB_PATH, EVENT_LOG_DISPLAY_LIMIT, IRIS_NAME
from modules.focus_guard.detector import ActivityCategory
from modules.focus_guard.entities.event_log import EventKind, EventLogEntry
from modules.focus_guard.use_cases.activity_repository import ActivityRow

_CREATE_TABLES_SQL = (
    """
    CREATE TABLE IF NOT EXISTS activity_log (
        day TEXT NOT NULL,
        hour INTEGER NOT NULL,
        category TEXT NOT NULL,
        label TEXT NOT NULL,
        seconds INTEGER NOT NULL,
        PRIMARY KEY (day, hour, category, label)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS alert_log (
        day TEXT PRIMARY KEY,
        count INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS event_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        day TEXT NOT NULL,
        moment TEXT NOT NULL,
        kind TEXT NOT NULL,
        label TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS verdict_cache (
        label TEXT PRIMARY KEY,
        verdict INTEGER NOT NULL
    )
    """,
)

_CLEAR_HISTORY_SQL = (
    "DELETE FROM activity_log",
    "DELETE FROM alert_log",
    "DELETE FROM event_log",
    "DELETE FROM verdict_cache",
)


# Jusqu'au 2026-12-27, chaque fenêtre d'Iris était notée sous son titre, dans la langue du moment.
# Un onglet de navigateur finit par « - Google Chrome » ou « — Mozilla Firefox » : laissé tel quel.
_FORMER_IRIS_LABEL_RE = re.compile(r"Tutor|Iris — [^-—…]+")


class SqliteActivityRepository:
    """Stocke l'activité brute de Focus Guard dans un fichier SQLite local."""

    def __init__(self, db_path: Path = ACTIVITY_DB_PATH) -> None:
        """Initialise le dépôt et crée les tables si absentes.

        Args:
            db_path: Chemin du fichier SQLite (injectable, utile en test).
        """
        self._db_path = db_path
        with self._connect() as connection:
            for statement in _CREATE_TABLES_SQL:
                connection.execute(statement)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._db_path)

    def add_activity_seconds(
        self, day: date, hour: int, category: ActivityCategory, label: str, seconds: int
    ) -> None:
        """Ajoute du temps observé pour une app, une heure et un jour donnés."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO activity_log (day, hour, category, label, seconds)"
                " VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT(day, hour, category, label)"
                " DO UPDATE SET seconds = seconds + excluded.seconds",
                (day.isoformat(), hour, category.value, label, seconds),
            )

    def add_alert(self, day: date) -> None:
        """Incrémente le compteur d'alertes du jour."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO alert_log (day, count) VALUES (?, 1)"
                " ON CONFLICT(day) DO UPDATE SET count = count + 1",
                (day.isoformat(),),
            )

    def get_day_rows(self, day: date) -> list[ActivityRow]:
        """Lit toutes les lignes brutes d'un jour."""
        with self._connect() as connection:
            cursor = connection.execute(
                "SELECT hour, category, label, seconds FROM activity_log WHERE day = ?",
                (day.isoformat(),),
            )
            return [_row_from_sql(row) for row in cursor.fetchall()]

    def get_alert_count(self, day: date) -> int:
        """Lit le nombre d'alertes d'un jour (0 si aucune)."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT count FROM alert_log WHERE day = ?", (day.isoformat(),)
            ).fetchone()
        return int(row[0]) if row is not None else 0

    def get_range_rows(self, start_day: date, end_day: date) -> dict[date, list[ActivityRow]]:
        """Lit les lignes brutes de chaque jour d'une plage (bornes incluses)."""
        with self._connect() as connection:
            cursor = connection.execute(
                "SELECT day, hour, category, label, seconds FROM activity_log"
                " WHERE day BETWEEN ? AND ?",
                (start_day.isoformat(), end_day.isoformat()),
            )
            rows_by_day: dict[date, list[ActivityRow]] = defaultdict(list)
            for day_text, *row in cursor.fetchall():
                rows_by_day[date.fromisoformat(day_text)].append(_row_from_sql(row))
        return dict(rows_by_day)

    def get_alert_counts_range(self, start_day: date, end_day: date) -> dict[date, int]:
        """Lit le nombre d'alertes de chaque jour d'une plage (bornes incluses)."""
        with self._connect() as connection:
            cursor = connection.execute(
                "SELECT day, count FROM alert_log WHERE day BETWEEN ? AND ?",
                (start_day.isoformat(), end_day.isoformat()),
            )
            return {
                date.fromisoformat(day_text): int(count) for day_text, count in cursor.fetchall()
            }

    def add_event(self, moment: datetime, kind: EventKind, label: str) -> None:
        """Journalise un événement ponctuel (alerte envoyée, verdict IA rendu)."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO event_log (day, moment, kind, label) VALUES (?, ?, ?, ?)",
                (moment.date().isoformat(), moment.isoformat(), kind.value, label),
            )

    def get_day_events(self, day: date) -> list[EventLogEntry]:
        """Lit le journal d'un jour, du plus récent au plus ancien."""
        with self._connect() as connection:
            cursor = connection.execute(
                "SELECT moment, kind, label FROM event_log WHERE day = ? ORDER BY id DESC LIMIT ?",
                (day.isoformat(), EVENT_LOG_DISPLAY_LIMIT),
            )
            return [
                EventLogEntry(
                    moment=datetime.fromisoformat(moment_text),
                    kind=EventKind(kind_text),
                    label=_current_label(label),
                )
                for moment_text, kind_text, label in cursor.fetchall()
            ]

    def count_ai_verdicts(self, day: date) -> int:
        """Compte les verdicts rendus par l'IA un jour donné."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*) FROM event_log WHERE day = ? AND kind IN (?, ?)",
                (
                    day.isoformat(),
                    EventKind.AI_CONFIRMED_DISTRACTING.value,
                    EventKind.AI_CONFIRMED_PRODUCTIVE.value,
                ),
            ).fetchone()
        return int(row[0])

    def get_cached_verdict(self, label: str) -> bool | None:
        """Dernier verdict IA connu pour `label`, ou `None` si jamais classé."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT verdict FROM verdict_cache WHERE label = ?", (label,)
            ).fetchone()
        return bool(row[0]) if row is not None else None

    def cache_verdict(self, label: str, verdict: bool) -> None:
        """Mémorise durablement un verdict IA frais pour `label`."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO verdict_cache (label, verdict) VALUES (?, ?)"
                " ON CONFLICT(label) DO UPDATE SET verdict = excluded.verdict",
                (label, int(verdict)),
            )

    def clear_all_verdicts(self) -> None:
        """Vide le cache de verdicts IA entièrement (réglage "Vider le cache")."""
        with self._connect() as connection:
            connection.execute("DELETE FROM verdict_cache")

    def clear_history(self) -> None:
        """Efface l'activité, les alertes, le journal et les verdicts IA, en gardant les tables.

        Raises:
            sqlite3.Error: Effacement impossible, par exemple base occupée. Soit rien n'est
                effacé, soit les lignes le sont mais des traces restent dans le fichier :
                recommencer convient dans les deux cas.
        """
        with self._connect() as connection:
            for statement in _CLEAR_HISTORY_SQL:
                connection.execute(statement)
        # Sans ça, les anciens titres resteraient lisibles dans le fichier.
        connection.execute("VACUUM")


def _row_from_sql(row: Sequence[Any]) -> ActivityRow:
    hour, category, label, seconds = row
    return ActivityRow(hour, ActivityCategory(category), _current_label(label), seconds)


def _current_label(label: str) -> str:
    return IRIS_NAME if _FORMER_IRIS_LABEL_RE.fullmatch(label) else label
