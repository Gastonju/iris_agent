"""Tests de `WindowsNotificationsGateway`, dont le no-op hors Windows.

Comme `test_app_autostart_platform_guard.py`, ces tests ne touchent jamais
`winreg` : ils simulent "ne pas être sur Windows" via `sys.platform`, donc
tournent sans modification sur un vrai macOS/Linux.
"""

from __future__ import annotations

import sys

import pytest

from modules.focus_guard.adapters.windows_notifications_gateway import (
    WindowsNotificationsGateway,
)


@pytest.mark.parametrize("fake_platform", ["darwin", "linux"])
def test_suppress_all_is_a_noop_off_windows(
    monkeypatch: pytest.MonkeyPatch, fake_platform: str
) -> None:
    """Hors Windows, `suppress_all` ne lève rien et ne touche pas `winreg`."""
    monkeypatch.setattr(sys, "platform", fake_platform)
    gateway = WindowsNotificationsGateway()

    gateway.suppress_all()

    assert gateway._previous_value is None


@pytest.mark.parametrize("fake_platform", ["darwin", "linux"])
def test_restore_is_a_noop_off_windows_and_resets_state(
    monkeypatch: pytest.MonkeyPatch, fake_platform: str
) -> None:
    """Hors Windows, `restore` ne lève rien et remet `_previous_value` à `None`."""
    monkeypatch.setattr(sys, "platform", fake_platform)
    gateway = WindowsNotificationsGateway()
    gateway._previous_value = 1

    gateway.restore()

    assert gateway._previous_value is None
