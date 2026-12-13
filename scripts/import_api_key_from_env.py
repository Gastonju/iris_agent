"""Importe une clé API depuis un fichier `.env` vers le trousseau Windows.

Le `.env` ne sert qu'à ce premier import (`security.md`) : l'application
elle-même ne lit jamais de `.env` en production, uniquement le trousseau
(`shared/security/keyring_manager.py`). Supprime le `.env` une fois l'import
fait — il ne doit jamais rester sur disque.

Usage :
    python scripts/import_api_key_from_env.py
    python scripts/import_api_key_from_env.py --service groq --env-var GROQ_API_KEY --env-file .env
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.security.keyring_manager import set_api_key  # noqa: E402

_DEFAULT_SERVICE = "groq"
_DEFAULT_ENV_VAR = "GROQ_API_KEY"
_DEFAULT_ENV_FILE = ".env"


def _read_env_value(env_file: Path, env_var: str) -> str | None:
    """Lit `env_var` dans un fichier `.env` (format `CLE=valeur`, une par ligne).

    Args:
        env_file: Chemin du fichier `.env`.
        env_var: Nom de la variable recherchée.

    Returns:
        La valeur trouvée (guillemets éventuels retirés), ou `None`.
    """
    if not env_file.is_file():
        return None
    for line in env_file.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        if key.strip() == env_var:
            return value.strip().strip('"').strip("'")
    return None


def main() -> None:
    """Importe une clé API depuis un `.env` vers le trousseau Windows, sans jamais la logger."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--service", default=_DEFAULT_SERVICE, help="Nom du service (ex. groq, stripe)."
    )
    parser.add_argument(
        "--env-var", default=_DEFAULT_ENV_VAR, help="Nom de la variable dans le fichier .env."
    )
    parser.add_argument(
        "--env-file",
        default=_DEFAULT_ENV_FILE,
        help="Chemin du fichier .env (à supprimer après coup).",
    )
    args = parser.parse_args()

    env_file = Path(args.env_file)
    value = _read_env_value(env_file, args.env_var)
    if value is None:
        print(f"Variable '{args.env_var}' introuvable dans '{env_file}'.", file=sys.stderr)
        sys.exit(1)

    if set_api_key(args.service, value):
        print(f"Clé API '{args.service}' importée dans le trousseau Windows.")
        print("Supprime maintenant le fichier .env : il ne doit jamais rester sur disque.")
    else:
        print(f"Échec de l'import de la clé '{args.service}' dans le trousseau.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
