"""Range la clé d'une application Enable Banking dans le trousseau du système.

Pour qui a sa propre application chez ce service, avec ses propres comptes : Iris propose alors la
connexion directe à la banque, dans Finance Tracker. La clé n'est jamais affichée, ni dans l'app
installée, ni dans le dépôt.

Le fichier téléchargé porte le numéro de l'application : ne pas le renommer. Une fois la clé rangée,
le mettre en lieu sûr ou l'effacer. Relancer Iris ensuite.

Avant `--forget`, déconnecter ses banques dans Iris : sans la clé, il ne peut plus le faire.

Usage :
    python scripts/import_bank_key.py "C:/Users/moi/Downloads/<numéro de l'application>.pem"
    python scripts/import_bank_key.py --forget
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules.finance_tracker.adapters.bank_key import forget_key, save_key  # noqa: E402

_LARGEST_FILE = 20_000


def import_key(path: Path) -> str:
    """Range la clé.

    Args:
        path: Son fichier.

    Returns:
        Ce qui n'a pas marché, vide si tout va bien. Jamais rien de la clé.
    """
    try:
        if path.stat().st_size > _LARGEST_FILE:
            return "Ce fichier est trop gros pour une clé."
        pem = path.read_text(encoding="ascii")
    except (OSError, UnicodeDecodeError):
        return "Ce fichier ne se lit pas."
    try:
        is_kept = save_key(path.stem, pem)
    except ValueError as error:
        return f"Clé refusée : {error}. Le fichier porte-t-il encore son nom d'origine ?"
    return "" if is_kept else "Le trousseau du système a refusé la clé."


def main() -> None:
    """Range la clé donnée, ou efface celle du trousseau."""
    parser = argparse.ArgumentParser(description=__doc__)
    chosen = parser.add_mutually_exclusive_group(required=True)
    chosen.add_argument("file", nargs="?", type=Path, help="Fichier .pem de la clé.")
    chosen.add_argument(
        "--forget",
        action="store_true",
        help="Efface la clé du trousseau. Déconnecte d'abord tes banques dans Iris.",
    )
    asked = parser.parse_args()
    if asked.forget:
        if not forget_key():
            print(
                "Le trousseau du système a refusé : la clé y est peut-être encore. Recommence.",
                file=sys.stderr,
            )
            sys.exit(1)
        print(
            "Clé effacée du trousseau. Sans elle, Iris ne peut plus déconnecter tes banques : "
            "s'il en reste, retire ton accord sur leur site."
        )
        return
    if problem := import_key(asked.file):
        print(problem, file=sys.stderr)
        sys.exit(1)
    print("Clé rangée dans le trousseau. Mets maintenant le fichier en lieu sûr, ou efface-le.")


if __name__ == "__main__":
    main()
