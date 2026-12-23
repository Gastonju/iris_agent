"""Tests de `shared/app_autostart.py` (registre simulé, jamais le vrai registre Windows).

Ce fichier entier est ignoré hors Windows : `winreg` (module standard
Windows-only) n'existe pas sur macOS/Linux — voir
`tests/test_app_autostart_platform_guard.py` pour le comportement réel
(no-op) attendu sur les autres OS. Le registre simulé lui-même vit dans
`tests/conftest.py` (`isolated_autostart`), partagé avec
`test_onboarding_wizard.py`.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

from shared import app_autostart

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="winreg n'existe que sur Windows")


@pytest.fixture(autouse=True)
def _fake_registry(isolated_autostart: dict[str, Any]) -> dict[str, Any]:
    """Toujours actif dans ce fichier (voir `conftest.isolated_autostart`)."""
    return isolated_autostart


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


def test_ensure_autostart_default_on_first_run_enables_it_when_marker_is_absent(
    tmp_path: Path, _fake_registry: dict[str, Any]
) -> None:
    app_autostart.ensure_autostart_default_on_first_run(marker_path=tmp_path / "marker")

    assert app_autostart.is_autostart_enabled() is True


def test_ensure_autostart_default_on_first_run_creates_the_marker_file(tmp_path: Path) -> None:
    marker_path = tmp_path / "marker"

    app_autostart.ensure_autostart_default_on_first_run(marker_path=marker_path)

    assert marker_path.exists()


def test_ensure_autostart_default_on_first_run_does_nothing_when_marker_already_exists(
    tmp_path: Path, _fake_registry: dict[str, Any]
) -> None:
    """Un marqueur déjà présent = un choix déjà fait (même "désactivé") — on n'y retouche jamais."""
    marker_path = tmp_path / "marker"
    marker_path.touch()
    app_autostart.set_autostart_enabled(False)

    app_autostart.ensure_autostart_default_on_first_run(marker_path=marker_path)

    assert app_autostart.is_autostart_enabled() is False


def test_ensure_autostart_default_on_first_run_does_not_reenable_after_an_explicit_opt_out(
    tmp_path: Path, _fake_registry: dict[str, Any]
) -> None:
    """Le marqueur est posé une seule fois : un refus explicite après coup doit rester respecté."""
    marker_path = tmp_path / "marker"
    app_autostart.ensure_autostart_default_on_first_run(marker_path=marker_path)
    app_autostart.set_autostart_enabled(False)

    app_autostart.ensure_autostart_default_on_first_run(marker_path=marker_path)

    assert app_autostart.is_autostart_enabled() is False
