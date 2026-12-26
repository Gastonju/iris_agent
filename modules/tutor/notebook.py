"""Carnet de l'élève : matières, cours, fiches à revoir et séances (SQLite local).

Fichier propre au Tutor, créé au premier usage. Comme les autres bases d'Iris,
pas encore chiffré : il ne contient que des cours et leurs fiches.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from modules.tutor.course import Course, CoursePart
from modules.tutor.lesson import NewCard
from modules.tutor.outline import (
    Outline,
    Theme,
    merged,
    same_name,
    themes_from_json,
    themes_to_json,
)
from shared.app_paths import app_data_dir

_DB_NAME = "tutor.db"

# Jours avant de revoir une fiche, à chaque fois qu'elle est sue.
_INTERVALS_DAYS = (3, 7, 15, 30, 60)
_RETRY_DAYS = 1

# Maîtrise d'une notion, de 0 à 1 : une réussite comble une partie de l'écart restant.
FIRST_MASTERY = 0.35
_GAIN = 0.4
# Trouver après une piste, c'est encore à consolider.
_GAIN_WITH_HELP = 0.2
_LOSS = 0.6

# Deux moments de travail plus éloignés sont deux séances.
_SESSION_GAP = timedelta(minutes=30)

_CREATE_TABLES_SQL = (
    """
    CREATE TABLE IF NOT EXISTS subjects (
        id INTEGER PRIMARY KEY,
        key TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        used_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS notions (
        subject_id INTEGER NOT NULL,
        key TEXT NOT NULL,
        name TEXT NOT NULL,
        mastery REAL NOT NULL,
        PRIMARY KEY (subject_id, key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cards (
        id INTEGER PRIMARY KEY,
        subject_id INTEGER NOT NULL,
        notion TEXT NOT NULL,
        question TEXT NOT NULL,
        answer TEXT NOT NULL,
        times_known INTEGER NOT NULL DEFAULT 0,
        due_on TEXT NOT NULL,
        UNIQUE (subject_id, question)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS mistakes (
        subject_id INTEGER NOT NULL,
        day TEXT NOT NULL,
        text TEXT NOT NULL,
        PRIMARY KEY (subject_id, day)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        started_at TEXT PRIMARY KEY,
        ended_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS courses (
        id INTEGER PRIMARY KEY,
        key TEXT NOT NULL UNIQUE,
        subject_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        is_numbered INTEGER NOT NULL,
        first_page INTEGER NOT NULL,
        used_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS course_pages (
        course_id INTEGER NOT NULL,
        number INTEGER NOT NULL,
        text TEXT NOT NULL,
        PRIMARY KEY (course_id, number)
    )
    """,
    # PDF d'un cours (fichier ou adresse web), pour regarder ses schémas. À part, comme
    # `card_sources`.
    """
    CREATE TABLE IF NOT EXISTS course_files (
        course_id INTEGER PRIMARY KEY,
        path TEXT NOT NULL
    )
    """,
    # Page d'où vient une fiche. À part : les premiers carnets ont une table `cards` sans page.
    """
    CREATE TABLE IF NOT EXISTS card_sources (
        card_id INTEGER PRIMARY KEY,
        course_id INTEGER NOT NULL,
        page INTEGER NOT NULL
    )
    """,
    # Dernière erreur sur chaque notion, effacée par une bonne réponse. `mistakes` n'en garde qu'une
    # par jour, pour l'afficher.
    """
    CREATE TABLE IF NOT EXISTS notion_mistakes (
        subject_id INTEGER NOT NULL,
        key TEXT NOT NULL,
        text TEXT NOT NULL,
        PRIMARY KEY (subject_id, key)
    )
    """,
    # Ce qu'Iris a retenu du cours, une ligne par lecture : les thèmes et leurs idées, en JSON.
    """
    CREATE TABLE IF NOT EXISTS course_readings (
        course_id INTEGER NOT NULL,
        first_page INTEGER NOT NULL,
        last_page INTEGER NOT NULL,
        themes TEXT NOT NULL,
        PRIMARY KEY (course_id, first_page)
    )
    """,
)
# Ce qui disparaît avec une matière. Les fiches et les cours en dernier : les autres en dépendent.
_FORGET_SUBJECT_SQL = (
    "DELETE FROM card_sources WHERE card_id IN (SELECT id FROM cards WHERE subject_id = ?)",
    "DELETE FROM course_pages WHERE course_id IN (SELECT id FROM courses WHERE subject_id = ?)",
    "DELETE FROM course_files WHERE course_id IN (SELECT id FROM courses WHERE subject_id = ?)",
    "DELETE FROM course_readings WHERE course_id IN (SELECT id FROM courses WHERE subject_id = ?)",
    "DELETE FROM cards WHERE subject_id = ?",
    "DELETE FROM courses WHERE subject_id = ?",
    "DELETE FROM notions WHERE subject_id = ?",
    "DELETE FROM mistakes WHERE subject_id = ?",
    "DELETE FROM notion_mistakes WHERE subject_id = ?",
    "DELETE FROM subjects WHERE id = ?",
)


@dataclass(frozen=True)
class Subject:
    """Matière suivie."""

    id: int
    name: str


@dataclass(frozen=True)
class Notion:
    """Idée à maîtriser, de 0 (à revoir) à 1 (sue)."""

    name: str
    mastery: float


@dataclass(frozen=True)
class Card:
    """Fiche de révision enregistrée."""

    id: int
    subject_id: int
    notion: str
    question: str = field(repr=False)
    answer: str = field(repr=False)
    times_known: int
    # Jour où la revoir, au format ISO.
    due_on: str
    # Cours et page d'où elle vient, `None` et 0 si elle n'en vient pas.
    course_id: int | None = None
    page: int = 0


@dataclass(frozen=True)
class StudiedCourse:
    """Cours ajouté par l'élève, et la première page de la partie qu'il étudie."""

    id: int
    course: Course
    first: int


class Notebook:
    """Lit et écrit le carnet. Rapide : utilisable depuis le fil Qt."""

    def __init__(
        self, path: Path | None = None, now: Callable[[], datetime] = datetime.now
    ) -> None:
        """Ouvre le carnet, créé s'il n'existe pas.

        Args:
            path: Fichier SQLite (`<données d'Iris>/tutor.db` par défaut).
            now: Heure locale.
        """
        self._path = path if path is not None else app_data_dir() / _DB_NAME
        self._now = now
        with self._open() as connection:
            for statement in _CREATE_TABLES_SQL:
                connection.execute(statement)

    @property
    def directory(self) -> Path:
        """Dossier du carnet : ce que le Tutor garde d'autre se range à côté."""
        return self._path.parent

    # ─── Lecture ──────────────────────────────────────────────────────────────

    def subjects(self) -> tuple[Subject, ...]:
        """Matières, la dernière travaillée d'abord."""
        rows = self._rows("SELECT id, name FROM subjects ORDER BY used_at DESC, id DESC")
        return tuple(Subject(*row) for row in rows)

    def notions(self, subject_id: int) -> tuple[Notion, ...]:
        """Notions d'une matière, la plus fragile d'abord."""
        rows = self._rows(
            "SELECT name, mastery FROM notions WHERE subject_id = ? ORDER BY mastery, name",
            subject_id,
        )
        return tuple(Notion(*row) for row in rows)

    def notion_names(self) -> tuple[str, ...]:
        """Notions de toutes les matières, pour ne pas en créer deux du même nom."""
        return tuple(row[0] for row in self._rows("SELECT DISTINCT name FROM notions"))

    def due_cards(self, subject_id: int | None = None) -> tuple[Card, ...]:
        """Fiches à revoir aujourd'hui, d'une matière ou de toutes."""
        return self._cards(subject_id, self._now().date().isoformat())

    def all_cards(self, subject_id: int) -> tuple[Card, ...]:
        """Toutes les fiches d'une matière."""
        return self._cards(subject_id, "9999-12-31")

    def subject_with_course(self, key: str) -> int | None:
        """Matière du cours reconnu par `key` (voir `Course.key`), `None` s'il est nouveau."""
        rows = self._rows("SELECT subject_id FROM courses WHERE key = ?", key)
        return int(rows[0][0]) if rows else None

    def last_course(self, subject_id: int) -> StudiedCourse | None:
        """Dernier cours étudié dans cette matière, `None` si l'élève n'en a pas ajouté."""
        rows = self._rows(
            "SELECT id FROM courses WHERE subject_id = ? ORDER BY used_at DESC, id DESC LIMIT 1",
            subject_id,
        )
        return self.course(int(rows[0][0])) if rows else None

    def course(self, course_id: int) -> StudiedCourse | None:
        """Un cours et toutes ses pages, `None` s'il a été supprimé."""
        rows = self._rows(
            "SELECT key, title, is_numbered, first_page, path FROM courses"
            " LEFT JOIN course_files ON course_id = id WHERE id = ?",
            course_id,
        )
        if not rows:
            return None
        key, title, is_numbered, first, path = rows[0]
        pages = self._rows(
            "SELECT text FROM course_pages WHERE course_id = ? ORDER BY number", course_id
        )
        texts = tuple(page[0] for page in pages)
        course = Course(key, title, texts, bool(is_numbered), path or "")
        return StudiedCourse(course_id, course, first)

    def course_titles(self, subject_id: int) -> dict[str, str]:
        """Clé (voir `Course.key`) et titre des cours d'une matière, le plus ancien d'abord."""
        return dict(
            self._rows(
                "SELECT key, title FROM courses WHERE subject_id = ? ORDER BY id", subject_id
            )
        )

    def outline(self, course_id: int) -> Outline:
        """Thèmes et idées trouvés dans un cours jusqu'ici."""
        rows = self._rows(
            "SELECT themes, last_page FROM course_readings WHERE course_id = ? ORDER BY first_page",
            course_id,
        )
        themes = merged(themes_from_json(row[0]) for row in rows)
        return Outline(themes, int(rows[-1][1]) if rows else 0)

    def mistakes(self, subject_id: int) -> dict[str, str]:
        """Dernière erreur non corrigée sur chaque notion, par nom (voir `same_name`)."""
        return dict(
            self._rows("SELECT key, text FROM notion_mistakes WHERE subject_id = ?", subject_id)
        )

    def weak_point(self, subject_id: int) -> str:
        """Dernière erreur du jour dans cette matière, vide s'il n'y en a pas."""
        rows = self._rows(
            "SELECT text FROM mistakes WHERE subject_id = ? AND day = ?",
            subject_id,
            self._now().date().isoformat(),
        )
        return str(rows[0][0]) if rows else ""

    def sessions_this_week(self) -> int:
        """Séances de travail depuis lundi."""
        today = self._now().date()
        monday = today - timedelta(days=today.weekday())
        rows = self._rows("SELECT COUNT(*) FROM sessions WHERE started_at >= ?", monday.isoformat())
        return int(rows[0][0])

    # ─── Écriture ─────────────────────────────────────────────────────────────

    def add_cards(self, subject: str, cards: Sequence[NewCard]) -> int:
        """Ajoute des fiches, à revoir dès aujourd'hui. Une question déjà connue est ignorée.

        Returns:
            L'identifiant de la matière, créée si besoin.
        """
        with self._open() as connection:
            subject_id = self._subject_id(connection, subject)
            self._insert_cards(connection, subject_id, cards, None)
            self._note_activity(connection)
        return subject_id

    def add_course_cards(self, course_id: int, cards: Sequence[NewCard]) -> None:
        """Ajoute des fiches d'un cours déjà connu, à revoir dès aujourd'hui."""
        with self._open() as connection:
            row = connection.execute(
                "SELECT subject_id FROM courses WHERE id = ?", (course_id,)
            ).fetchone()
            if row is not None:
                self._insert_cards(connection, int(row[0]), cards, course_id)

    def add_course(self, subject: str, course: Course, cards: Sequence[NewCard]) -> int:
        """Ajoute un cours, et les fiches de sa première partie.

        Returns:
            L'identifiant de la matière, créée si besoin.
        """
        with self._open() as connection:
            subject_id = self._subject_id(connection, subject)
            cursor = connection.execute(
                "INSERT INTO courses (key, subject_id, title, is_numbered, first_page, used_at)"
                " VALUES (?, ?, ?, ?, 1, ?)",
                (course.key, subject_id, course.title, course.is_numbered, self._now().isoformat()),
            )
            course_id = cursor.lastrowid
            connection.executemany(
                "INSERT INTO course_pages VALUES (?, ?, ?)",
                [(course_id, number, text) for number, text in enumerate(course.pages, start=1)],
            )
            if course.pdf:
                connection.execute(
                    "INSERT INTO course_files VALUES (?, ?)", (course_id, course.pdf)
                )
            self._insert_cards(connection, subject_id, cards, course_id)
            self._note_activity(connection)
        return subject_id

    def continue_course(
        self, course_id: int, course: Course, first: int, cards: Sequence[NewCard]
    ) -> None:
        """Passe à la partie du cours qui commence page `first`, et ajoute ses fiches.

        Args:
            course_id: Numéro du cours.
            course: Le cours, avec les schémas expliqués depuis.
            first: Première page de la partie.
            cards: Fiches de la partie.
        """
        with self._open() as connection:
            self._keep_pages(connection, course_id, course)
            connection.execute(
                "UPDATE courses SET first_page = ?, used_at = ? WHERE id = ?",
                (first, self._now().isoformat(), course_id),
            )
            row = connection.execute(
                "SELECT subject_id FROM courses WHERE id = ?", (course_id,)
            ).fetchone()
            if row is not None:
                self._insert_cards(connection, int(row[0]), cards, course_id)
            self._note_activity(connection)

    def choose_course(self, key: str) -> None:
        """Fait d'un cours celui que l'élève étudie dans sa matière (voir `last_course`)."""
        with self._open() as connection:
            connection.execute(
                "UPDATE courses SET used_at = ? WHERE key = ?", (self._now().isoformat(), key)
            )

    def add_reading(
        self, course_id: int, course: Course, part: CoursePart, themes: Sequence[Theme]
    ) -> None:
        """Garde ce que l'IA a trouvé dans une partie du cours.

        Args:
            course_id: Numéro du cours.
            course: Le cours, avec les schémas expliqués depuis.
            part: Pages lues.
            themes: Leurs thèmes, aucun si elles n'apprennent rien.
        """
        with self._open() as connection:
            # Le cours a pu être supprimé pendant la lecture.
            if not connection.execute(
                "SELECT 1 FROM courses WHERE id = ?", (course_id,)
            ).fetchone():
                return
            self._keep_pages(connection, course_id, course)
            connection.execute(
                "INSERT OR REPLACE INTO course_readings VALUES (?, ?, ?, ?)",
                (course_id, part.first, part.last, themes_to_json(themes)),
            )
            self._note_activity(connection)

    def forget_subject(self, subject_id: int) -> None:
        """Efface une matière, ses cours, ses fiches et sa progression."""
        with self._open() as connection:
            for statement in _FORGET_SUBJECT_SQL:
                connection.execute(statement, (subject_id,))

    def record_answer(
        self,
        subject: str,
        notion: str,
        *,
        is_right: bool,
        with_help: bool = False,
        weak_point: str = "",
    ) -> int:
        """Note une bonne ou une mauvaise réponse sur une notion.

        Args:
            subject: Matière, créée si besoin.
            notion: Notion travaillée.
            is_right: La réponse est bonne.
            with_help: L'élève avait reçu une piste.
            weak_point: Erreur à retenir, pour cette notion et comme point faible du jour.

        Returns:
            L'identifiant de la matière, créée si besoin.
        """
        with self._open() as connection:
            subject_id = self._subject_id(connection, subject)
            gain = _GAIN_WITH_HELP if with_help else _GAIN
            self._change_mastery(connection, subject_id, notion, gain if is_right else None)
            if weak_point:
                connection.execute(
                    "INSERT INTO mistakes VALUES (?, ?, ?)"
                    " ON CONFLICT (subject_id, day) DO UPDATE SET text = excluded.text",
                    (subject_id, self._now().date().isoformat(), weak_point),
                )
                connection.execute(
                    "INSERT OR REPLACE INTO notion_mistakes VALUES (?, ?, ?)",
                    (subject_id, same_name(notion), weak_point),
                )
            self._note_activity(connection)
        return subject_id

    def grade(self, card: Card, *, is_known: bool) -> int:
        """Note si l'élève savait la fiche, et choisit quand la remontrer.

        Une fiche sue, revue avant son jour, garde sa date : la relire trois fois de suite
        n'apprend pas à la retenir un mois.

        Returns:
            Le nombre de jours avant de la revoir.
        """
        today = self._now().date()
        early_days = (date.fromisoformat(card.due_on) - today).days
        if is_known and early_days > 0:
            with self._open() as connection:
                self._note_activity(connection)
            return early_days
        times_known = card.times_known + 1 if is_known else 0
        last = len(_INTERVALS_DAYS) - 1
        days = _INTERVALS_DAYS[min(card.times_known, last)] if is_known else _RETRY_DAYS
        due_on = today + timedelta(days=days)
        with self._open() as connection:
            connection.execute(
                "UPDATE cards SET times_known = ?, due_on = ? WHERE id = ?",
                (times_known, due_on.isoformat(), card.id),
            )
            self._change_mastery(
                connection, card.subject_id, card.notion, _GAIN if is_known else None
            )
            connection.execute(
                "UPDATE subjects SET used_at = ? WHERE id = ?",
                (self._now().isoformat(), card.subject_id),
            )
            self._note_activity(connection)
        return days

    # ─── Détails ──────────────────────────────────────────────────────────────

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        """Ouvre le fichier, enregistre tout ou rien, puis le ferme."""
        with closing(sqlite3.connect(self._path)) as connection, connection:
            yield connection

    def _rows(self, query: str, *values: object) -> list[Any]:
        with self._open() as connection:
            return connection.execute(query, values).fetchall()

    def _cards(self, subject_id: int | None, latest: str) -> tuple[Card, ...]:
        rows = self._rows(
            "SELECT id, subject_id, notion, question, answer, times_known, due_on, course_id,"
            " COALESCE(page, 0) FROM cards LEFT JOIN card_sources ON card_id = id"
            " WHERE due_on <= ? AND (? IS NULL OR subject_id = ?)"
            # Le même jour, le dernier cours ajouté d'abord.
            " ORDER BY due_on, course_id DESC, id",
            latest,
            subject_id,
            subject_id,
        )
        return tuple(Card(*row) for row in rows)

    @staticmethod
    def _keep_pages(connection: sqlite3.Connection, course_id: int, course: Course) -> None:
        """Garde les explications des schémas, ajoutées au texte des pages."""
        connection.executemany(
            "UPDATE course_pages SET text = ? WHERE course_id = ? AND number = ?",
            [(text, course_id, number) for number, text in enumerate(course.pages, start=1)],
        )

    def _insert_cards(
        self,
        connection: sqlite3.Connection,
        subject_id: int,
        cards: Sequence[NewCard],
        course_id: int | None,
    ) -> None:
        today = self._now().date().isoformat()
        for card in cards:
            connection.execute(
                "INSERT OR IGNORE INTO notions VALUES (?, ?, ?, ?)",
                (subject_id, same_name(card.notion), card.notion, FIRST_MASTERY),
            )
            connection.execute(
                "INSERT OR IGNORE INTO cards (subject_id, notion, question, answer, due_on)"
                " VALUES (?, ?, ?, ?, ?)",
                (subject_id, card.notion, card.question, card.answer, today),
            )
            if course_id is not None:
                connection.execute(
                    "INSERT OR IGNORE INTO card_sources SELECT id, ?, ? FROM cards"
                    " WHERE subject_id = ? AND question = ?",
                    (course_id, card.page, subject_id, card.question),
                )

    def _subject_id(self, connection: sqlite3.Connection, name: str) -> int:
        connection.execute(
            "INSERT INTO subjects (key, name, used_at) VALUES (?, ?, ?)"
            " ON CONFLICT (key) DO UPDATE SET used_at = excluded.used_at",
            (same_name(name), name, self._now().isoformat()),
        )
        row = connection.execute(
            "SELECT id FROM subjects WHERE key = ?", (same_name(name),)
        ).fetchone()
        return int(row[0])

    @staticmethod
    def _change_mastery(
        connection: sqlite3.Connection, subject_id: int, notion: str, gain: float | None
    ) -> None:
        """`gain` : part de l'écart restant à combler, `None` après une erreur."""
        if not notion:
            return
        row = connection.execute(
            "SELECT mastery FROM notions WHERE subject_id = ? AND key = ?",
            (subject_id, same_name(notion)),
        ).fetchone()
        before = float(row[0]) if row else FIRST_MASTERY
        after = before * _LOSS if gain is None else before + (1 - before) * gain
        connection.execute(
            "INSERT INTO notions VALUES (?, ?, ?, ?)"
            " ON CONFLICT (subject_id, key) DO UPDATE SET mastery = excluded.mastery",
            (subject_id, same_name(notion), notion, after),
        )
        if gain is not None:
            connection.execute(
                "DELETE FROM notion_mistakes WHERE subject_id = ? AND key = ?",
                (subject_id, same_name(notion)),
            )

    def _note_activity(self, connection: sqlite3.Connection) -> None:
        now = self._now()
        row = connection.execute(
            "SELECT started_at, ended_at FROM sessions ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        if row and now - datetime.fromisoformat(row[1]) <= _SESSION_GAP:
            connection.execute(
                "UPDATE sessions SET ended_at = ? WHERE started_at = ?",
                (now.isoformat(), row[0]),
            )
            return
        connection.execute(
            "INSERT OR IGNORE INTO sessions VALUES (?, ?)", (now.isoformat(), now.isoformat())
        )
