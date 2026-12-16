"""Tests de `shared/app_autostart.py` (registre simulé, jamais le vrai registre Windows).

Ce fichier entier est ignoré hors Windows : `winreg` (module standard
Windows-only) n'existe pas sur macOS/Linux, la fixture `_fake_registry`
plante donc dès l'import — voir `tests/test_app_autostart_platform_guard.py`
pour le comportement réel (no-op) attendu sur les autres OS.
"""

from __future__ import annotations

import sys
from typing import Any

import pytest

from shared import app_autostart

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="winreg n'existe que sur Windows")


class _FakeKey:
    """Remplace le handle de clé retourné par `winreg.OpenKey` (context manager)."""

    def __enter__(self) -> _FakeKey:
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None


@pytest.fixture(autouse=True)
def _fake_registry(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Remplace `winreg` par un registre en mémoire isolé pour chaque test."""
    import winreg

    store: dict[str, Any] = {}

    def fake_open_key(hkey: object, subkey: str, reserved: int = 0, access: int = 0) -> _FakeKey:
        del hkey, subkey, reserved, access
        return _FakeKey()

    def fake_query_value_ex(key: _FakeKey, value_name: str) -> tuple[Any, int]:
        del key
        if value_name not in store:
            raise FileNotFoundError
        return store[value_name], winreg.REG_SZ

    def fake_set_value_ex(
        key: _FakeKey, value_name: str, reserved: int, value_type: int, value: Any
    ) -> None:
        del key, reserved, value_type
        store[value_name] = value

    def fake_delete_value(key: _FakeKey, value_name: str) -> None:
        del key
        if value_name not in store:
            raise FileNotFoundError
        del store[value_name]

    monkeypatch.setattr(winreg, "OpenKey", fake_open_key)
    monkeypatch.setattr(winreg, "QueryValueEx", fake_query_value_ex)
    monkeypatch.setattr(winreg, "SetValueEx", fake_set_value_ex)
    monkeypatch.setattr(winreg, "DeleteValue", fake_delete_value)
    return store


def test_is_autostart_enabled_false_by_default() -> None:
    assert app_autostart.is_autostart_enabled() is False


def test_set_autostart_enabled_true_then_reads_back_true() -> None:
    app_autostart.set_autostart_enabled(True)
    assert app_autostart.is_autostart_enabled() is True


def test_set_autostart_enabled_false_after_true_reads_back_false() -> None:
    app_autostart.set_autostart_enabled(True)
    app_autostart.set_autostart_enabled(False)
    assert app_autostart.is_autostart_enabled() is False


def test_set_autostart_enabled_false_when_already_disabled_is_not_an_error() -> None:
    app_autostart.set_autostart_enabled(False)
    assert app_autostart.is_autostart_enabled() is False


def test_set_autostart_enabled_true_stores_a_launch_command_with_the_main_script(
    _fake_registry: dict[str, Any],
) -> None:
    app_autostart.set_autostart_enabled(True)
    assert "main.py" in _fake_registry["IrisAgent"]
    assert "pythonw.exe" in _fake_registry["IrisAgent"]


def test_set_autostart_enabled_true_points_to_the_frozen_executable_when_packaged(
    monkeypatch: pytest.MonkeyPatch, _fake_registry: dict[str, Any]
) -> None:
    """Une fois gelé par PyInstaller (`sys.frozen`), pointe sur l'exécutable, pas `main.py`."""
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Program Files\Iris\iris-agent.exe")

    app_autostart.set_autostart_enabled(True)

    assert _fake_registry["IrisAgent"] == '"C:\\Program Files\\Iris\\iris-agent.exe"'
