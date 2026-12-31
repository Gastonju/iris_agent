"""Garde les achats de la personne et ses raisons d'acheter sur son PC, chiffrés.

Les raisons ont leur propre fichier et leur propre clé : ce qui lit les achats pour l'assistant de
la personne (`iris_mcp.py`) ne peut donc pas les ouvrir par erreur.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import fields
from pathlib import Path
from typing import Any, TypeVar

from modules.portfolio.adapters.published_file import portfolio_dir
from modules.portfolio.entities.holding import Purchase
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.note import Note
from shared.security.sealed_file import SealedFile
from shared.security.system_vault import Vault
from shared.typed_json import require, typed

_T = TypeVar("_T", Purchase, Note)


class HoldingsFile(SealedFile[tuple[Purchase, ...]]):
    """Les achats."""

    def __init__(self, directory: Path | None = None, vault: Vault | None = None) -> None:
        """Ne lit rien encore.

        Args:
            directory: Dossier du fichier (`<données d'Iris>/portfolio` par défaut).
            vault: Où ranger la clé (le trousseau du système par défaut).
        """
        path = (directory or portfolio_dir()) / "mon-portefeuille.bin"
        magic = b"IRIS-PORTEFEUILLE-1\n"
        super().__init__(path, vault, "portfolio_holdings_key", magic, _each(_purchase), ())


class NotesFile(SealedFile[tuple[Note, ...]]):
    """Les raisons d'avoir chaque titre."""

    def __init__(self, directory: Path | None = None, vault: Vault | None = None) -> None:
        """Ne lit rien encore.

        Args:
            directory: Dossier du fichier (`<données d'Iris>/portfolio` par défaut).
            vault: Où ranger la clé (le trousseau du système par défaut).
        """
        path = (directory or portfolio_dir()) / "mes-raisons.bin"
        magic = b"IRIS-RAISONS-1\n"
        super().__init__(path, vault, "portfolio_notes_key", magic, _each(_note), ())


def _each(read: Callable[[Any], _T]) -> Callable[[Any], tuple[_T, ...]]:
    return lambda rows: tuple(map(read, rows))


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
