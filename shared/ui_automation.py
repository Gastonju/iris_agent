"""Connexion à UI Automation, l'accès Windows prévu pour les lecteurs d'écran."""

from __future__ import annotations

from typing import Any

# Identifiant fixe de l'API Windows (UIAutomationClient.h).
_CLSID_CUIAUTOMATION8 = "{e22ad333-b25f-460c-83d0-0581107395c9}"
_CONNECTION_TIMEOUT_MS = 500


def connect(*, transaction_timeout_ms: int) -> tuple[Any, Any]:
    """Ouvre une connexion, à n'utiliser que depuis le fil qui l'a ouverte (règle COM).

    Args:
        transaction_timeout_ms: Attente maximale d'une réponse de l'application visée.

    Returns:
        `(automation, api)` : l'objet principal, et le module qui décrit les interfaces.
    """
    import comtypes
    import comtypes.client

    comtypes.CoInitialize()
    api = comtypes.client.GetModule("UIAutomationCore.dll")
    automation = comtypes.client.CreateObject(_CLSID_CUIAUTOMATION8, interface=api.IUIAutomation2)
    automation.ConnectionTimeout = _CONNECTION_TIMEOUT_MS
    automation.TransactionTimeout = transaction_timeout_ms
    return automation, api
