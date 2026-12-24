"""Téléchargement vérifié, commun aux scripts qui préparent les outils livrés avec Iris."""

from __future__ import annotations

import hashlib
import logging
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

CHUNK_BYTES = 1 << 20
_TIMEOUT_S = 60
# languagetool.org refuse le nom par défaut de `urllib`.
_USER_AGENT = "build-script/1.0"


@dataclass(frozen=True)
class Download:
    """Fichier public, à une adresse constante, dont le contenu est connu d'avance."""

    file_name: str
    url: str
    sha256: str


def fetch(download: Download, directory: Path) -> Path:
    """Télécharge le fichier si besoin, et refuse un contenu à l'empreinte différente.

    Args:
        download: Fichier voulu.
        directory: Dossier où le garder.

    Raises:
        SystemExit: Le contenu n'est pas celui attendu.
    """
    target = directory / download.file_name
    if not target.exists():
        logger.info("Téléchargement de %s...", download.file_name)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(f"{target.name}.part")
        # Adresse constante en https, contenu vérifié juste après.
        request = urllib.request.Request(download.url, headers={"User-Agent": _USER_AGENT})  # noqa: S310
        with (
            urllib.request.urlopen(request, timeout=_TIMEOUT_S) as answer,  # noqa: S310  # nosec B310
            partial.open("wb") as file,
        ):
            shutil.copyfileobj(answer, file, CHUNK_BYTES)
        partial.replace(target)
    with target.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    if digest != download.sha256:
        raise SystemExit(f"Empreinte inattendue pour {target} : fichier refusé.")
    return target
