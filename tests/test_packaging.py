"""Tests du paquet installé : rien de ce qu'Iris lit à côté de son code ne doit manquer.

La recette PyInstaller est exécutée avec de faux outils : rien n'est construit.
"""

from __future__ import annotations

import os
import re
import runpy
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import pytest

from modules.portfolio.adapters.claude_bundle import LINK_PROGRAM
from modules.writing_coach.language_tool import language_tool_dir
from shared.pdf_statement import READER_PROGRAM
from shared.voice.voice import voice_dir

_ROOT = Path(__file__).resolve().parent.parent
_SPEC = _ROOT / "packaging" / "iris_agent.spec"
_INSTALLER = _ROOT / "packaging" / "windows" / "installer.nsi"
_QML_HOOK = _ROOT / "packaging" / "hooks" / "hook-PySide6.QtQml.py"
_FORMULA_HOOK = _ROOT / "packaging" / "hooks" / "hook-ziamath.py"
_EAR_HOOK = _ROOT / "packaging" / "hooks" / "hook-onnx_asr.py"


class FakeTools:
    """Remplace les outils de PyInstaller, et note ce que la recette leur donne."""

    def __init__(self) -> None:
        self.data: list[tuple[str, str]] = []
        self.trees: list[tuple[str, str]] = []
        self.collected: tuple[object, ...] = ()
        self.programs: dict[str, list[str]] = {}
        self.searched: list[Path] = []

    def analysis(self, scripts: list[str], *, datas: list[tuple[str, str]], **_: Any) -> Any:
        self.data += datas
        self.searched = [Path(folder) for folder in os.environ["PATH"].split(os.pathsep)]
        return SimpleNamespace(pure=[], scripts=scripts, binaries=[], datas=datas)

    def tree(self, root: str, *, prefix: str) -> list[tuple[str, str]]:
        self.trees.append((root, prefix))
        return [(root, prefix)]

    def program(self, _pure: object, scripts: list[str], *_: object, **options: Any) -> None:
        assert options["console"] is False
        self.programs[options["name"]] = scripts

    def collect(self, *parts: object, **_: Any) -> None:
        self.collected = parts

    def run_spec(self) -> None:
        # La recette change le PATH : il est remis comme avant.
        with mock.patch.dict(os.environ):
            runpy.run_path(
                str(_SPEC),
                init_globals={
                    "SPECPATH": str(_SPEC.parent),
                    "Analysis": self.analysis,
                    "PYZ": lambda *_: None,
                    "EXE": self.program,
                    "COLLECT": self.collect,
                    "Tree": self.tree,
                },
            )


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Faux dossier de données, où le correcteur et la voix sont déjà construits."""
    monkeypatch.setenv("APPDATA", str(tmp_path))
    directory = tmp_path / "iris_agent"
    for name in ("language_tool", "voice"):
        (directory / name).mkdir(parents=True)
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
        source = next((source for source in places if file.is_relative_to(source)), None)
        assert source is not None, f"{file.name} manque dans packaging/iris_agent.spec"
        # PyInstaller copie le contenu d'un dossier, ou un fichier seul, dans le dossier donné.
        folder = source if source.is_dir() else source.parent
        assert places[source] == folder.relative_to(_ROOT).as_posix()
    assert all(source.exists() for source in places)


@pytest.mark.usefixtures("data_dir")
@pytest.mark.parametrize("name", ["relay/address.txt", "accounts/identity.json"])
def test_a_private_file_is_packaged_where_iris_looks_for_it(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Il n'est jamais dans git, où ce test le verrait manquer : sa présence est simulée."""
    is_file = Path.is_file
    monkeypatch.setattr(Path, "is_file", lambda path: path == _ROOT / name or is_file(path))
    tools = FakeTools()
    tools.run_spec()
    assert (str(_ROOT / name), name.rpartition("/")[0]) in tools.data
    asked = ["git", "check-ignore", "--quiet", name]
    assert subprocess.run(asked, cwd=_ROOT, timeout=30, check=False).returncode == 0


@pytest.mark.usefixtures("data_dir")
def test_the_two_small_programs_are_packaged_and_removed_with_iris() -> None:
    tools = FakeTools()
    tools.run_spec()
    assert tools.programs == {
        "iris-agent": [str(_ROOT / "main.py")],
        LINK_PROGRAM: [str(_ROOT / "iris_mcp.py")],
        READER_PROGRAM: [str(_ROOT / "iris_pdf.py")],
    }
    installer = _INSTALLER.read_text(encoding="utf-8")
    for name in tools.programs:
        assert f'WaitUntilClosed "{name}"' in installer
        assert f'Delete "$INSTDIR\\{name}.exe"' in installer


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


def test_the_fonts_that_draw_formulas_are_packaged() -> None:
    names = {Path(source).name for source, _target in runpy.run_path(str(_FORMULA_HOOK))["datas"]}
    assert {"STIXTwoMath-Regular.ttf", "DejaVuSans.ttf", "unimathsymbols.txt"} <= names


def test_the_ear_is_packaged_with_what_it_reads_when_it_starts() -> None:
    files = [Path(source) for source, _target in runpy.run_path(str(_EAR_HOOK))["datas"]]
    assert any(file.suffix == ".onnx" for file in files)
    assert any("onnx_asr" in file.name and file.name.endswith(".dist-info") for file in files)


@pytest.mark.skipif(sys.platform != "win32", reason="Les DLL n'existent que sous Windows.")
def test_no_library_of_another_program_is_packaged(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    del data_dir
    monkeypatch.setenv("PATH", f"{tmp_path / 'oracle'}{os.pathsep}{os.environ['PATH']}")
    tools = FakeTools()
    tools.run_spec()
    allowed = (Path(sys.base_prefix), Path(os.environ["SystemRoot"]))
    assert tools.searched
    assert all(any(folder.is_relative_to(root) for root in allowed) for folder in tools.searched)


@pytest.mark.skipif(sys.platform != "win32", reason="Livrés sous Windows seulement.")
def test_the_corrector_and_the_voice_are_packaged_where_iris_looks_for_them(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tools = FakeTools()
    tools.run_spec()
    assert [Path(source) for source, _ in tools.trees] == [
        data_dir / "language_tool",
        data_dir / "voice",
    ]
    assert all([tree] in tools.collected for tree in tools.trees)
    installed = tmp_path / "installed"
    monkeypatch.setattr(sys, "_MEIPASS", str(installed), raising=False)
    places = [installed / prefix for _, prefix in tools.trees]
    assert [language_tool_dir(), voice_dir()] == places


@pytest.mark.skipif(sys.platform != "win32", reason="Livrés sous Windows seulement.")
@pytest.mark.parametrize("name", ["language_tool", "voice"])
def test_a_package_without_one_of_them_is_refused(data_dir: Path, name: str) -> None:
    (data_dir / name).rmdir()
    with pytest.raises(SystemExit, match=f"build_{name}"):
        FakeTools().run_spec()
