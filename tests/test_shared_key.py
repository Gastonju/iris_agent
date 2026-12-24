"""Tests de la clé livrée avec l'app (trousseau simulé, clés inventées)."""

from __future__ import annotations

import sys
from pathlib import Path

import keyring
import keyring.errors
import pytest

from scripts import export_shared_key
from shared.security.keyring_manager import get_api_key, set_api_key
from shared.security.shared_key import SHARED_GROQ_SERVICE, SHARED_KEY_FILE_NAME, store_shared_key

_SHARED = "gsk_" + "s" * 40
_PERSONAL = "gsk_" + "p" * 40
_INSTALLER = Path(__file__).resolve().parent.parent / "packaging" / "windows" / "installer.nsi"


@pytest.fixture(autouse=True)
def _in_memory_keyring(monkeypatch: pytest.MonkeyPatch) -> None:
    store: dict[tuple[str, str], str] = {}
    monkeypatch.setattr(keyring, "get_password", lambda *name: store.get(name))
    monkeypatch.setattr(
        keyring, "set_password", lambda service, name, key: store.update({(service, name): key})
    )


@pytest.fixture
def key_file(tmp_path: Path) -> Path:
    """Le fichier posé par l'installeur à côté de l'app."""
    file = tmp_path / SHARED_KEY_FILE_NAME
    file.write_text(_SHARED + "\r\n", encoding="ascii")
    return file


def _export(monkeypatch: pytest.MonkeyPatch, file: Path, typed: str) -> None:
    monkeypatch.setattr(sys, "argv", ["export_shared_key.py", str(file)])
    monkeypatch.setattr(export_shared_key, "getpass", lambda _prompt: typed)
    export_shared_key.main()


def test_the_delivered_key_works_and_its_file_disappears(key_file: Path) -> None:
    store_shared_key(key_file.parent)
    assert get_api_key("groq") == _SHARED
    assert not key_file.exists()


def test_a_personal_key_is_kept_and_used_first(key_file: Path) -> None:
    set_api_key("groq", _PERSONAL)
    store_shared_key(key_file.parent)
    assert get_api_key("groq") == _PERSONAL


def test_an_update_replaces_the_delivered_key(key_file: Path) -> None:
    set_api_key(SHARED_GROQ_SERVICE, "gsk_" + "o" * 40)
    store_shared_key(key_file.parent)
    assert get_api_key("groq") == _SHARED


def test_nothing_happens_without_a_delivered_key(tmp_path: Path) -> None:
    store_shared_key(tmp_path)
    assert get_api_key("groq") is None


def test_a_file_that_is_not_a_key_is_ignored(
    key_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    key_file.write_bytes(b"gsk_secret\xff\x00")
    store_shared_key(key_file.parent)
    assert get_api_key("groq") is None
    assert "gsk_secret" not in caplog.text


def test_the_file_stays_when_the_key_could_not_be_stored(
    key_file: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(*_: str) -> None:
        raise keyring.errors.PasswordSetError

    monkeypatch.setattr(keyring, "set_password", refuse)
    store_shared_key(key_file.parent)
    assert key_file.exists()
    assert _SHARED not in caplog.text


def test_the_installer_puts_the_key_where_iris_looks_for_it() -> None:
    script = _INSTALLER.read_text(encoding="utf-8")
    assert f'File "/oname={SHARED_KEY_FILE_NAME}" "${{SHARED_KEY_FILE}}"' in script
    assert f'Delete "$INSTDIR\\{SHARED_KEY_FILE_NAME}"' in script


def test_the_typed_key_is_exported_and_remembered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    file = tmp_path / "exported.key"
    _export(monkeypatch, file, f" {_SHARED} ")
    assert file.read_text(encoding="ascii") == _SHARED
    file.unlink()
    _export(monkeypatch, file, "")
    assert file.read_text(encoding="ascii") == _SHARED
    assert _SHARED not in capsys.readouterr().out


@pytest.mark.parametrize("typed", ["", "pas une clé"])
def test_no_file_is_written_without_a_real_key(
    typed: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "exported.key"
    with pytest.raises(SystemExit, match="gsk_"):
        _export(monkeypatch, file, typed)
    assert not file.exists()
