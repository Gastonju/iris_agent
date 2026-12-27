"""Prépare ce qui relie Claude Desktop à Iris : un petit fichier que Claude installe lui-même.

Iris ne touche jamais aux réglages de Claude, qui changent de place d'une version à l'autre et
peuvent contenir les clés d'autres outils. Il écrit un fichier « .mcpb », le format prévu pour
cela (https://github.com/modelcontextprotocol/mcpb) ; Claude l'ouvre, montre ce qu'il contient et
demande confirmation. Le fichier ne contient aucun programme : seulement où trouver celui d'Iris.
"""

from __future__ import annotations

import json
import os
import sys
import zipfile
from collections.abc import Sequence
from pathlib import Path

from shared.i18n import tr

# À augmenter si la liste des outils change : Claude propose alors la mise à jour.
LINK_VERSION = "1.0.0"
_FORMAT = "0.3"
_ROOT = Path(__file__).resolve().parents[3]
_ICON = _ROOT / "assets" / "icon" / "icon.png"
_SCRIPT = _ROOT / "iris_mcp.py"
LINK_PROGRAM = "iris-mcp"
# Le format veut un fichier de départ dans le paquet, même si le programme est ailleurs.
_NOTE = "iris.txt"

_DESCRIPTION = "Fiches de sociétés vérifiées par Iris, avec la source de chaque chiffre."
_NOTE_TEXT = (
    "Ce paquet ne contient aucun programme. Claude lance celui d'Iris, déjà installé sur ce PC :\n"
    "{program}\n"
)
_LONG_DESCRIPTION = (
    "Claude peut chercher une action ou un ETF, lire la fiche d'une société calculée sur ton PC, "
    "et voir d'où vient chaque chiffre. Tout est en lecture seule. La répartition de ton "
    "portefeuille n'est lisible, en pourcentages, que si tu l'acceptes dans Iris. Tu peux couper "
    "l'accès dans Iris à tout moment."
)


def link_command() -> tuple[str, ...] | None:
    """Commande qui lance la partie d'Iris à laquelle Claude parle.

    Returns:
        `None` si cette copie d'Iris n'a pas d'adresse fixe sur le disque, comme une AppImage.
    """
    if not getattr(sys, "frozen", False):
        return sys.executable, str(_SCRIPT)
    program = Path(sys.executable)
    program = program.with_name(LINK_PROGRAM + program.suffix)
    return None if "APPIMAGE" in os.environ or not program.is_file() else (str(program),)


def write_bundle(path: Path, command: Sequence[str]) -> bool:
    """Écrit le fichier que Claude Desktop sait installer.

    Args:
        path: Où l'écrire.
        command: Commande qui lance la partie d'Iris à laquelle Claude parle.

    Returns:
        Faux si le disque refuse.
    """
    manifest = {
        "manifest_version": _FORMAT,
        "name": "iris",
        "display_name": "Iris",
        "version": LINK_VERSION,
        "description": tr(_DESCRIPTION),
        "long_description": tr(_LONG_DESCRIPTION),
        "author": {"name": "Iris", "url": "https://github.com/Gastonju/iris_agent"},
        "icon": _ICON.name,
        "server": {
            "type": "binary",
            "entry_point": _NOTE,
            "mcp_config": {"command": command[0], "args": list(command[1:]), "env": {}},
        },
        # Claude demande la liste des outils au programme lui-même.
        "tools_generated": True,
        "compatibility": {"platforms": [sys.platform]},
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            bundle.write(_ICON, _ICON.name)
            bundle.writestr(_NOTE, tr(_NOTE_TEXT).format(program=command[0]))
    except OSError:
        return False
    return True


def settings_text(command: Sequence[str]) -> str:
    """Les mêmes réglages en texte, à coller dans une autre app qui parle ce protocole.

    Args:
        command: Commande qui lance la partie d'Iris à laquelle l'app parle.
    """
    server = {"command": command[0], "args": list(command[1:])}
    return json.dumps({"mcpServers": {"iris": server}}, ensure_ascii=False, indent=2)
