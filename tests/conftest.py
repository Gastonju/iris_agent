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

`isolated_autostart` vit ici pour la même raison, partagée entre
`test_app_autostart.py` (registre Windows simulé, assertions sur son
contenu) et `test_onboarding_wizard.py` (écran "C'est prêt", qui appelle les
mêmes fonctions de module) — jamais dupliquée entre les deux (DRY).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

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


class _FakeRegistryKey:
    """Remplace le handle de clé retourné par `winreg.OpenKey` (context manager)."""

    def __enter__(self) -> _FakeRegistryKey:
        return self

    def __exit__(self, *exc_info: object) -> None:
        return None


@pytest.fixture
def isolated_autostart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Isole `shared/app_autostart.py` du vrai système (jamais le vrai registre Windows/XDG Linux).

    macOS n'a besoin d'aucune isolation : sa passerelle (`_MacAutostartGateway`)
    est déjà un no-op volontaire, voir `shared/app_autostart.py`.

    Returns:
        Le registre Windows simulé (`{nom_valeur: valeur}`), pour les
        assertions de `test_app_autostart.py`. Dictionnaire vide sur les
        autres OS (pas d'équivalent en mémoire pour un fichier XDG).
    """
    if sys.platform == "win32":
        import winreg

        store: dict[str, Any] = {}

        def fake_open_key(
            hkey: object, subkey: str, reserved: int = 0, access: int = 0
        ) -> _FakeRegistryKey:
            del hkey, subkey, reserved, access
            return _FakeRegistryKey()

        def fake_query_value_ex(key: _FakeRegistryKey, value_name: str) -> tuple[Any, int]:
            del key
            if value_name not in store:
                raise FileNotFoundError
            return store[value_name], winreg.REG_SZ

        def fake_set_value_ex(
            key: _FakeRegistryKey, value_name: str, reserved: int, value_type: int, value: Any
        ) -> None:
            del key, reserved, value_type
            store[value_name] = value

        def fake_delete_value(key: _FakeRegistryKey, value_name: str) -> None:
            del key
            if value_name not in store:
                raise FileNotFoundError
            del store[value_name]

        monkeypatch.setattr(winreg, "OpenKey", fake_open_key)
        monkeypatch.setattr(winreg, "QueryValueEx", fake_query_value_ex)
        monkeypatch.setattr(winreg, "SetValueEx", fake_set_value_ex)
        monkeypatch.setattr(winreg, "DeleteValue", fake_delete_value)
        return store
    if sys.platform.startswith("linux"):
        from shared import app_autostart

        monkeypatch.setattr(app_autostart, "_LINUX_AUTOSTART_DIR", tmp_path / "autostart")
    return {}
