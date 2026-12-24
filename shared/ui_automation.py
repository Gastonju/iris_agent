"""Connexion à UI Automation, l'accès Windows prévu pour les lecteurs d'écran."""

from __future__ import annotations

import re
from threading import Lock
from typing import Any

# Identifiants fixes de l'API Windows (UIAutomationClient.h).
_CLSID_CUIAUTOMATION8 = "{e22ad333-b25f-460c-83d0-0581107395c9}"
_VALUE_PROPERTY_ID = 30045
_CONNECTION_TIMEOUT_MS = 500
_PAGE_ADDRESS = re.compile(r"(https?|file)://", re.IGNORECASE)
# Les modules se connectent au même instant, au démarrage d'Iris. Sans attendre leur tour :
# au premier lancement, ils abîment le fichier écrit par `GetModule`, qui le reste ensuite ;
# aux suivants, le premier échange avec Windows échoue.
_connection_lock = Lock()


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
    with _connection_lock:
        api = comtypes.client.GetModule("UIAutomationCore.dll")
        automation = comtypes.client.CreateObject(
            _CLSID_CUIAUTOMATION8, interface=api.IUIAutomation2
        )
        automation.ConnectionTimeout = _CONNECTION_TIMEOUT_MS
        automation.TransactionTimeout = transaction_timeout_ms
        # Premier échange : la connexion ne s'établit vraiment qu'ici.
        automation.GetRootElement()
    return automation, api


def address_of(document: Any) -> str:
    """Adresse d'un document affiché par un navigateur, vide s'il n'en a pas."""
    value = document.GetCurrentPropertyValue(_VALUE_PROPERTY_ID)
    return value if isinstance(value, str) else ""


def is_displayed_page(document: Any) -> bool:
    """Page de l'onglet affiché : Firefox donne aussi celles de tous les autres onglets."""
    return bool(_PAGE_ADDRESS.match(address_of(document))) and not document.CurrentIsOffscreen
