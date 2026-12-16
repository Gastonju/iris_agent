"""Tests des implémentations non-Windows de `shared/app_autostart.py`.

Contrairement à `test_app_autostart.py` (registre Windows simulé), ce
fichier ne dépend jamais de `winreg` : il doit pouvoir tourner tel quel sur
un vrai macOS/Linux, pas seulement être simulé via `mypy --platform`. On
choisit la passerelle via `monkeypatch.setattr(platform, "system", ...)`,
ce qui reste valide même en exécutant réellement sur Windows (`_gateway()`
ne lit `platform.system()` qu'au moment de l'appel).

La passerelle Linux (fichier `.desktop` XDG) est testée de bout en bout,
pas juste "ne lève rien" : c'est de la pure logique fichier, vérifiable
sur n'importe quel OS, et vérifiée en plus pour de vrai dans WSL2 Ubuntu
lors de l'implémentation (voir `registry.md`).
"""

from __future__ import annotations

import platform
import sys
from pathlib import Path

import pytest

from shared import app_autostart


@pytest.fixture(autouse=True)
def _linux_autostart_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Redirige le dossier autostart XDG vers un répertoire jetable (jamais le vrai `~/.config`)."""
    monkeypatch.setattr(app_autostart, "_LINUX_AUTOSTART_DIR", tmp_path / "autostart")


def test_is_autostart_enabled_is_always_false_on_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    """macOS n'a pas encore d'implémentation réelle : toujours `False`."""
    monkeypatch.setattr(platform, "system", lambda: "Darwin")

    assert app_autostart.is_autostart_enabled() is False


@pytest.mark.parametrize("enabled", [True, False])
def test_set_autostart_enabled_is_a_noop_on_macos(
    monkeypatch: pytest.MonkeyPatch, enabled: bool
) -> None:
    """macOS n'a pas encore d'implémentation réelle : `set_autostart_enabled` ne lève rien."""
    monkeypatch.setattr(platform, "system", lambda: "Darwin")

    app_autostart.set_autostart_enabled(enabled)

    assert app_autostart.is_autostart_enabled() is False


def test_linux_autostart_is_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")

    assert app_autostart.is_autostart_enabled() is False


def test_linux_set_autostart_enabled_true_then_reads_back_true(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")

    app_autostart.set_autostart_enabled(True)

    assert app_autostart.is_autostart_enabled() is True


def test_linux_set_autostart_enabled_false_after_true_reads_back_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")

    app_autostart.set_autostart_enabled(True)
    app_autostart.set_autostart_enabled(False)

    assert app_autostart.is_autostart_enabled() is False


def test_linux_set_autostart_enabled_false_when_already_disabled_is_not_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")

    app_autostart.set_autostart_enabled(False)

    assert app_autostart.is_autostart_enabled() is False


def test_linux_set_autostart_enabled_true_writes_a_desktop_entry_with_the_main_script(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")

    app_autostart.set_autostart_enabled(True)

    desktop_file = app_autostart._LINUX_AUTOSTART_DIR / app_autostart._LINUX_DESKTOP_FILE_NAME
    content = desktop_file.read_text(encoding="utf-8")
    assert "[Desktop Entry]" in content
    assert "main.py" in content


def test_linux_set_autostart_enabled_true_points_to_the_frozen_executable_when_packaged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Une fois gelé par PyInstaller (`sys.frozen`), pointe sur l'exécutable, pas `main.py`."""
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", "/opt/iris-agent/iris-agent")

    app_autostart.set_autostart_enabled(True)

    desktop_file = app_autostart._LINUX_AUTOSTART_DIR / app_autostart._LINUX_DESKTOP_FILE_NAME
    content = desktop_file.read_text(encoding="utf-8")
    assert 'Exec="/opt/iris-agent/iris-agent"\n' in content
    assert "main.py" not in content
