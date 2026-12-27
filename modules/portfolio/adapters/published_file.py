"""Rapporte un fichier préparé la nuit pour tout le monde, et en garde la dernière copie sur ce PC.

Chaque PC télécharge le même fichier public : rien n'est envoyé, ni compte ni portefeuille. Le
manifeste dit quel fichier lire et quelle est son empreinte. Un fichier abîmé, coupé ou écrit pour
une autre version d'Iris est refusé en entier, et la copie d'avant reste en place. S'il est écrit
pour une version plus récente, `needs_update` le dit : attendre ne servirait à rien.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import logging
import re
import zlib
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, TypeVar

from modules.portfolio.adapters.typed_json import NewerVersion
from shared.app_paths import app_data_dir
from shared.web_file import WebFile, web_file

logger = logging.getLogger(__name__)

_RELEASE = "https://github.com/Gastonju/iris_agent/releases/download/market-data/"
_MANIFEST = "manifest.json"
_SCHEMA_VERSION = 1
_LARGEST_MANIFEST = 1_000_000
_LARGEST_FILE = 5_000_000
_LARGEST_CONTENT = 50_000_000
_LONGEST_NOTICE = 1_000

_T = TypeVar("_T")
Download = Callable[[str, int], WebFile | None]
# Reçoit le contenu et les mentions à montrer avec lui. Lève `ValueError` s'il n'est pas lisible.
Read = Callable[[bytes, tuple[str, ...]], _T]


class UnreadableFile(ValueError):
    """Le fichier n'est pas celui attendu."""


def portfolio_dir() -> Path:
    """Dossier des copies du Portfolio, sur ce PC."""
    return app_data_dir() / "portfolio"


def universal_today() -> date:
    """Date du jour à l'heure universelle, celle des fichiers publiés.

    Quand ils sortent, vers 5 h à Paris, il est encore la veille à New York : avec la date locale,
    Iris y refuserait une édition qui semble venir du lendemain.
    """
    return datetime.now(UTC).date()


def read_json(content: bytes) -> Any:
    """Lit un texte JSON venu d'Internet.

    Args:
        content: Le texte.

    Raises:
        UnreadableFile: Il est mal formé.
    """
    try:
        return json.loads(content)
    except (ValueError, RecursionError) as error:
        raise UnreadableFile(f"JSON illisible ({type(error).__name__})") from error


class OneManifest:
    """Téléchargement qui ne demande le manifeste qu'une fois par tour, pour plusieurs fichiers.

    Tous ses lecteurs voient ainsi la même édition, et des milliers de PC demandent cinq fois moins
    au site.
    """

    def __init__(self, download: Download = web_file) -> None:
        """Ne télécharge rien encore.

        Args:
            download: Va chercher une adresse, sans dépasser une taille.
        """
        self._download = download
        self._manifest: WebFile | None = None

    def __call__(self, address: str, max_bytes: int) -> WebFile | None:
        """Va chercher une adresse, ou redonne le manifeste de ce tour.

        Args:
            address: Ce qu'il faut télécharger.
            max_bytes: Taille à ne pas dépasser.
        """
        if address != _RELEASE + _MANIFEST:
            return self._download(address, max_bytes)
        if self._manifest is None:
            self._manifest = self._download(address, max_bytes)
        return self._manifest

    def forget(self) -> None:
        """Commence un nouveau tour : le manifeste sera redemandé."""
        self._manifest = None


