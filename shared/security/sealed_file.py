"""Un fichier privé, illisible hors de ce PC.

Il est chiffré en AES-256-GCM, avec une clé tirée au hasard, rangée dans le trousseau du système. Si
ce trousseau ne répond pas, rien n'est écrit en clair, et rien n'est effacé : le module dit qu'il ne
peut pas l'ouvrir.
"""

from __future__ import annotations

import base64
import json
import os
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Any, Generic, TypeVar

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from shared.security.system_vault import SystemVault, Vault
from shared.typed_json import plain

_T = TypeVar("_T")
_NONCE_BYTES = 12
_KEY_BITS = 256


class LockedFile(Exception):
    """Le fichier existe, mais ne peut pas être ouvert ou enregistré sur ce PC."""


class SealedFile(Generic[_T]):
    """Un contenu, dans un seul fichier chiffré."""

    def __init__(
        self,
        path: Path,
        vault: Vault | None,
        key_name: str,
        magic: bytes,
        read: Callable[[Any], _T],
        empty: _T,
    ) -> None:
        """Ne lit rien encore.

        Args:
            path: Le fichier.
            vault: Où ranger la clé (le trousseau du système par défaut).
            key_name: Nom de la clé dans ce trousseau.
            magic: En tête du fichier, et vérifié avec lui : un autre fichier, ou une autre version,
                est refusé.
            read: Lit le contenu, tel que JSON le rend. Lève `ValueError` ou `TypeError` s'il est
                impossible.
            empty: Contenu tant que le fichier n'existe pas.
        """
        self._path, self._vault = path, vault or SystemVault()
        self._key_name, self._magic = key_name, magic
        self._read, self._empty = read, empty

    def load(self) -> _T:
        """Lit le contenu, vide si la personne n'a jamais rien entré.

        Raises:
            LockedFile: Le fichier existe, mais la clé manque ou ne l'ouvre pas.
        """
        try:
            sealed = self._path.read_bytes()
        except FileNotFoundError:
            return self._empty
        except OSError as error:
            raise LockedFile("fichier illisible") from error
        key = self._key()
        if key is None or not sealed.startswith(self._magic):
            raise LockedFile("clé absente du trousseau, ou fichier inconnu")
        nonce_end = len(self._magic) + _NONCE_BYTES
        nonce, content = sealed[len(self._magic) : nonce_end], sealed[nonce_end:]
        try:
            return self._read(json.loads(AESGCM(key).decrypt(nonce, content, self._magic)))
        except (InvalidTag, ValueError, TypeError, RecursionError) as error:
            raise LockedFile("contenu abîmé") from error

    def save(self, value: _T) -> None:
        """Remplace le fichier. L'ancien reste intact tant que le nouveau n'est pas complet.

        Args:
            value: Tout le contenu : une entité, ou une liste d'entités.

        Raises:
            LockedFile: Le trousseau refuse la clé, le disque le fichier, ou la prochaine
                lecture refuserait le contenu : mieux vaut le dire avant de remplacer l'ancien.
        """
        content = json.dumps(plain(value)).encode()
        try:
            self._read(json.loads(content))
        except (ValueError, TypeError) as error:
            raise LockedFile("contenu impossible à relire") from error
        key = self._key() or self._new_key()
        nonce = os.urandom(_NONCE_BYTES)
        sealed = self._magic + nonce + AESGCM(key).encrypt(nonce, content, self._magic)
        temporary = self._path.with_suffix(".tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_bytes(sealed)
            temporary.replace(self._path)
        except OSError as error:
            raise LockedFile("écriture impossible") from error

    def set_aside(self, now: datetime) -> None:
        """Met de côté un fichier qui ne s'ouvre plus, sans l'effacer.

        Args:
            now: Date et heure, écrites dans son nouveau nom.

        Raises:
            LockedFile: Le disque refuse.
        """
        try:
            self._path.rename(self._path.with_suffix(f".{now:%Y%m%d-%H%M%S}.bin"))
        except FileNotFoundError:
            return
        except OSError as error:
            raise LockedFile("fichier impossible à déplacer") from error

    def erase(self) -> None:
        """Efface pour de bon le contenu, sa clé, et les fichiers mis de côté.

        Raises:
            LockedFile: Le disque refuse, et rien n'a changé.
        """
        try:
            self._path.unlink(missing_ok=True)
        except OSError as error:
            raise LockedFile("fichier impossible à effacer") from error
        # Sans sa clé, une copie que le disque refuserait d'effacer reste illisible pour toujours.
        self._vault.delete(self._key_name)
        for copy in self._path.parent.glob(f"{self._path.stem}.*"):
            with suppress(OSError):
                copy.unlink()

    def _key(self) -> bytes | None:
        saved = self._vault.read(self._key_name)
        try:
            key = base64.b64decode(saved or "", validate=True)
        except ValueError:
            return None
        return key if len(key) * 8 == _KEY_BITS else None

    def _new_key(self) -> bytes:
        if self._path.exists():
            # Une nouvelle clé rendrait l'ancien fichier définitivement illisible.
            raise LockedFile("clé absente du trousseau")
        key = AESGCM.generate_key(_KEY_BITS)
        if not self._vault.write(self._key_name, base64.b64encode(key).decode()):
            raise LockedFile("trousseau indisponible")
        return key
