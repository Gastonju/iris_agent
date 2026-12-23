"""Tests de `SqliteWorkListRepository` (fichier SQLite temporaire)."""

from __future__ import annotations

from pathlib import Path

import pytest

from modules.focus_guard.adapters.sqlite_work_list_repository import SqliteWorkListRepository


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "work_list.db"


def test_starts_empty(db_path: Path) -> None:
    assert SqliteWorkListRepository(db_path).load() == set()


def test_items_are_still_there_after_a_restart(db_path: Path) -> None:
    repository = SqliteWorkListRepository(db_path)
    for key in ("discord", "Cours - YouTube", "discord"):
        repository.add(key)

    assert SqliteWorkListRepository(db_path).load() == {"discord", "Cours - YouTube"}


def test_removes_only_the_given_item(db_path: Path) -> None:
    repository = SqliteWorkListRepository(db_path)
    repository.add("discord")
    repository.add("steam")

    repository.remove("steam")
    repository.remove("jamais ajouté")

    assert SqliteWorkListRepository(db_path).load() == {"discord"}


def test_a_page_title_is_never_read_as_sql(db_path: Path) -> None:
    title = "x'); DROP TABLE work_list; -- 日本 🎬"
    repository = SqliteWorkListRepository(db_path)

    repository.add(title)

    assert repository.load() == {title}