class PublishedFile:
    """Un des fichiers publiés, en ligne et sur ce PC.

    Attributes:
        needs_update: Vrai si le fichier en ligne est écrit pour un Iris plus récent.
    """

    def __init__(
        self,
        dataset: str,
        credited: tuple[str, ...],
        directory: Path,
        download: Download = web_file,
        credited_if_cited: tuple[str, ...] = (),
    ) -> None:
        """Prépare la lecture. Ne télécharge rien.

        Args:
            dataset: Nom du fichier dans le manifeste.
            credited: Sources dont la mention est obligatoire partout où il est montré.
            directory: Où garder la copie. Deux fichiers ne partagent pas le même dossier.
            download: Va chercher une adresse, sans dépasser une taille.
            credited_if_cited: Sources dont la mention suit les autres quand le manifeste les
                cite. Une édition d'avant leur arrivée ne les connaît pas.
        """
        self.needs_update = False
        self._dataset, self._credited = dataset, credited
        self._credited_if_cited = credited_if_cited
        self._directory, self._download = directory, download
        # Le nom vient d'un fichier téléchargé : il ne doit pas pouvoir désigner un autre dossier.
        self._file_name = re.compile(rf"{re.escape(dataset)}\.[0-9a-f]{{12}}\.(?:json|csv)\.gz")

    def saved(self, read: Read[_T]) -> _T | None:
        """Dernière copie gardée, `None` s'il n'y en a pas ou si elle ne se lit plus.

        Args:
            read: Lit son contenu.
        """
        try:
            manifest = read_json((self._directory / _MANIFEST).read_bytes())
            content = (self._directory / self._cited_file(manifest)[0]).read_bytes()
            return self._read(manifest, content, read)
        except FileNotFoundError:
            return None
        except (OSError, ValueError, NewerVersion) as error:
            logger.warning("Copie de « %s » illisible : %s.", self._dataset, type(error).__name__)
            return None

    def refresh(self, read: Read[_T]) -> _T | None:
        """Télécharge la dernière édition et la garde. Bloquant : jamais sur le fil Qt.

        Args:
            read: Lit son contenu.

        Returns:
            `None` si rien de lisible n'est en ligne : la copie d'avant n'a pas bougé.
        """
        received = self._download(_RELEASE + _MANIFEST, _LARGEST_MANIFEST)
        if received is None:
            return None
        try:
            manifest = read_json(received.data)
            name, digest = self._cited_file(manifest)
            content = self._saved_file(name, digest) or self._fetch(name)
            if content is None:
                return None
            edition = self._read(manifest, content, read)
        except (ValueError, NewerVersion) as error:
            self.needs_update = isinstance(error, NewerVersion)
            logger.warning("« %s » en ligne refusé : %s.", self._dataset, error)
            return None
        self.needs_update = False
        self._save(received.data, name, content)
        return edition

    def _saved_file(self, name: str, digest: str) -> bytes | None:
        """Fichier déjà sur ce PC, s'il est intact : inutile de le reprendre."""
        try:
            content = (self._directory / name).read_bytes()
        except OSError:
            return None
        return content if _digest(content) == digest else None

    def _fetch(self, name: str) -> bytes | None:
        file = self._download(_RELEASE + name, _LARGEST_FILE)
        return None if file is None else file.data

    def _save(self, manifest: bytes, name: str, content: bytes) -> None:
        """Garde l'édition. Le manifeste en dernier : il ne cite jamais un fichier absent."""
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            _replace(self._directory / name, content)
            _replace(self._directory / _MANIFEST, manifest)
            for old in self._directory.iterdir():
                if old.name != name and self._file_name.fullmatch(old.name):
                    old.unlink()
        except OSError as error:
            logger.warning(
                "« %s » non gardé sur le disque : %s.", self._dataset, type(error).__name__
            )

    def _cited_file(self, manifest: Any) -> tuple[str, str]:
        """Nom et empreinte du fichier que cite un manifeste.

        Raises:
            UnreadableFile: Le manifeste est abîmé, ou ne le cite pas.
            NewerVersion: Il est écrit pour un Iris plus récent.
        """
        try:
            version = manifest["schema_version"]
            if type(version) is int and version > _SCHEMA_VERSION:
                raise NewerVersion(f"manifeste de version {version}")
            if version != _SCHEMA_VERSION:
                raise UnreadableFile("manifeste d'une version inconnue")
            entry = manifest["datasets"][self._dataset]
            name, digest = entry["file"], entry["sha256"]
        except (KeyError, TypeError) as error:
            raise UnreadableFile("absent du manifeste") from error
        if not isinstance(name, str) or not self._file_name.fullmatch(name):
            raise UnreadableFile("nom de fichier inattendu")
        return name, digest

    def _read(self, manifest: Any, content: bytes, read: Read[_T]) -> _T:
        """Vérifie un fichier contre son manifeste, puis le lit.

        Raises:
            ValueError: L'un des deux n'est pas celui attendu.
            NewerVersion: L'un des deux est écrit pour un Iris plus récent.
        """
        if _digest(content) != self._cited_file(manifest)[1]:
            raise UnreadableFile("empreinte différente")
        return read(_decompress(content), self._notices(manifest))

    def _notices(self, manifest: Any) -> tuple[str, ...]:
        """Mentions obligatoires. Sans elles, les données ne peuvent pas être montrées."""
        try:
            sources = manifest["sources"]
            others = (name for name in self._credited_if_cited if name in sources)
            notices = tuple(sources[n]["attribution"] for n in (*self._credited, *others))
        except (KeyError, TypeError) as error:
            raise UnreadableFile("mention d'une source absente") from error
        if not all(isinstance(text, str) and 0 < len(text) <= _LONGEST_NOTICE for text in notices):
            raise UnreadableFile("mention d'une source inattendue")
        # Deux fichiers d'un même fournisseur ont souvent la même mention.
        return tuple(dict.fromkeys(notices))


def _replace(path: Path, content: bytes) -> None:
    # Écriture puis renommage : un arrêt brutal ne laisse pas un fichier à moitié écrit.
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _decompress(content: bytes) -> bytes:
    """Décompresse sans jamais dépasser une taille : quelques octets peuvent en cacher des Go."""
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(content)) as file:
            data = file.read(_LARGEST_CONTENT + 1)
    except (OSError, EOFError, zlib.error) as error:
        raise UnreadableFile(f"fichier abîmé ({type(error).__name__})") from error
    if len(data) > _LARGEST_CONTENT:
        raise UnreadableFile("fichier trop grand")
    return data
