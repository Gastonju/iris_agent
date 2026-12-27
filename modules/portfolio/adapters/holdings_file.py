"""Garde les achats de la personne sur son PC, chiffrés.

Le fichier est illisible sans une clé tirée au hasard, rangée dans le trousseau du système. Si ce
trousseau ne répond pas, rien n'est écrit en clair, et rien n'est effacé : le module dit qu'il ne
peut pas ouvrir le portefeuille.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from collections.abc import Sequence
from dataclasses import asdict, fields
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from modules.portfolio.adapters.published_file import portfolio_dir
from modules.portfolio.adapters.typed_json import plain, require, typed
from modules.portfolio.entities.holding import Purchase
from modules.portfolio.entities.isin import is_valid_isin
from shared.security.keyring_manager import get_long_secret, set_long_secret

_KEY_NAME = "portfolio_holdings_key"
_FILE_NAME = "mon-portefeuille.bin"
# En tête du fichier, et vérifié avec lui : un autre fichier, ou une autre version, est refusé.
_MAGIC = b"IRIS-PORTEFEUILLE-1\n"
_NONCE_BYTES = 12
_KEY_BITS = 256


class LockedHoldings(Exception):
    """Le portefeuille existe, mais ne peut pas être ouvert ou enregistré sur ce PC."""


class Vault(Protocol):
    """Où ranger la clé."""

    def read(self, name: str) -> str | None:
        """La clé, `None` si elle n'existe pas ou si le trousseau ne répond pas."""
        ...

    def write(self, name: str, value: str) -> bool:
        """Range la clé. Faux si le trousseau refuse."""
        ...


class _SystemVault:
    """Trousseau de Windows, de macOS ou de Linux."""

    def read(self, name: str) -> str | None:
        return get_long_secret(name)

    def write(self, name: str, value: str) -> bool:
        return set_long_secret(name, value)


class HoldingsFile:
    """Les achats, dans un seul fichier chiffré."""

    def __init__(self, directory: Path | None = None, vault: Vault | None = None) -> None:
        """Ne lit rien encore.

        Args:
            directory: Dossier du fichier (`<données d'Iris>/portfolio` par défaut).
            vault: Où ranger la clé (le trousseau du système par défaut).
        """
        self._path = (directory or portfolio_dir()) / _FILE_NAME
        self._vault = vault or _SystemVault()

    def load(self) -> tuple[Purchase, ...]:
        """Lit les achats. Aucun si la personne n'en a jamais entré.

        Raises:
            LockedHoldings: Le fichier existe, mais la clé manque ou ne l'ouvre pas.
        """
        try:
            sealed = self._path.read_bytes()
        except FileNotFoundError:
            return ()
        except OSError as error:
            raise LockedHoldings("fichier illisible") from error
        key = self._key()
        if key is None or not sealed.startswith(_MAGIC):
            raise LockedHoldings("clé absente du trousseau, ou fichier inconnu")
        nonce_end = len(_MAGIC) + _NONCE_BYTES
        nonce, content = sealed[len(_MAGIC) : nonce_end], sealed[nonce_end:]
        try:
            return tuple(map(_purchase, json.loads(AESGCM(key).decrypt(nonce, content, _MAGIC))))
        except (InvalidTag, ValueError, TypeError, RecursionError) as error:
            raise LockedHoldings("contenu abîmé") from error

    def save(self, purchases: Sequence[Purchase]) -> None:
        """Remplace le fichier. L'ancien reste intact tant que le nouveau n'est pas complet.

        Args:
            purchases: Tous les achats.

        Raises:
            LockedHoldings: Le trousseau refuse la clé, ou le disque le fichier.
        """
        key = self._key() or self._new_key()
        nonce = os.urandom(_NONCE_BYTES)
        content = json.dumps(plain(tuple(map(asdict, purchases)))).encode()
        sealed = _MAGIC + nonce + AESGCM(key).encrypt(nonce, content, _MAGIC)
        temporary = self._path.with_suffix(".tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_bytes(sealed)
            temporary.replace(self._path)
        except OSError as error:
            raise LockedHoldings("écriture impossible") from error

    def set_aside(self, now: datetime) -> None:
        """Met de côté un fichier qui ne s'ouvre plus, sans l'effacer.

        Args:
            now: Date et heure, écrites dans son nouveau nom.

        Raises:
            LockedHoldings: Le disque refuse.
        """
        try:
            self._path.rename(self._path.with_suffix(f".{now:%Y%m%d-%H%M%S}.bin"))
        except FileNotFoundError:
            return
        except OSError as error:
            raise LockedHoldings("fichier impossible à déplacer") from error

    def _key(self) -> bytes | None:
        saved = self._vault.read(_KEY_NAME)
        try:
            key = base64.b64decode(saved or "", validate=True)
        except binascii.Error:
            return None
        return key if len(key) * 8 == _KEY_BITS else None

    def _new_key(self) -> bytes:
        if self._path.exists():
            # Une nouvelle clé rendrait l'ancien fichier définitivement illisible.
            raise LockedHoldings("clé absente du trousseau")
        key = AESGCM.generate_key(_KEY_BITS)
        if not self._vault.write(_KEY_NAME, base64.b64encode(key).decode()):
            raise LockedHoldings("trousseau indisponible")
        return key


def _purchase(row: Any) -> Purchase:
    # Un champ ajouté par un Iris plus récent serait perdu au prochain enregistrement.
    require(set(row) == {field.name for field in fields(Purchase)}, "champs inattendus")
    purchase: Purchase = typed(Purchase, row)
    require(is_valid_isin(purchase.isin), "code ISIN")
    require(purchase.quantity > 0 <= purchase.price, "quantité ou prix")
    return purchase
