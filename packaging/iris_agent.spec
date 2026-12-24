# -*- mode: python ; coding: utf-8 -*-
"""Spec PyInstaller : gèle main.py en exécutable autonome (mode onedir).

Partagée entre tous les OS cibles (Windows/macOS/Linux) — un seul fichier,
jamais de spec dupliquée par OS : seule la commande qui l'invoque
(`pyinstaller packaging/iris_agent.spec`) tourne sur l'OS cible, PyInstaller
ne fait pas de cross-compilation. Mode onedir (pas onefile) : démarrage plus
rapide (pas de décompression dans un dossier temporaire à chaque lancement),
et c'est la forme que `packaging/linux/build_appimage.sh`/`build_deb.sh`
attendent toutes les deux.

Sous Windows, le correcteur de Writing Coach (LanguageTool et son Java) est
embarqué : l'utilisateur n'a rien d'autre à installer.
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

from modules.writing_coach.language_tool import LANGUAGE_TOOL_DIR_NAME, language_tool_dir

corrector = []
if sys.platform == "win32":
    if not language_tool_dir().is_dir():
        raise SystemExit("Correcteur absent : lancer d'abord python scripts/build_language_tool.py")
    # `Tree` copie tel quel : dans `datas`, PyInstaller analyserait les DLL de Java.
    corrector = Tree(str(language_tool_dir()), prefix=LANGUAGE_TOOL_DIR_NAME)

a = Analysis(
    [str(PROJECT_ROOT / "main.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    # Même place que dans le dépôt : le code les cherche à côté de son propre fichier.
    datas=[
        (str(PROJECT_ROOT / "assets" / "icon" / "icon.png"), "assets/icon"),
        (str(PROJECT_ROOT / "shared" / "launcher" / "qml"), "shared/launcher/qml"),
        (str(PROJECT_ROOT / "packaging" / "THIRD_PARTY_NOTICES.txt"), "."),
    ],
    hiddenimports=[],
    hookspath=[str(PROJECT_ROOT / "packaging" / "hooks")],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="iris-agent",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(PROJECT_ROOT / "assets" / "icon" / "icon.png"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    corrector,
    strip=False,
    upx=False,
    name="iris-agent",
)
