"""Tests de `LinuxNotificationsGateway` (coupure des bannières GNOME via `gsettings`).

`subprocess.run` est entièrement simulé : aucun test ne doit dépendre d'un
vrai `gsettings`/bureau GNOME installé sur la machine qui exécute la suite.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from modules.focus_guard.adapters.linux_notifications_gateway import (
    LinuxNotificationsGateway,
)


class _FakeGsettings:
    """`gsettings` en mémoire ; `missing` simule un bureau non-GNOME."""

    def __init__(self) -> None:
        self.banners = "true"
        self.missing = False

    def run(self, args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        if self.missing:
            raise FileNotFoundError("gsettings introuvable")
        assert args[0] == "gsettings"
        assert args[2:4] == ["org.gnome.desktop.notifications", "show-banners"]
        if args[1] == "set":
            self.banners = args[4]
        return subprocess.CompletedProcess(args, 0, stdout=f"{self.banners}\n", stderr="")


@pytest.fixture
def gsettings(monkeypatch: pytest.MonkeyPatch) -> _FakeGsettings:
    fake = _FakeGsettings()
    monkeypatch.setattr(subprocess, "run", fake.run)
    return fake


@pytest.fixture
def marker(tmp_path: Path) -> Path:
    return tmp_path / "notifications_cut"


def test_banners_are_cut_then_given_back(gsettings: _FakeGsettings, marker: Path) -> None:
    gateway = LinuxNotificationsGateway(marker)

    gateway.suppress_all()
    assert gsettings.banners == "false"

    gateway.restore()
    assert gsettings.banners == "true"
    assert not marker.exists()


def test_banners_come_back_after_a_crash_even_with_a_second_deep_work(
    gsettings: _FakeGsettings, marker: Path
) -> None:
    LinuxNotificationsGateway(marker).suppress_all()  # puis plantage : jamais de `restore`
    relaunched = LinuxNotificationsGateway(marker)

    relaunched.suppress_all()
    relaunched.restore()

    assert gsettings.banners == "true"


def test_banners_turned_off_by_the_user_stay_off(gsettings: _FakeGsettings, marker: Path) -> None:
    gsettings.banners = "false"
    gateway = LinuxNotificationsGateway(marker)

    gateway.suppress_all()
    gateway.restore()

    assert gsettings.banners == "false"


def test_a_failed_restore_is_tried_again_at_the_next_launch(
    gsettings: _FakeGsettings, marker: Path
) -> None:
    gateway = LinuxNotificationsGateway(marker)
    gateway.suppress_all()
    gsettings.missing = True
    gateway.restore()  # ne doit lever aucune exception

    gsettings.missing = False
    LinuxNotificationsGateway(marker).restore()

    assert gsettings.banners == "true"


def test_a_desktop_without_gsettings_never_blocks_deep_work(
    gsettings: _FakeGsettings, marker: Path
) -> None:
    gsettings.missing = True

    LinuxNotificationsGateway(marker).suppress_all()  # ne doit lever aucune exception

    assert not marker.exists()
