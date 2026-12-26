"""Rapporte les idées préparées pour tout le monde, et en garde la dernière copie sur ce PC.

Chaque PC télécharge le même petit fichier public : rien n'est envoyé, ni compte ni portefeuille. Le
manifeste dit quel fichier lire et quelle est son empreinte. Un fichier abîmé, coupé ou écrit pour
une autre version d'Iris est refusé en entier, et la copie d'avant reste en place.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import logging
import re
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from modules.portfolio.adapters.published_ideas import UnreadableIdeas, read_books
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.idea import IdeaBook, Market
from shared.app_paths import app_data_dir
from shared.web_file import WebFile, web_file

logger = logging.getLogger(__name__)

_RELEASE = "https://github.com/Gastonju/iris_agent/releases/download/market-data/"
_MANIFEST = "manifest.json"
_SCHEMA_VERSION = 1
_DATASET = "ideas"
# Le nom vient d'un fichier téléchargé : il ne doit pas pouvoir désigner un autre dossier.
_FILE_NAME = re.compile(r"ideas\.[0-9a-f]{12}\.json\.gz")
_LARGEST_MANIFEST = 1_000_000
_LARGEST_FILE = 5_000_000
_LARGEST_CONTENT = 50_000_000
# Mentions que ces fournisseurs demandent partout où leurs données sont montrées.
_CREDITED = ("sparcero_prices", "euronext_prices", "sec_accounts")
_CREDITED_ABROAD = ("sparcero_accounts", "french_accounts", "ecb_rates")
_LONGEST_NOTICE = 1_000

Download = Callable[[str, int], WebFile | None]


@dataclass(frozen=True)
class Edition:
    """Les idées publiées dans chaque devise, et les mentions à montrer avec elles."""

    books: Mapping[Currency, IdeaBook]
    notices: tuple[str, ...]


class IdeasFeed:
    """Le fichier d'idées, en ligne et sur ce PC."""

    def __init__(self, directory: Path | None = None, download: Download = web_file) -> None:
        """Prépare le dossier de la copie.

        Args:
            directory: Où la garder (`<données d'Iris>/portfolio` par défaut).
            download: Va chercher une adresse, sans dépasser une taille.
        """
        self._directory = directory if directory is not None else app_data_dir() / "portfolio"
        self._download = download

    def saved(self, today: date) -> Edition | None:
        """Dernière copie gardée, `None` s'il n'y en a pas ou si elle ne se lit plus.

        Args:
            today: Date du jour.
        """
        try:
            manifest = _parse((self._directory / _MANIFEST).read_bytes())
            content = (self._directory / _cited_file(manifest)[0]).read_bytes()
            return _read_edition(manifest, content, today)
        except FileNotFoundError:
            return None
        except (OSError, UnreadableIdeas) as error:
            logger.warning("Copie des idées illisible : %s.", type(error).__name__)
            return None

    def refresh(self, today: date) -> Edition | None:
        """Télécharge la dernière édition et la garde. Bloquant : jamais sur le fil Qt.

        Args:
            today: Date du jour.

        Returns:
            `None` si rien de lisible n'est en ligne : la copie d'avant n'a pas bougé.
        """
        received = self._download(_RELEASE + _MANIFEST, _LARGEST_MANIFEST)
        if received is None:
            return None
        try:
            manifest = _parse(received.data)
            name, digest = _cited_file(manifest)
            content = self._saved_file(name, digest) or self._fetch(name)
            if content is None:
                return None
            edition = _read_edition(manifest, content, today)
        except UnreadableIdeas as error:
            logger.warning("Idées en ligne refusées : %s.", error)
            return None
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
                if old.name != name and _FILE_NAME.fullmatch(old.name):
                    old.unlink()
        except OSError as error:
            logger.warning("Idées non gardées sur le disque : %s.", type(error).__name__)


def _replace(path: Path, content: bytes) -> None:
    # Écriture puis renommage : un arrêt brutal ne laisse pas un fichier à moitié écrit.
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _cited_file(manifest: Any) -> tuple[str, str]:
    """Nom et empreinte du fichier d'idées que cite un manifeste.

    Raises:
        UnreadableIdeas: Le manifeste est abîmé, ou ne cite pas d'idées.
    """
    try:
        if manifest["schema_version"] != _SCHEMA_VERSION:
            raise UnreadableIdeas("manifeste d'une autre version")
        entry = manifest["datasets"][_DATASET]
        name, digest = entry["file"], entry["sha256"]
    except (KeyError, TypeError) as error:
        raise UnreadableIdeas("aucune idée dans le manifeste") from error
    if not isinstance(name, str) or not _FILE_NAME.fullmatch(name):
        raise UnreadableIdeas("nom de fichier inattendu")
    return name, digest


def _read_edition(manifest: Any, content: bytes, today: date) -> Edition:
    """Vérifie un fichier contre son manifeste, puis le lit.

    Raises:
        UnreadableIdeas: L'un des deux n'est pas celui attendu.
    """
    if _digest(content) != _cited_file(manifest)[1]:
        raise UnreadableIdeas("empreinte différente")
    books = read_books(_parse(_decompress(content)), today)
    uses_all = Currency.DOLLAR in books or Market.WORLD in books[Currency.EURO].steps
    return Edition(books, _notices(manifest, uses_all))


def _parse(content: bytes) -> Any:
    try:
        return json.loads(content)
    except (ValueError, RecursionError) as error:
        raise UnreadableIdeas(f"JSON illisible ({type(error).__name__})") from error


def _notices(manifest: Any, uses_all: bool) -> tuple[str, ...]:
    """Mentions obligatoires. Sans elles, ni les cours ni les comptes ne peuvent être montrés."""
    try:
        sources = manifest["sources"]
        # Une édition d'avant la recherche hors des États-Unis ne connaît pas ces sources. Une
        # nuit où elles ont manqué les cite encore : les idées déjà sorties en viennent.
        abroad = tuple(n for n in _CREDITED_ABROAD if uses_all or n in sources)
        notices = tuple(sources[name]["attribution"] for name in (*_CREDITED, *abroad))
    except (KeyError, TypeError) as error:
        raise UnreadableIdeas("mention d'une source absente") from error
    if not all(isinstance(text, str) and 0 < len(text) <= _LONGEST_NOTICE for text in notices):
        raise UnreadableIdeas("mention d'une source inattendue")
    return notices


def _decompress(content: bytes) -> bytes:
    """Décompresse sans jamais dépasser une taille : quelques octets peuvent en cacher des Go."""
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(content)) as file:
            data = file.read(_LARGEST_CONTENT + 1)
    except (OSError, EOFError, zlib.error) as error:
        raise UnreadableIdeas(f"fichier abîmé ({type(error).__name__})") from error
    if len(data) > _LARGEST_CONTENT:
        raise UnreadableIdeas("fichier trop grand")
    return data
