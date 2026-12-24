"""Accès centralisé aux clés API via le trousseau Windows (Credential Manager).

Point d'entrée unique pour toute clé API du projet (`security.md` : jamais de
clé en dur, jamais de `.env` en production). Utilise `keyring`, qui route vers
DPAPI/Credential Manager sur Windows — la clé reste chiffrée par l'OS, liée
au compte utilisateur.
"""

from __future__ import annotations

import logging

import keyring
import keyring.errors

logger = logging.getLogger(__name__)

_KEYRING_NAMESPACE = "iris_agent"


def shared_service(service: str) -> str:
    """Nom sous lequel est rangée la clé livrée avec l'app, à part de la clé personnelle."""
    return f"{service}_shared"


def get_api_key(service: str) -> str | None:
    """Lit la clé API d'un service depuis le trousseau Windows.

    La clé personnelle d'abord, sinon celle livrée avec l'app.

    Args:
        service: Nom du service (ex. "groq", "stripe").

    Returns:
        La clé si présente, sinon `None`. Ne logge jamais la valeur.
    """
    return _read(service) or _read(shared_service(service))


def _read(service: str) -> str | None:
    try:
        return keyring.get_password(_KEYRING_NAMESPACE, service)
    except keyring.errors.KeyringError:
        logger.warning("Impossible de lire la clé API du service '%s' depuis le trousseau", service)
        return None


def set_api_key(service: str, value: str) -> bool:
    """Enregistre la clé API d'un service dans le trousseau Windows.

    Args:
        service: Nom du service (ex. "groq", "stripe").
        value: Valeur de la clé. Jamais loggée.

    Returns:
        `True` si l'écriture a réussi, `False` sinon.
    """
    try:
        keyring.set_password(_KEYRING_NAMESPACE, service, value)
    except keyring.errors.KeyringError:
        logger.warning(
            "Impossible d'enregistrer la clé API du service '%s' dans le trousseau", service
        )
        return False
    return True


def delete_api_key(service: str) -> bool:
    """Supprime la clé API d'un service du trousseau Windows.

    Args:
        service: Nom du service (ex. "groq", "stripe").

    Returns:
        `True` si la suppression a réussi (ou si la clé n'existait déjà pas),
        `False` en cas d'erreur du trousseau.
    """
    try:
        keyring.delete_password(_KEYRING_NAMESPACE, service)
    except keyring.errors.PasswordDeleteError:
        return True
    except keyring.errors.KeyringError:
        logger.warning("Impossible de supprimer la clé API du service '%s' du trousseau", service)
        return False
    return True
