"""Les tests ne lisent ni n'écrivent les données de la personne qui les lance."""

from __future__ import annotations

import tempfile
from pathlib import Path

from modules.focus_guard.constants import ACTIVITY_DB_PATH
from shared.app_paths import app_data_dir
from shared.iris_memory.constants import IRIS_MEMORY_DB_PATH


def test_every_path_is_in_a_temporary_folder() -> None:
    temporary = Path(tempfile.gettempdir()).resolve()
    # Les deux derniers sont calculés au chargement : un réglage posé trop tard ne les change pas.
    for path in (app_data_dir(), ACTIVITY_DB_PATH, IRIS_MEMORY_DB_PATH):
        assert path.resolve().is_relative_to(temporary)
