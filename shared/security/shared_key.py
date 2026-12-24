"""Clé Groq livrée avec l'app : ceux qui reçoivent Iris n'ont aucune clé à entrer.

L'installeur privé (`build_installer.ps1 -WithSharedKey`) pose un fichier à côté de
l'exécutable. Au lancement suivant, la clé passe dans le trousseau et le fichier est effacé.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from shared.security.keyring_manager import set_api_key, shared_service

logger = logging.getLogger(__name__)

SHARED_KEY_FILE_NAME = "shared.key"
SHARED_GROQ_SERVICE = shared_service("groq")

_GROQ_KEY = re.compile(r"gsk_[A-Za-z0-9]{20,200}")


def is_groq_key(text: str) -> bool:
    """Dit si `text` a la forme d'une clé Groq, sans la vérifier auprès de Groq."""
    return _GROQ_KEY.fullmatch(text) is not None


def store_shared_key(app_dir: Path) -> None:
    """Range dans le trousseau la clé posée par l'installeur, puis efface le fichier.

    Sans fichier, ne fait rien. Si le trousseau refuse, le fichier reste pour le
    lancement suivant. La clé n'est jamais loggée.

    Args:
        app_dir: Dossier de l'app installée.
    """
    file = app_dir / SHARED_KEY_FILE_NAME
    if not file.is_file():
        return
    try:
        key = file.read_text(encoding="ascii", errors="replace").strip()
        if not is_groq_key(key):
            logger.warning("La clé livrée avec Iris n'a pas la forme attendue : ignorée.")
            return
        if set_api_key(SHARED_GROQ_SERVICE, key):
            file.unlink()
    except OSError:
        logger.warning("Impossible de lire ou d'effacer le fichier de la clé livrée avec Iris.")
