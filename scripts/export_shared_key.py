"""Écrit la clé Groq à livrer dans l'installeur privé (appelé par `build_installer.ps1`).

La clé est demandée sans s'afficher et gardée dans le trousseau, à part de la clé
personnelle : la prochaine fois, « Entrée » suffit.

Usage :
    python scripts/export_shared_key.py <fichier>
"""

from __future__ import annotations

import argparse
import sys
from getpass import getpass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.security.keyring_manager import get_api_key, set_api_key  # noqa: E402
from shared.security.shared_key import SHARED_GROQ_SERVICE, is_groq_key  # noqa: E402


def main() -> None:
    """Demande la clé, la garde dans le trousseau et l'écrit dans le fichier demandé."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="Fichier à écrire (à effacer après coup).")
    file: Path = parser.parse_args().file

    typed = getpass("Clé Groq à donner avec Iris (Entrée = la même que la dernière fois) : ")
    key = typed.strip() or get_api_key(SHARED_GROQ_SERVICE) or ""
    if not is_groq_key(key):
        sys.exit("Ce n'est pas une clé Groq : elle commence par « gsk_ ».")
    if typed.strip() and not set_api_key(SHARED_GROQ_SERVICE, key):
        sys.exit("Impossible de garder la clé dans le trousseau.")
    file.write_text(key, encoding="ascii")


if __name__ == "__main__":
    main()
