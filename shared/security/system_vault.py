"""Trousseau du système, où sont rangées les clés du module : jamais dans un fichier."""

from __future__ import annotations

from typing import Protocol

from shared.security.keyring_manager import (
    delete_long_secret,
    get_long_secret,
    set_long_secret,
)


class Vault(Protocol):
    """Où ranger une clé."""

    def read(self, name: str) -> str | None:
        """La clé, `None` si elle n'existe pas ou si le trousseau ne répond pas."""
        ...

    def write(self, name: str, value: str) -> bool:
        """Range la clé. Faux si le trousseau refuse."""
        ...

    def delete(self, name: str) -> None:
        """Efface la clé, si elle existe."""
        ...


class SystemVault:
    """Trousseau de Windows, de macOS ou de Linux."""

    def read(self, name: str) -> str | None:
        """La clé, `None` si elle n'existe pas ou si le trousseau ne répond pas."""
        return get_long_secret(name)

    def write(self, name: str, value: str) -> bool:
        """Range la clé. Faux si le trousseau refuse."""
        return set_long_secret(name, value)

    def delete(self, name: str) -> None:
        """Efface la clé, si elle existe."""
        delete_long_secret(name)
