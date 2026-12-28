"""Tests de la liste des fautes ignorées, chiffrée dans les réglages."""

from __future__ import annotations

from pathlib import Path

import pytest

from modules.writing_coach.ignored_faults import load_ignored, save_ignored
from modules.writing_coach.watcher import ATTACHMENT_KEY
from shared.app_settings import SettingsStore
from tests._holdings import FakeVault

_SETTING = "writing_coach_ignored"
_KEYS = ("TON:Madame Laurent", "IA:si ya")


@pytest.fixture
def file(tmp_path: Path) -> Path:
    return tmp_path / "settings.json"


def _is_readable(file: Path) -> bool:
    content = file.read_text(encoding="utf-8")
    return "Laurent" in content or "si ya" in content


def test_the_list_is_kept_but_cannot_be_read_in_the_file(file: Path) -> None:
    save_ignored(SettingsStore(file), _KEYS)
    assert not _is_readable(file)
    assert load_ignored(SettingsStore(file)) == _KEYS


def test_a_list_written_by_an_older_iris_is_sealed(file: Path) -> None:
    SettingsStore(file).set(_SETTING, [ATTACHMENT_KEY, *_KEYS])
    assert _is_readable(file)
    # La pièce jointe ignorée pour toujours par cet ancien Iris ne compte plus.
    assert load_ignored(SettingsStore(file)) == _KEYS
    assert not _is_readable(file)
    assert load_ignored(SettingsStore(file)) == _KEYS


def test_a_silent_vault_never_leads_to_a_readable_name(
    file: Path, sealing_vault: FakeVault
) -> None:
    save_ignored(SettingsStore(file), _KEYS[1:])
    before = file.read_text(encoding="utf-8")
    sealing_vault.is_answering = False
    save_ignored(SettingsStore(file), _KEYS)
    assert file.read_text(encoding="utf-8") == before
    assert load_ignored(SettingsStore(file)) == ()
    sealing_vault.is_answering = True
    assert load_ignored(SettingsStore(file)) == _KEYS[1:]


def test_an_older_list_waits_for_the_vault(file: Path, sealing_vault: FakeVault) -> None:
    SettingsStore(file).set(_SETTING, list(_KEYS))
    sealing_vault.is_answering = False
    assert load_ignored(SettingsStore(file)) == _KEYS
    sealing_vault.is_answering = True
    assert load_ignored(SettingsStore(file)) == _KEYS
    assert not _is_readable(file)


def test_an_empty_list_needs_no_key(file: Path, sealing_vault: FakeVault) -> None:
    assert load_ignored(SettingsStore(file)) == ()
    save_ignored(SettingsStore(file), ())
    assert load_ignored(SettingsStore(file)) == ()
    assert sealing_vault.secrets == {}
