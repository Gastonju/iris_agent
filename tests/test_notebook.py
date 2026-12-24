"""Tests du carnet de notes de l'Aide à la lecture."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest

from modules.article_reader.notebook import Notebook
from modules.article_reader.reading import Answer, Exchange, PointKind, Reading, ReadingPoint

NOW = datetime(2026, 12, 24, 21, 5)
READING = Reading(
    r"La production suit $Y_t = \frac{K_t}{L}$.",
    (
        ReadingPoint(PointKind.FACT, "L'équipe « A » a 4,2 %.", "phrase d'origine", 3),
        ReadingPoint(PointKind.OPINION, "C'est exagéré."),
    ),
    complete=False,
    last_page=12,
)
EXCHANGES = (Exchange("Pourquoi ?", Answer("Parce que.", "une citation", 4, in_text=False)),)


@pytest.fixture
def notebook(tmp_path: Path) -> Notebook:
    return Notebook(tmp_path / "notes.db", now=lambda: NOW)


def test_a_note_comes_back_exactly_as_it_was(notebook: Notebook, tmp_path: Path) -> None:
    note_id = notebook.keep("Cours.pdf", READING, EXCHANGES)
    (note,) = Notebook(tmp_path / "notes.db").all()
    assert (note.id, note.kept_at, note.source) == (note_id, NOW, "Cours.pdf")
    assert (note.reading, note.exchanges) == (READING, EXCHANGES)


def test_the_latest_note_comes_first(notebook: Notebook) -> None:
    for name in ("ancien", "récent"):
        notebook.keep(name, READING, ())
    assert [note.source for note in notebook.all()] == ["récent", "ancien"]


def test_a_removed_note_does_not_come_back(notebook: Notebook) -> None:
    kept, removed = (notebook.keep(name, READING, ()) for name in ("a", "b"))
    notebook.remove(removed)
    notebook.update(removed, READING, EXCHANGES)
    assert [note.id for note in notebook.all()] == [kept]


def test_reading_an_empty_notebook_creates_no_file(notebook: Notebook, tmp_path: Path) -> None:
    assert notebook.all() == ()
    assert not (tmp_path / "notes.db").exists()


@pytest.mark.parametrize("content", ["secret", "[]", "{}", '{"reading": {"points": [{}]}}'])
def test_a_damaged_note_does_not_hide_the_others(
    notebook: Notebook, tmp_path: Path, caplog: pytest.LogCaptureFixture, content: str
) -> None:
    kept = notebook.keep("Cours.pdf", READING, ())
    with closing(sqlite3.connect(tmp_path / "notes.db")) as connection, connection:
        connection.execute(
            "INSERT INTO notes (kept_at, source, content) VALUES (?, ?, ?)",
            (NOW.isoformat(), "Abîmée", content),
        )
    assert [note.id for note in notebook.all()] == [kept]
    assert "illisible" in caplog.text
    assert "secret" not in caplog.text


def test_the_title_is_readable_without_formula_codes(notebook: Notebook) -> None:
    notebook.keep("", READING, ())
    notebook.keep("", Reading("", READING.points), ())
    assert [note.title for note in notebook.all()] == [
        "L'équipe « A » a 4,2 %.",
        "La production suit Yₜ = Kₜ/L.",
    ]
