"""Tests des réglages conservés d'un lancement à l'autre."""

from __future__ import annotations

from pathlib import Path

import pytest

from shared.app_settings import SettingsStore


def test_a_saved_setting_is_read_back_by_a_new_store(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    SettingsStore(path).set("office_hours", [8, 23])

    assert SettingsStore(path).get("office_hours") == [8, 23]


@pytest.mark.parametrize(
    "content", ["{pas du json", "[1, 2]", "", pytest.param("[" * 200_000, id="deep")]
)
def test_an_unreadable_file_falls_back_to_defaults(tmp_path: Path, content: str) -> None:
    path = tmp_path / "settings.json"
    path.write_text(content, encoding="utf-8")

    store = SettingsStore(path)

    assert store.get("office_hours") is None
    store.set("theme", "dark")
    assert SettingsStore(path).get("theme") == "dark"
