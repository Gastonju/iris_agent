"""Prépare le correcteur local de Writing Coach dans le dossier de données d'Iris.

Télécharge LanguageTool (LGPL 2.1) et un Java Temurin (GPL 2 + exception de
classpath), vérifie leur empreinte, ne garde que ce que le français utilise et
réduit Java aux modules nécessaires : environ 140 Mo au lieu de 700.

Hors du dépôt, donc commun à toutes les copies de travail. L'installeur Windows
l'embarque (`packaging/iris_agent.spec`) : l'utilisateur n'a rien à installer.

Usage :
    python scripts/build_language_tool.py
    python scripts/build_language_tool.py --downloads C:/chemin/des/zip
"""

from __future__ import annotations

import argparse
import logging
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules.writing_coach.language_tool import (  # noqa: E402
    JAVA_DIR_NAME,
    SERVER_DIR_NAME,
    language_tool_dir,
)
from scripts.downloads import CHUNK_BYTES, Download, fetch  # noqa: E402

logger = logging.getLogger(__name__)


_LANGUAGE_TOOL = Download(
    "LanguageTool-6.6.zip",
    "https://languagetool.org/download/LanguageTool-6.6.zip",
    "53600506b399bb5ffe1e4c8dec794fd378212f14aaf38ccef9b6f89314d11631",
)
_JAVA = Download(
    "OpenJDK21U-jdk_x64_windows_hotspot_21.0.13.1_2.zip",
    "https://github.com/adoptium/temurin21-binaries/releases/download/"
    "jdk-21.0.13.1%2B2/OpenJDK21U-jdk_x64_windows_hotspot_21.0.13.1_2.zip",
    "bbebea1469996b276683c9299c227b294f85c847039c82633218186a4ad4fbf2",
)
_JLINK_TIMEOUT_S = 300
_JAVA_MODULES = (
    "java.base",
    "java.desktop",
    "java.logging",
    "java.management",
    "java.naming",
    "java.net.http",
    "java.sql",
    "java.xml",
    "jdk.httpserver",
    "jdk.unsupported",
)

_LANGUAGE = "fr"
_TOP_LEVEL = frozenset({"languagetool-server.jar", "COPYING.txt", "README.md"})
# Dictionnaires des autres langues, et outils que le serveur n'utilise pas.
# `english-pos-dict.jar` reste : le français s'en sert pour les anglicismes.
_UNUSED_LIBS = frozenset(
    {
        "asturian-pos-dict.jar",
        "catalan-pos-dict.jar",
        "dutch-pos-dict.jar",
        "german-pos-dict.jar",
        "grpc-netty-shaded.jar",
        "hamcrest-core.jar",
        "hanlp.jar",
        "junit.jar",
        "jwordsplitter.jar",
        "languagetool-core-tests.jar",
        "languagetool-ga-dicts.jar",
        "lucene-gosen-ipadic.jar",
        "mariadb-java-client.jar",
        "morfologik-crh-lt.jar",
        "morfologik-ukrainian-lt.jar",
        "morphology-el.jar",
        "opennlp-chunk-models.jar",
        "opennlp-postag-models.jar",
        "opennlp-tokenize-models.jar",
        "portuguese-pos-dict.jar",
        "spanish-pos-dict.jar",
    }
)


def is_needed(path: PurePosixPath) -> bool:
    """Indique si un fichier de LanguageTool sert au français.

    Args:
        path: Chemin dans l'archive, sans le dossier racine.
    """
    parts = path.parts
    if len(parts) == 1:
        return parts[0] in _TOP_LEVEL
    if parts[0] == "libs":
        return path.name not in _UNUSED_LIBS
    if parts[0] in ("META-INF", "third-party-licenses"):
        return True
    if parts[0] != "org":
        return False
    is_language_file = len(parts) > 4 and parts[2] in ("resource", "rules")
    if not is_language_file or parts[3] == _LANGUAGE:
        return True
    # Le serveur charge la liste des langues au démarrage : il lui faut leurs
    # classes et leurs mots courants, pas leurs dictionnaires.
    return path.suffix == ".class" or path.name == "common_words.txt"


def _extract_server(archive: Path, output: Path) -> None:
    with zipfile.ZipFile(archive) as content:
        for item in content.infolist():
            path = PurePosixPath(*PurePosixPath(item.filename).parts[1:])
            if item.is_dir() or not path.parts or ".." in path.parts or not is_needed(path):
                continue
            target = output / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with content.open(item) as source, target.open("wb") as file:
                shutil.copyfileobj(source, file, CHUNK_BYTES)


def _build_java(archive: Path, output: Path) -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        with zipfile.ZipFile(archive) as content:
            content.extractall(directory)
        jlink = next(Path(directory).glob("*/bin/jlink.exe"))
        subprocess.run(
            [
                str(jlink),
                "--add-modules",
                ",".join(_JAVA_MODULES),
                "--strip-debug",
                "--no-header-files",
                "--no-man-pages",
                "--compress",
                "zip-9",
                "--output",
                str(output),
            ],
            check=True,
            timeout=_JLINK_TIMEOUT_S,
        )


def main() -> None:
    """Télécharge et vérifie les archives, puis remplace le dossier précédent."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--downloads", type=Path, help="Dossier où garder les archives.")
    args = parser.parse_args()

    output = language_tool_dir()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        downloads = args.downloads or Path(temporary)
        downloads.mkdir(parents=True, exist_ok=True)
        server, java = fetch(_LANGUAGE_TOOL, downloads), fetch(_JAVA, downloads)
        shutil.rmtree(output, ignore_errors=True)
        _extract_server(server, output / SERVER_DIR_NAME)
        _build_java(java, output / JAVA_DIR_NAME)
    size = sum(file.stat().st_size for file in output.rglob("*") if file.is_file())
    logger.info("Correcteur prêt dans %s (%d Mo).", output, size >> 20)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
