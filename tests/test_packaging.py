"""Tests du paquet installé : rien de ce qu'Iris lit à côté de son code ne doit manquer.

La recette PyInstaller est exécutée avec de faux outils : rien n'est construit.
"""

from __future__ import annotations

import re
import runpy
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from modules.writing_coach.language_tool import language_tool_dir

_ROOT = Path(__file__).resolve().parent.parent
_SPEC = _ROOT / "packaging" / "iris_agent.spec"
_QML_HOOK = _ROOT / "packaging" / "hooks" / "hook-PySide6.QtQml.py"


class FakeTools:
    """Remplace les outils de PyInstaller, et note ce que la recette leur donne."""

    def __init__(self) -> None:
        self.data: list[tuple[str, str]] = []
        self.trees: list[tuple[str, str]] = []
        self.collected: tuple[object, ...] = ()

    def analysis(self, _scripts: list[str], *, datas: list[tuple[str, str]], **_: Any) -> Any:
        self.data = datas
        return SimpleNamespace(pure=[], scripts=[], binaries=[], datas=datas)

    def tree(self, root: str, *, prefix: str) -> list[tuple[str, str]]:
        self.trees.append((root, prefix))
        return self.trees

    def collect(self, *parts: object, **_: Any) -> None:
        self.collected = parts

    def run_spec(self) -> None:
        runpy.run_path(
            str(_SPEC),
            init_globals={
                "SPECPATH": str(_SPEC.parent),
                "Analysis": self.analysis,
                "PYZ": lambda *_: None,
                "EXE": lambda *_, **__: None,
                "COLLECT": self.collect,
                "Tree": self.tree,
            },
        )


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Faux dossier de données, où le correcteur est déjà construit."""
    monkeypatch.setenv("APPDATA", str(tmp_path))
    directory = tmp_path / "iris_agent" / "language_tool"
    directory.mkdir(parents=True)
    return directory


def _data_files() -> list[Path]:
    """Fichiers du dépôt lus par le code : tout sauf le Python."""
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "modules", "shared"],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=30,
    )
    return [_ROOT / name for name in listed.stdout.splitlines() if not name.endswith(".py")]


@pytest.mark.usefixtures("data_dir")
def test_every_file_next_to_the_code_is_packaged_at_the_same_place() -> None:
    tools = FakeTools()
    tools.run_spec()
    places = {Path(source): target for source, target in tools.data}
    files = _data_files()
    assert files
    for file in files:
        folder = next((source for source in places if file.is_relative_to(source)), None)
        assert folder is not None, f"{file.name} manque dans packaging/iris_agent.spec"
        assert places[folder] == folder.relative_to(_ROOT).as_posix()
    assert all(source.exists() for source in places)


def test_every_qml_module_used_by_the_screens_is_packaged() -> None:
    packaged = _QML_HOOK.read_text(encoding="utf-8")
    used = {
        name.replace(".", "/")
        for file in _data_files()
        if file.suffix == ".qml"
        for name in re.findall(
            r"^import (Qt[\w.]+)", file.read_text(encoding="utf-8"), re.MULTILINE
        )
    }
    assert "QtQuick" in used
    assert [name for name in used if f'"{name}"' not in packaged] == []


@pytest.mark.skipif(sys.platform != "win32", reason="Correcteur livré sous Windows seulement.")
def test_the_corrector_is_packaged_where_iris_looks_for_it(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tools = FakeTools()
    tools.run_spec()
    [(source, prefix)] = tools.trees
    assert Path(source) == data_dir
    assert tools.trees in tools.collected
    installed = tmp_path / "installed"
    monkeypatch.setattr(sys, "_MEIPASS", str(installed), raising=False)
    assert language_tool_dir() == installed / prefix


@pytest.mark.skipif(sys.platform != "win32", reason="Correcteur livré sous Windows seulement.")
def test_a_package_without_the_corrector_is_refused(data_dir: Path) -> None:
    data_dir.rmdir()
    with pytest.raises(SystemExit, match="build_language_tool"):
        FakeTools().run_spec()
