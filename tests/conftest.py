"""Fixtures pytest partagées.

`qt_app` est scopée à la session (et non au module) : les widgets Qt,
mais aussi les `QObject` globaux comme `theme_manager`/`translator`
(`shared/ui_theme/theme.py`, `shared/i18n/translator.py`), restent valides
tant qu'une `QApplication` existe. Une fixture scopée au module serait
détruite entre deux fichiers de test et invaliderait ces singletons.

`fake_xlib` vit ici (pas dans `tests/_fake_xlib.py`, qui ne contient que les
classes factices) : une fixture définie dans `conftest.py` est disponible
dans tout `tests/` sans import — l'importer explicitement dans un fichier
de test ferait croire à `ruff` (F811) que chaque paramètre `fake_xlib`
« redéfinit » l'import.
"""

from __future__ import annotations

import sys

import pytest
from PySide6.QtWidgets import QApplication

from tests._fake_xlib import FakeXlibState, build_fake_xlib_modules


@pytest.fixture(scope="session")
def qt_app() -> QApplication:
    """Fournit une instance `QApplication` unique pour toute la session de tests."""
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        return existing
    return QApplication([])


@pytest.fixture
def fake_xlib(monkeypatch: pytest.MonkeyPatch) -> FakeXlibState:
    """Injecte un `Xlib` factice dans `sys.modules`, pour les imports différés du code testé.

    `python-xlib` n'est pas installé sur cette machine de dev (marqué
    `sys_platform == "linux"` dans `requirements.txt`) : voir
    `tests/_fake_xlib.py` pour le détail des classes factices.
    """
    state = FakeXlibState()
    for module_name, fake_module in build_fake_xlib_modules(state).items():
        monkeypatch.setitem(sys.modules, module_name, fake_module)
    return state
