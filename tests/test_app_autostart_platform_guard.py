"""Vérifie le no-op hors Windows de `shared/app_autostart.py`.

Contrairement à `test_app_autostart.py`, ce fichier ne dépend jamais de
`winreg` : il doit pouvoir tourner tel quel sur un vrai macOS/Linux (pas
seulement être validé par `mypy --platform`). On simule "ne pas être sur
Windows" via `monkeypatch.setattr(sys, "platform", ...)`, ce qui reste
valide même en exécutant réellement sur Windows (le module ne lit
`sys.platform` qu'au moment de l'appel).
"""

from __future__ import annotations

import sys

import pytest

from shared import app_autostart


@pytest.mark.parametrize("fake_platform", ["darwin", "linux"])
def test_is_autostart_enabled_is_always_false_off_windows(
    monkeypatch: pytest.MonkeyPatch, fake_platform: str
) -> None:
    """Hors Windows, `is_autostart_enabled` renvoie `False` sans toucher `winreg`."""
    monkeypatch.setattr(sys, "platform", fake_platform)

    assert app_autostart.is_autostart_enabled() is False


@pytest.mark.parametrize("fake_platform", ["darwin", "linux"])
@pytest.mark.parametrize("enabled", [True, False])
def test_set_autostart_enabled_is_a_noop_off_windows(
    monkeypatch: pytest.MonkeyPatch, fake_platform: str, enabled: bool
) -> None:
    """Hors Windows, `set_autostart_enabled` ne lève rien et ne touche pas `winreg`."""
    monkeypatch.setattr(sys, "platform", fake_platform)

    app_autostart.set_autostart_enabled(enabled)
