"""Notes gardées par l'utilisateur : résumé ou explication, et ses questions (SQLite local).

Fichier propre à ce module, créé à la première note. Pas encore chiffré, comme
les autres bases d'Iris. Rien n'y entre sans un clic de l'utilisateur.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from modules.article_reader.formulas import without_formula_signs
from modules.article_reader.reading import (
    Answer,
    Exchange,
    PointKind,
    Reading,
    ReadingPoint,
)
from shared.app_paths import app_data_dir

logger = logging.getLogger(__name__)

_DB_NAME = "article_reader_notes.db"
_CREATE_TABLE_SQL = """
    CREATE TABLE IF NOT EXISTS notes (
        id INTEGER PRIMARY KEY,
        kept_at TEXT NOT NULL,
        source TEXT NOT NULL,
        content TEXT NOT NULL
    )
"""


@dataclass(frozen=True)
class Note:
    """Une lecture gardée. `source` est le nom du document ou de la page, vide si inconnu."""

    id: int
    kept_at: datetime
    source: str = field(repr=False)
    reading: Reading
    exchanges: tuple[Exchange, ...]

    @property
    def title(self) -> str:
        """Idée principale, formules écrites sur une ligne."""
        points = self.reading.points
        return without_formula_signs(self.reading.headline or (points[0].text if points else ""))


class Notebook:
    """Carnet de l'utilisateur."""

    def __init__(
        self, path: Path | None = None, now: Callable[[], datetime] = datetime.now
    ) -> None:
        """Prépare le carnet, sans créer de fichier.

        Args:
            path: Fichier SQLite (dossier de données d'Iris par défaut).
            now: Horloge.
        """
        self._chosen_path = path
        self._now = now

    def keep(self, source: str, reading: Reading, exchanges: Sequence[Exchange]) -> int:
        """Ajoute une note et rend son numéro.

        Raises:
            sqlite3.Error: Écriture impossible (disque plein, fichier abîmé).
        """
        values = (self._now().isoformat(), source, _to_json(reading, exchanges))
        with self._connection() as connection:
            connection.execute(_CREATE_TABLE_SQL)
            cursor = connection.execute(
                "INSERT INTO notes (kept_at, source, content) VALUES (?, ?, ?)", values
            )
            return int(cursor.lastrowid or 0)

    def update(self, note_id: int, reading: Reading, exchanges: Sequence[Exchange]) -> None:
        """Remplace le contenu d'une note. Sans effet si elle a été supprimée.

        Raises:
            sqlite3.Error: Écriture impossible.
        """
        with self._connection() as connection:
            connection.execute(
                "UPDATE notes SET content = ? WHERE id = ?",
                (_to_json(reading, exchanges), note_id),
            )

    def remove(self, note_id: int) -> None:
        """Supprime une note pour de bon.

        Raises:
            sqlite3.Error: Écriture impossible.
        """
        with self._connection() as connection:
            connection.execute("DELETE FROM notes WHERE id = ?", (note_id,))

    def all(self) -> tuple[Note, ...]:
        """Toutes les notes, la plus récente d'abord. Une note illisible est passée.

        Raises:
            sqlite3.Error: Lecture impossible.
        """
        if not self._path.exists():
            return ()
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id, kept_at, source, content FROM notes ORDER BY id DESC"
            ).fetchall()
        notes = (_to_note(*row) for row in rows)
        return tuple(note for note in notes if note is not None)

    @property
    def _path(self) -> Path:
        return self._chosen_path or app_data_dir() / _DB_NAME

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """Connexion fermée à la sortie, écritures validées seulement si tout va bien."""
        with closing(sqlite3.connect(self._path)) as connection, connection:
            yield connection


def _to_json(reading: Reading, exchanges: Sequence[Exchange]) -> str:
    content = {"reading": asdict(reading), "exchanges": [asdict(e) for e in exchanges]}
    return json.dumps(content, ensure_ascii=False)


def _to_note(note_id: int, kept_at: str, source: str, content: str) -> Note | None:
    try:
        raw: dict[str, Any] = json.loads(content)
        reading = raw["reading"]
        points = tuple(
            ReadingPoint(**{**point, "kind": PointKind(point["kind"])})
            for point in reading["points"]
        )
        exchanges = tuple(
            Exchange(exchange["question"], Answer(**exchange["answer"]))
            for exchange in raw["exchanges"]
        )
        when = datetime.fromisoformat(kept_at)
        return Note(note_id, when, source, Reading(**{**reading, "points": points}), exchanges)
    except (KeyError, TypeError, ValueError) as error:
        # Le type seul : le message pourrait contenir la note.
        logger.warning("Note %d illisible : %s.", note_id, type(error).__name__)
        return None
