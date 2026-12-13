"""Dossier de données persistantes d'Iris, partagé par tous les modules."""

from __future__ import annotations

import os
from pathlib import Path


def app_data_dir() -> Path:
    """Dossier de données persistantes d'Iris (`%APPDATA%/iris_agent`).

    Returns:
        Le dossier, créé s'il n'existe pas encore.
    """
    base = os.environ.get("APPDATA") or str(Path.home())
    directory = Path(base) / "iris_agent"
    directory.mkdir(parents=True, exist_ok=True)
    return directory
