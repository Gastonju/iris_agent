"""Tests de `shared/animation_preference.py` (réglage système "Effets d'animation")."""

from __future__ import annotations

import platform
import subprocess
import sys

import pytest

from shared import animation_preference
from shared.animation_preference import (
    _LinuxAnimationGateway,
    _MacAnimationGateway,
    animations_enabled,
)


class TestGatewayDispatch:
    """`animations_enabled()` choisit la passerelle selon `platform.system()`."""

    def test_uses_linux_gateway_on_linux(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: _completed("true"))

        assert animations_enabled() is True

    def test_uses_mac_gateway_on_macos(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(platform, "system", lambda: "Darwin")

        assert animations_enabled() is True


class TestMacGateway:
    """macOS n'a pas encore d'implémentation réelle : toujours activé."""

    def test_always_reports_enabled(self) -> None:
        assert _MacAnimationGateway().animations_enabled() is True


def _completed(stdout: str) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=0, stdout=stdout, stderr="")


class TestLinuxGateway:
    """`gsettings` est entièrement simulé : jamais de vrai bureau GNOME requis."""

    def test_reports_enabled_when_gsettings_says_true(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: _completed("true\n"))

        assert _LinuxAnimationGateway().animations_enabled() is True

    def test_reports_disabled_when_gsettings_says_false(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: _completed("false\n"))

        assert _LinuxAnimationGateway().animations_enabled() is False

    def test_fails_open_when_gsettings_is_absent(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
            raise FileNotFoundError("gsettings introuvable")

        monkeypatch.setattr(subprocess, "run", fake_run)

        assert _LinuxAnimationGateway().animations_enabled() is True

    def test_fails_open_on_timeout(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def fake_run(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
            raise subprocess.TimeoutExpired(cmd="gsettings", timeout=2)

        monkeypatch.setattr(subprocess, "run", fake_run)

        assert _LinuxAnimationGateway().animations_enabled() is True


@pytest.mark.skipif(
    sys.platform != "win32", reason="SystemParametersInfoW n'existe que sur Windows"
)
class TestWindowsGateway:
    """`SystemParametersInfoW` est entièrement simulé : jamais le vrai réglage système."""

    def test_reports_enabled_when_the_system_call_returns_true(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import ctypes

        from shared.animation_preference import _WindowsAnimationGateway

        def fake_spi(_action: int, _param: int, value_ptr: object, _win_ini: int) -> int:
            ctypes.cast(value_ptr, ctypes.POINTER(ctypes.c_int))[0] = 1
            return 1

        monkeypatch.setattr(ctypes.windll.user32, "SystemParametersInfoW", fake_spi)

        assert _WindowsAnimationGateway().animations_enabled() is True

    def test_reports_disabled_when_the_system_call_returns_false(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import ctypes

        from shared.animation_preference import _WindowsAnimationGateway

        def fake_spi(_action: int, _param: int, value_ptr: object, _win_ini: int) -> int:
            ctypes.cast(value_ptr, ctypes.POINTER(ctypes.c_int))[0] = 0
            return 1

        monkeypatch.setattr(ctypes.windll.user32, "SystemParametersInfoW", fake_spi)

        assert _WindowsAnimationGateway().animations_enabled() is False

    def test_fails_open_when_the_system_call_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import ctypes

        from shared.animation_preference import _WindowsAnimationGateway

        def fake_spi(*_args: object) -> int:
            raise OSError("API indisponible")

        monkeypatch.setattr(ctypes.windll.user32, "SystemParametersInfoW", fake_spi)

        assert _WindowsAnimationGateway().animations_enabled() is True

    def test_fails_open_when_the_system_call_itself_reports_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import ctypes

        from shared.animation_preference import _WindowsAnimationGateway

        monkeypatch.setattr(ctypes.windll.user32, "SystemParametersInfoW", lambda *_a: 0)

        assert _WindowsAnimationGateway().animations_enabled() is True


def test_module_exports_a_public_entry_point() -> None:
    """Garde-fou : `animations_enabled` reste bien le point d'entrée public du module."""
    assert animation_preference.animations_enabled is animations_enabled
