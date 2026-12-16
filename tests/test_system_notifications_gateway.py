"""Tests de `system_notifications_gateway()` — dispatch Strategy selon l'OS courant."""

from __future__ import annotations

import platform

import pytest

from modules.focus_guard.adapters.linux_notifications_gateway import LinuxNotificationsGateway
from modules.focus_guard.adapters.mac_notifications_gateway import MacNotificationsGateway
from modules.focus_guard.adapters.system_notifications_gateway import (
    system_notifications_gateway,
)
from modules.focus_guard.adapters.windows_notifications_gateway import WindowsNotificationsGateway


def test_returns_windows_gateway_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Windows")

    assert isinstance(system_notifications_gateway(), WindowsNotificationsGateway)


def test_returns_linux_gateway_on_linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")

    assert isinstance(system_notifications_gateway(), LinuxNotificationsGateway)


def test_returns_mac_gateway_elsewhere(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Darwin")

    assert isinstance(system_notifications_gateway(), MacNotificationsGateway)
