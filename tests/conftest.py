"""Fixtures pytest partagées.

`qt_app` est scopée à la session (et non au module) : les widgets Qt,
mais aussi les `QObject` globaux comme `theme_manager`/`translator`
(`shared/ui_theme/theme.py`, `shared/i18n/translator.py`), restent valides
tant qu'une `QApplication` existe. Une fixture scopée au module serait
détruite entre deux fichiers de test et invaliderait ces singletons.
"""

from __future__ import annotations

import pytest
from PyQt6.QtWidgets import QApplication


@pytest.fixture(scope="session")
def qt_app() -> QApplication:
    """Fournit une instance `QApplication` unique pour toute la session de tests."""
    existing = QApplication.instance()
    if isinstance(existing, QApplication):
        return existing
    return QApplication([])
