"""Réglages de l'utilisateur, conservés d'un lancement à l'autre.

Fichier JSON local : préférences d'interface et réglages des modules, jamais de
secret. Seuls mots de l'utilisateur : ceux qu'il a demandé à Writing Coach
d'ignorer, chiffrés (`modules/writing_coach/ignored_faults.py`). JSON plutôt que
SQLite : quelques clés, lues une fois au démarrage (KISS).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from shared.app_paths import app_data_dir

logger = logging.getLogger(__name__)


class SettingsStore:
    """Lit et écrit les réglages, un nom par valeur."""

    def __init__(self, path: Path | None = None) -> None:
        """Charge les réglages déjà enregistrés.

        Args:
            path: Fichier JSON (`<données d'Iris>/settings.json` par défaut).
        """
        self._path = path if path is not None else app_data_dir() / "settings.json"
        self._values = _read(self._path)

    def get(self, name: str) -> object:
        """Valeur enregistrée, non validée (le fichier a pu être modifié), ou `None`."""
        return self._values.get(name)

    def set(self, name: str, value: object) -> None:
        """Enregistre une valeur sérialisable en JSON.

        Args:
            name: Nom du réglage.
            value: Nouvelle valeur.
        """
        self._values[name] = value
        temporary = self._path.with_suffix(".tmp")
        try:
            # Écriture puis renommage : un arrêt brutal ne laisse pas un fichier à moitié écrit.
            temporary.write_text(json.dumps(self._values, indent=2), encoding="utf-8")
            temporary.replace(self._path)
        except OSError:
            logger.warning("Réglage non enregistré sur le disque.", exc_info=True)


def _read(path: Path) -> dict[str, object]:
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        logger.warning("Fichier de réglages illisible, valeurs par défaut.", exc_info=True)
        return {}
    return content if isinstance(content, dict) else {}
