"""Tests de `WindowsNotificationsGateway`, dont l'arrêt brutal d'Iris en Deep Work.

`winreg` est remplacé par un faux module : ces tests ne touchent jamais le vrai
registre et tournent aussi sur macOS/Linux.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

from modules.focus_guard.adapters.windows_notifications_gateway import (
    WindowsNotificationsGateway,
)


class _FakeKey:
    def __enter__(self) -> _FakeKey:
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None


class _FakeRegistry:
    """Valeurs du faux registre ; `broken` simule un accès refusé."""

    def __init__(self) -> None:
        self.values: dict[str, int] = {}
        self.broken = False

    def open_key(self, *args: object) -> _FakeKey:
        del args
        if self.broken:
            raise PermissionError
        return _FakeKey()

    def query(self, key: _FakeKey, name: str) -> tuple[int, int]:
        del key
        if name not in self.values:
            raise FileNotFoundError
        return self.values[name], 4

    def set(self, key: _FakeKey, name: str, reserved: int, kind: int, value: int) -> None:
        del key, reserved, kind
        self.values[name] = value


@pytest.fixture
def registry(monkeypatch: pytest.MonkeyPatch) -> _FakeRegistry:
    fake = _FakeRegistry()
    module = types.ModuleType("winreg")
    members = {
        "HKEY_CURRENT_USER": 0,
        "KEY_READ": 1,
        "KEY_WRITE": 2,
        "REG_DWORD": 4,
        "OpenKey": fake.open_key,
        "QueryValueEx": fake.query,
        "SetValueEx": fake.set,
    }
    for name, member in members.items():
        setattr(module, name, member)
    monkeypatch.setitem(sys.modules, "winreg", module)
    monkeypatch.setattr(sys, "platform", "win32")
    return fake


@pytest.fixture
def marker(tmp_path: Path) -> Path:
    return tmp_path / "notifications_cut"


@pytest.mark.parametrize("initial", [{}, {"ToastEnabled": 1}], ids=["jamais réglé", "actives"])
def test_notifications_are_cut_then_given_back(
    registry: _FakeRegistry, marker: Path, initial: dict[str, int]
) -> None:
    registry.values.update(initial)
    gateway = WindowsNotificationsGateway(marker)

    gateway.suppress_all()
    assert registry.values["ToastEnabled"] == 0

    gateway.restore()
    assert registry.values["ToastEnabled"] == 1
    assert not marker.exists()


def test_notifications_come_back_at_the_next_launch_after_a_crash(
    registry: _FakeRegistry, marker: Path
) -> None:
    registry.values["ToastEnabled"] = 1
    WindowsNotificationsGateway(marker).suppress_all()  # puis plantage : jamais de `restore`

    WindowsNotificationsGateway(marker).restore()

    assert registry.values["ToastEnabled"] == 1


def test_a_second_deep_work_after_a_crash_still_gives_notifications_back(
    registry: _FakeRegistry, marker: Path
) -> None:
    """La valeur "coupées" laissée par le plantage était prise pour le choix de l'utilisateur."""
    registry.values["ToastEnabled"] = 1
    WindowsNotificationsGateway(marker).suppress_all()
    relaunched = WindowsNotificationsGateway(marker)

    relaunched.suppress_all()
    relaunched.restore()

    assert registry.values["ToastEnabled"] == 1


def test_notifications_turned_off_by_the_user_stay_off(
    registry: _FakeRegistry, marker: Path
) -> None:
    registry.values["ToastEnabled"] = 0
    gateway = WindowsNotificationsGateway(marker)

    gateway.suppress_all()
    gateway.restore()

    assert registry.values["ToastEnabled"] == 0


def test_launching_without_a_previous_crash_touches_nothing(
    registry: _FakeRegistry, marker: Path
) -> None:
    WindowsNotificationsGateway(marker).restore()

    assert registry.values == {}


def test_a_failed_restore_is_tried_again_at_the_next_launch(
    registry: _FakeRegistry, marker: Path
) -> None:
    gateway = WindowsNotificationsGateway(marker)
    gateway.suppress_all()
    registry.broken = True
    gateway.restore()  # ne doit lever aucune exception

    registry.broken = False
    WindowsNotificationsGateway(marker).restore()

    assert registry.values["ToastEnabled"] == 1


def test_an_unreadable_registry_never_blocks_deep_work(
    registry: _FakeRegistry, marker: Path
) -> None:
    registry.broken = True

    WindowsNotificationsGateway(marker).suppress_all()  # ne doit lever aucune exception

    assert not marker.exists()


@pytest.mark.parametrize("fake_platform", ["darwin", "linux"])
def test_it_does_nothing_off_windows(
    registry: _FakeRegistry, marker: Path, monkeypatch: pytest.MonkeyPatch, fake_platform: str
) -> None:
    monkeypatch.setattr(sys, "platform", fake_platform)
    gateway = WindowsNotificationsGateway(marker)

    gateway.suppress_all()
    gateway.restore()

    assert registry.values == {}
    assert not marker.exists()
