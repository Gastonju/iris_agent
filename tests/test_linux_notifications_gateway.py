"""Tests de `LinuxNotificationsGateway` (coupure des bannières GNOME via `gsettings`).

`subprocess.run` est entièrement simulé : aucun test ne doit dépendre d'un
vrai `gsettings`/bureau GNOME installé sur la machine qui exécute la suite.
"""

from __future__ import annotations

import subprocess

import pytest

from modules.focus_guard.adapters.linux_notifications_gateway import (
    LinuxNotificationsGateway,
)


def test_suppress_all_reads_then_disables_show_banners(monkeypatch: pytest.MonkeyPatch) -> None:
    """`suppress_all` lit la valeur courante puis la force à `false`."""
    calls: list[list[str]] = []

    def fake_run(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        if args[1] == "get":
            return subprocess.CompletedProcess(args, 0, stdout="true\n", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    gateway = LinuxNotificationsGateway()

    gateway.suppress_all()

    assert calls == [
        ["gsettings", "get", "org.gnome.desktop.notifications", "show-banners"],
        ["gsettings", "set", "org.gnome.desktop.notifications", "show-banners", "false"],
    ]
    assert gateway._previous_value == "true"


def test_restore_sets_back_the_previous_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """`restore` repose la valeur mémorisée par `suppress_all`, puis l'efface."""
    calls: list[list[str]] = []
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda args, **_kwargs: (
            calls.append(args) or subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        ),
    )
    gateway = LinuxNotificationsGateway()
    gateway._previous_value = "false"

    gateway.restore()

    assert calls == [
        ["gsettings", "set", "org.gnome.desktop.notifications", "show-banners", "false"]
    ]
    assert gateway._previous_value is None


def test_restore_defaults_to_true_without_a_previous_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sans `suppress_all` préalable, `restore` réactive les bannières par défaut."""
    calls: list[list[str]] = []
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda args, **_kwargs: (
            calls.append(args) or subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        ),
    )
    gateway = LinuxNotificationsGateway()

    gateway.restore()

    assert calls == [
        ["gsettings", "set", "org.gnome.desktop.notifications", "show-banners", "true"]
    ]


def test_suppress_all_is_a_noop_when_gsettings_is_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pas de `gsettings` sur la machine (bureau non-GNOME) : échec silencieux (fail-open)."""

    def fake_run(_args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("gsettings introuvable")

    monkeypatch.setattr(subprocess, "run", fake_run)
    gateway = LinuxNotificationsGateway()

    gateway.suppress_all()  # ne doit lever aucune exception

    assert gateway._previous_value is None


def test_restore_is_a_noop_when_gsettings_is_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Même fail-open côté `restore`, et l'état interne est quand même remis à `None`."""

    def fake_run(_args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("gsettings introuvable")

    monkeypatch.setattr(subprocess, "run", fake_run)
    gateway = LinuxNotificationsGateway()
    gateway._previous_value = "true"

    gateway.restore()  # ne doit lever aucune exception

    assert gateway._previous_value is None
