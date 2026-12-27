"""Rend un court texte privé illisible avant de l'écrire dans un fichier.

Chiffré en AES-256-GCM, avec une clé tirée au hasard et rangée dans le trousseau du système. Si ce
trousseau ne répond pas, il n'y a rien à écrire : jamais le texte en clair à la place.
"""

from __future__ import annotations

import base64
import binascii
import logging
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from shared.security.keyring_manager import get_long_secret, set_long_secret

logger = logging.getLogger(__name__)

_KEY_BITS = 256
_NONCE_BYTES = 12


def seal(text: str, key_name: str) -> str | None:
    """Chiffre `text`.

    Args:
        text: Texte à protéger. Jamais loggé.
        key_name: Nom de la clé dans le trousseau, créée au premier usage.

    Returns:
        Le texte chiffré, en caractères simples, ou `None` si le trousseau refuse la clé.
    """
    key = _key(key_name)
    if key is None:
        key = AESGCM.generate_key(_KEY_BITS)
        if not set_long_secret(key_name, base64.b64encode(key).decode()):
            return None
    nonce = os.urandom(_NONCE_BYTES)
    sealed = nonce + AESGCM(key).encrypt(nonce, text.encode(), key_name.encode())
    return base64.b64encode(sealed).decode()


def unseal(sealed: str, key_name: str) -> str | None:
    """Relit un texte chiffré par `seal`.

    Args:
        sealed: Texte chiffré, lu dans un fichier : il a pu être abîmé ou modifié.
        key_name: Nom de la clé qui l'a chiffré.

    Returns:
        Le texte, ou `None` si la clé manque ou si le contenu a changé.
    """
    key = _key(key_name)
    if key is None:
        logger.warning("Texte chiffré illisible : pas de clé dans le trousseau.")
        return None
    try:
        content = base64.b64decode(sealed, validate=True)
        nonce, hidden = content[:_NONCE_BYTES], content[_NONCE_BYTES:]
        return AESGCM(key).decrypt(nonce, hidden, key_name.encode()).decode()
    except (InvalidTag, ValueError):
        logger.warning("Texte chiffré illisible : contenu abîmé, ou autre clé.")
        return None


def _key(name: str) -> bytes | None:
    try:
        key = base64.b64decode(get_long_secret(name) or "", validate=True)
    except binascii.Error:
        return None
    return key if len(key) * 8 == _KEY_BITS else None
