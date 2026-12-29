"""La clé de la personne chez Enable Banking, gardée dans le trousseau du système.

Elle n'est jamais dans l'application installée ni dans le dépôt : `scripts/import_bank_key.py` la
range, une fois, sur le PC de son propriétaire. Sans elle, la connexion directe n'existe pas.
"""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass, field

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from shared.security.keyring_manager import (
    delete_long_secret,
    get_long_secret,
    set_long_secret,
)

_KEYRING_ENTRY = "enable_banking"
_APPLICATION = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
_SMALLEST_KEY_BITS = 2048
_TOKEN_LIFE_S = 3600


@dataclass(frozen=True)
class BankKey:
    """L'application déclarée par la personne, et sa clé privée."""

    application: str = field(repr=False)
    private: rsa.RSAPrivateKey = field(repr=False)

    def token(self, now: float) -> str:
        """Jeton d'une heure, qui prouve qu'une demande vient de cette application.

        Args:
            now: Heure, en secondes depuis 1970.
        """
        start = int(now)
        header = {"typ": "JWT", "alg": "RS256", "kid": self.application}
        body = {
            "iss": "enablebanking.com",
            "aud": "api.enablebanking.com",
            "iat": start,
            "exp": start + _TOKEN_LIFE_S,
        }
        signed = f"{_encoded(json.dumps(header).encode())}.{_encoded(json.dumps(body).encode())}"
        proof = self.private.sign(signed.encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{signed}.{_encoded(proof)}"


def read_key(application: str, pem: str) -> BankKey:
    """Vérifie une clé.

    Args:
        application: Numéro de l'application chez le service : le nom du fichier de la clé.
        pem: Contenu de ce fichier.

    Raises:
        ValueError: Ce n'est pas une clé privée RSA assez longue, ou pas un numéro d'application. Le
            texte de l'erreur ne contient ni l'un ni l'autre.
    """
    if not _APPLICATION.fullmatch(application):
        raise ValueError("numéro d'application inattendu")
    try:
        private = serialization.load_pem_private_key(pem.encode(), password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise ValueError("clé illisible") from None
    if not isinstance(private, rsa.RSAPrivateKey) or private.key_size < _SMALLEST_KEY_BITS:
        raise ValueError("clé d'une autre sorte")
    return BankKey(application, private)


def save_key(application: str, pem: str) -> bool:
    """Range une clé dans le trousseau, à la place de l'ancienne.

    Args:
        application: Numéro de l'application.
        pem: Sa clé privée.

    Returns:
        Faux si le trousseau refuse.

    Raises:
        ValueError: La clé n'est pas la bonne (voir `read_key`).
    """
    read_key(application, pem)
    return set_long_secret(_KEYRING_ENTRY, f"{application}\n{pem}")


def load_key() -> BankKey | None:
    """La clé de ce PC, `None` sans elle. Lente (le trousseau) : jamais sur le fil Qt."""
    application, _, pem = (get_long_secret(_KEYRING_ENTRY) or "").partition("\n")
    try:
        return read_key(application, pem)
    except ValueError:
        return None


def forget_key() -> bool:
    """Efface la clé du trousseau, si elle y est.

    Returns:
        Faux si elle y est peut-être encore. Un trousseau muet se lit comme un trousseau vide : Iris
        écrit d'abord par-dessus la clé, ce qui prouve qu'il répond.
    """
    cover = "-" * max(len(get_long_secret(_KEYRING_ENTRY) or ""), 1)
    is_covered = set_long_secret(_KEYRING_ENTRY, cover)
    delete_long_secret(_KEYRING_ENTRY)
    return is_covered and get_long_secret(_KEYRING_ENTRY) is None


def _encoded(content: bytes) -> str:
    return base64.urlsafe_b64encode(content).rstrip(b"=").decode()
