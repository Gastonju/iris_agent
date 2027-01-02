# -*- mode: python ; coding: utf-8 -*-
"""Spec PyInstaller : gèle Iris en exécutables autonomes (mode onedir).

Trois programmes dans le même dossier, qui partagent leurs fichiers : `iris-agent` est Iris,
`iris-mcp` est la petite partie que Claude lance pour lire ses fiches (`iris_mcp.py`), et `iris-pdf`
celle où Iris ouvre un relevé ou un cours en PDF, à l'abri (`iris_pdf.py`).

Partagée entre tous les OS cibles (Windows/macOS/Linux) — un seul fichier,
jamais de spec dupliquée par OS : seule la commande qui l'invoque
(`pyinstaller packaging/iris_agent.spec`) tourne sur l'OS cible, PyInstaller
ne fait pas de cross-compilation. Mode onedir (pas onefile) : démarrage plus
rapide (pas de décompression dans un dossier temporaire à chaque lancement),
et c'est la forme que `packaging/linux/build_appimage.sh`/`build_deb.sh`
attendent toutes les deux.

Sous Windows, le correcteur de Writing Coach (LanguageTool et son Java) et la
voix de l'Aide à la lecture (Pocket TTS) sont embarqués : l'utilisateur n'a rien
d'autre à installer.
"""

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(SPECPATH).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

from shared.voice.voice import VOICE_DIR_NAME, voice_dir
from modules.writing_coach.language_tool import LANGUAGE_TOOL_DIR_NAME, language_tool_dir

# Dossiers fabriqués à part : où ils sont, leur place dans le paquet, le script qui les fait.
PREPARED = (
    (language_tool_dir(), LANGUAGE_TOOL_DIR_NAME, "build_language_tool.py"),
    (voice_dir(), VOICE_DIR_NAME, "build_voice.py"),
)
prepared = []
if sys.platform == "win32":
    for folder, place, script in PREPARED:
        if not folder.is_dir():
            raise SystemExit(f"{folder} absent : lancer d'abord python scripts/{script}")
        # `Tree` copie tel quel : dans `datas`, PyInstaller analyserait les programmes livrés.
        prepared.append(Tree(str(folder), prefix=place))

# Absents de git, qui est public. Sans l'adresse du relais, l'IA demande une clé personnelle ;
# sans l'identité d'Iris chez Google et Microsoft, le calendrier ne propose pas de s'y connecter.
PRIVATE_FILES = ("relay/address.txt", "accounts/identity.json")
private_datas = [
    (str(PROJECT_ROOT / name), name.rpartition("/")[0])
    for name in PRIVATE_FILES
    if (PROJECT_ROOT / name).is_file()
]

if sys.platform == "win32":
    # PyInstaller cherche les DLL dans le PATH : avec celui du PC, il embarquerait celles d'un
    # autre logiciel qui portent le même nom (vu avec Oracle et Git). Python et Windows suffisent.
    python_home, windows = Path(sys.base_prefix), Path(os.environ["SystemRoot"])
    dll_folders = (
        python_home,
        python_home / "DLLs",
        python_home / "Library" / "bin",
        windows / "System32",
        windows,
    )
    os.environ["PATH"] = os.pathsep.join(str(folder) for folder in dll_folders)


def freeze(script, name, datas):
    """Gèle un programme, et rend ce qu'il faut mettre dans le dossier commun."""
    a = Analysis(
        [str(PROJECT_ROOT / script)],
        pathex=[str(PROJECT_ROOT)],
        binaries=[],
        datas=datas,
        hiddenimports=[],
        hookspath=[str(PROJECT_ROOT / "packaging" / "hooks")],
        hooksconfig={},
        runtime_hooks=[],
        excludes=[],
        noarchive=False,
    )
    exe = EXE(
        PYZ(a.pure),
        a.scripts,
        [],
        exclude_binaries=True,
        name=name,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        # Aucun n'ouvre de fenêtre noire : on parle aux deux petits par des tuyaux.
        console=False,
        icon=str(PROJECT_ROOT / "assets" / "icon" / "icon.png"),
    )
    return exe, a.binaries, a.datas


# Même place que dans le dépôt : le code les cherche à côté de son propre fichier.
iris = freeze(
    "main.py",
    "iris-agent",
    [
        (str(PROJECT_ROOT / "assets" / "icon" / "icon.png"), "assets/icon"),
        (str(PROJECT_ROOT / "shared" / "launcher" / "qml"), "shared/launcher/qml"),
        (
            str(PROJECT_ROOT / "modules" / "finance_tracker" / "shops.bin"),
            "modules/finance_tracker",
        ),
        (str(PROJECT_ROOT / "packaging" / "THIRD_PARTY_NOTICES.txt"), "."),
        (str(PROJECT_ROOT / "packaging" / "APACHE-2.0.txt"), "."),
        *private_datas,
    ],
)

coll = COLLECT(
    *iris,
    *freeze("iris_mcp.py", "iris-mcp", []),
    *freeze("iris_pdf.py", "iris-pdf", []),
    *prepared,
    strip=False,
    upx=False,
    name="iris-agent",
)
