"""Garde sur ce PC ce que la personne a ajouté : ses méthodes d'analyse, ses sources de données.

Un petit fichier JSON par sorte de plug-in. Aucune clé n'y est jamais écrite : elles vont dans le
trousseau du système.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Generic, TypeVar

logger = logging.getLogger(__name__)

_T = TypeVar("_T")
_LARGEST = 2_000_000


class PluginFile(Generic[_T]):
    """Une liste de plug-ins, dans un seul fichier."""

    def __init__(
        self, path: Path, read: Callable[[Any], _T], write: Callable[[_T], dict[str, Any]]
    ) -> None:
        """Ne lit rien encore.

        Args:
            path: Le fichier.
            read: Lit un plug-in. Lève `ValueError`, `TypeError` ou `KeyError` s'il est abîmé.
            write: Prépare un plug-in pour le fichier.
        """
        self._path, self._read, self._write = path, read, write

    def load(self) -> tuple[_T, ...]:
        """Les plug-ins gardés. Un plug-in abîmé est laissé de côté, sans toucher aux autres."""
        try:
            if self._path.stat().st_size > _LARGEST:
                return ()
            rows = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return ()
        except (OSError, ValueError, RecursionError) as error:
            logger.warning("« %s » illisible : %s.", self._path.name, type(error).__name__)
            return ()
        found = []
        for row in rows if isinstance(rows, list) else ():
            try:
                found.append(self._read(row))
            except (ValueError, TypeError, KeyError):
                logger.warning("Plug-in abîmé dans « %s ».", self._path.name)
        return tuple(found)

    def save(self, plugins: Sequence[_T]) -> bool:
        """Remplace le fichier. L'ancien reste intact tant que le nouveau n'est pas complet.

        Args:
            plugins: Tous les plug-ins.

        Returns:
            Faux si le disque refuse.
        """
        temporary = self._path.with_suffix(".tmp")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            rows = [self._write(plugin) for plugin in plugins]
            temporary.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
            temporary.replace(self._path)
        except OSError as error:
            logger.warning("« %s » non enregistré : %s.", self._path.name, type(error).__name__)
            return False
        return True
