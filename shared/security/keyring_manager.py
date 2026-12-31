"""Accès centralisé aux clés API via le trousseau Windows (Credential Manager).

Point d'entrée unique pour toute clé API du projet (`security.md` : jamais de
clé en dur, jamais de `.env` en production). Utilise `keyring`, qui route vers
DPAPI/Credential Manager sur Windows — la clé reste chiffrée par l'OS, liée
au compte utilisateur.

Un trousseau en panne ne doit jamais arrêter Iris : toute erreur y est attrapée, et pas seulement
`KeyringError`. Sous Windows, `keyring` laisse passer celles du système (`pywintypes.error`).
"""

from __future__ import annotations

import logging

import keyring
import keyring.errors

logger = logging.getLogger(__name__)

_KEYRING_NAMESPACE = "iris_agent"
# Le trousseau de Windows refuse plus de 1 280 caractères ; un accès Microsoft peut en avoir plus.
_PART_CHARS = 1000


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
    except Exception:  # Voir le docstring du module.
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
    except Exception:  # Voir le docstring du module.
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
    except Exception:  # Voir le docstring du module.
        logger.warning("Impossible de supprimer la clé API du service '%s' du trousseau", service)
        return False
    return True


def get_long_secret(name: str) -> str | None:
    """Lit un secret rangé par `set_long_secret`, `None` s'il n'y en a pas."""
    parts: list[str] = []
    while (part := _read(_part_name(name, len(parts)))) is not None:
        parts.append(part)
    return "".join(parts) or None


def set_long_secret(name: str, value: str) -> bool:
    """Range un secret de n'importe quelle longueur, en plusieurs morceaux.

    Args:
        name: Nom du secret.
        value: Sa valeur. Jamais loggée.

    Returns:
        `False` si le trousseau refuse : rien n'est gardé.
    """
    parts = [value[start : start + _PART_CHARS] for start in range(0, len(value), _PART_CHARS)]
    if not all(set_api_key(_part_name(name, index), part) for index, part in enumerate(parts)):
        delete_long_secret(name)
        return False
    # L'ancien secret pouvait être plus long.
    _delete_parts(name, len(parts))
    return True


def delete_long_secret(name: str) -> bool:
    """Efface un secret rangé par `set_long_secret`, s'il existe. Faux si le trousseau refuse."""
    return _delete_parts(name, 0)


def _delete_parts(name: str, index: int) -> bool:
    while _read(_part_name(name, index)) is not None:
        if not delete_api_key(_part_name(name, index)):
            return False
        index += 1
    return True


def _part_name(name: str, index: int) -> str:
    return f"{name}_{index}"
