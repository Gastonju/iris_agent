# -*- mode: python ; coding: utf-8 -*-
"""Spec PyInstaller : gèle main.py en exécutable autonome (mode onedir).

Partagée entre tous les OS cibles (Windows/macOS/Linux) — un seul fichier,
jamais de spec dupliquée par OS : seule la commande qui l'invoque
(`pyinstaller packaging/iris_agent.spec`) tourne sur l'OS cible, PyInstaller
ne fait pas de cross-compilation. Mode onedir (pas onefile) : démarrage plus
rapide (pas de décompression dans un dossier temporaire à chaque lancement),
et c'est la forme que `packaging/linux/build_appimage.sh`/`build_deb.sh`
attendent toutes les deux.
"""

from pathlib import Path

PROJECT_ROOT = Path(SPECPATH).resolve().parent

a = Analysis(
    [str(PROJECT_ROOT / "main.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=[(str(PROJECT_ROOT / "assets" / "icon" / "icon.png"), "assets/icon")],
    hiddenimports=[],
    hookspath=[],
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
    strip=False,
    upx=False,
    name="iris-agent",
)
