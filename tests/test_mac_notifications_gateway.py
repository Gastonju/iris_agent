"""Tests de `MacNotificationsGateway` — no-op volontaire tant qu'aucun Mac n'est testable."""

from __future__ import annotations

from modules.focus_guard.adapters.mac_notifications_gateway import MacNotificationsGateway


def test_suppress_all_and_restore_are_safe_noops() -> None:
    """Ni `suppress_all` ni `restore` ne lèvent, et il n'y a aucun état à vérifier."""
    gateway = MacNotificationsGateway()

    gateway.suppress_all()
    gateway.restore()
