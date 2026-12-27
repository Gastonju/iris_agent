"""Garde les achats de la personne et ses raisons d'acheter sur son PC, chiffrés.

Chaque fichier est illisible sans une clé tirée au hasard, rangée dans le trousseau du système. Si
ce trousseau ne répond pas, rien n'est écrit en clair, et rien n'est effacé : le module dit qu'il ne
peut pas l'ouvrir.

Les raisons ont leur propre fichier et leur propre clé : ce qui lit les achats pour l'assistant de
la personne (`iris_mcp.py`) ne peut donc pas les ouvrir par erreur.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from collections.abc import Callable, Sequence
from dataclasses import asdict, fields
from datetime import datetime
from pathlib import Path
from typing import Any, Generic, TypeVar

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from modules.portfolio.adapters.published_file import portfolio_dir
from modules.portfolio.adapters.system_vault import SystemVault, Vault
from modules.portfolio.adapters.typed_json import plain, require, typed
from modules.portfolio.entities.holding import Purchase
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.note import Note

_T = TypeVar("_T", Purchase, Note)
_NONCE_BYTES = 12
_KEY_BITS = 256


class LockedHoldings(Exception):
    """Le fichier existe, mais ne peut pas être ouvert ou enregistré sur ce PC."""


class _SealedFile(Generic[_T]):
    """Une liste, dans un seul fichier chiffré."""

    def __init__(
        self,
        path: Path,
        vault: Vault | None,
        key_name: str,
        magic: bytes,
        read: Callable[[Any], _T],
    ) -> None:
        """Ne lit rien encore.

        Args:
            path: Le fichier.
            vault: Où ranger la clé (le trousseau du système par défaut).
            key_name: Nom de la clé dans ce trousseau.
            magic: En tête du fichier, et vérifié avec lui : un autre fichier, ou une autre version,
                est refusé.
            read: Lit un élément. Lève `ValueError` ou `TypeError` s'il est impossible.
        """
        self._path, self._vault = path, vault or SystemVault()
        self._key_name, self._magic = key_name, magic
        self._read: Callable[[Any], _T] = read

    def load(self) -> tuple[_T, ...]:
        """Lit la liste, vide si la personne n'a jamais rien entré.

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
        if key is None or not sealed.startswith(self._magic):
            raise LockedHoldings("clé absente du trousseau, ou fichier inconnu")
        nonce_end = len(self._magic) + _NONCE_BYTES
        nonce, content = sealed[len(self._magic) : nonce_end], sealed[nonce_end:]
        try:
            rows = json.loads(AESGCM(key).decrypt(nonce, content, self._magic))
            return tuple(map(self._read, rows))
        except (InvalidTag, ValueError, TypeError, RecursionError) as error:
            raise LockedHoldings("contenu abîmé") from error

    def save(self, items: Sequence[_T]) -> None:
        """Remplace le fichier. L'ancien reste intact tant que le nouveau n'est pas complet.

        Args:
            items: Toute la liste.

        Raises:
            LockedHoldings: Le trousseau refuse la clé, le disque le fichier, ou la prochaine
                lecture refuserait un élément : mieux vaut le dire avant de remplacer l'ancien.
        """
        content = json.dumps(plain(tuple(asdict(item) for item in items))).encode()
        try:
            tuple(map(self._read, json.loads(content)))
        except (ValueError, TypeError) as error:
            raise LockedHoldings("élément impossible à relire") from error
        key = self._key() or self._new_key()
        nonce = os.urandom(_NONCE_BYTES)
        sealed = self._magic + nonce + AESGCM(key).encrypt(nonce, content, self._magic)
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
        saved = self._vault.read(self._key_name)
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
        if not self._vault.write(self._key_name, base64.b64encode(key).decode()):
            raise LockedHoldings("trousseau indisponible")
        return key


class HoldingsFile(_SealedFile[Purchase]):
    """Les achats."""

    def __init__(self, directory: Path | None = None, vault: Vault | None = None) -> None:
        """Ne lit rien encore.

        Args:
            directory: Dossier du fichier (`<données d'Iris>/portfolio` par défaut).
            vault: Où ranger la clé (le trousseau du système par défaut).
        """
        path = (directory or portfolio_dir()) / "mon-portefeuille.bin"
        magic = b"IRIS-PORTEFEUILLE-1\n"
        super().__init__(path, vault, "portfolio_holdings_key", magic, _purchase)


class NotesFile(_SealedFile[Note]):
    """Les raisons d'avoir chaque titre."""

    def __init__(self, directory: Path | None = None, vault: Vault | None = None) -> None:
        """Ne lit rien encore.

        Args:
            directory: Dossier du fichier (`<données d'Iris>/portfolio` par défaut).
            vault: Où ranger la clé (le trousseau du système par défaut).
        """
        path = (directory or portfolio_dir()) / "mes-raisons.bin"
        super().__init__(path, vault, "portfolio_notes_key", b"IRIS-RAISONS-1\n", _note)


def _exact(kind: type[_T], row: Any) -> _T:
    # Un champ ajouté par un Iris plus récent serait perdu au prochain enregistrement.
    require(set(row) == {field.name for field in fields(kind)}, "champs inattendus")
    found: _T = typed(kind, row)
    return found


def _note(row: Any) -> Note:
    note = _exact(Note, row)
    require(is_valid_isin(note.isin), "code ISIN")
    require(bool(note.why or note.doubt) and note.written_on <= note.checked_on, "raison")
    return note


def _purchase(row: Any) -> Purchase:
    purchase = _exact(Purchase, row)
    require(is_valid_isin(purchase.isin), "code ISIN")
    require(purchase.quantity > 0 <= purchase.price, "quantité ou prix")
    return purchase
