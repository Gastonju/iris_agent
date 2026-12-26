"""La liste des titres échangés en Europe, et sa dernière copie sur ce PC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.portfolio.adapters.published_file import Download, PublishedFile, portfolio_dir
from modules.portfolio.adapters.published_securities import read_securities
from modules.portfolio.entities.security import Security
from shared.web_file import web_file

_DATASET = "securities"
# L'autorité européenne des marchés demande d'être citée.
_CREDITED = ("esma_securities",)


@dataclass(frozen=True)
class SecurityList:
    """Les titres publiés, et la mention à montrer avec eux."""

    day: date
    securities: tuple[Security, ...]
    notice: str


class SecuritiesFeed:
    """Le fichier des titres, en ligne et sur ce PC."""

    def __init__(self, directory: Path | None = None, download: Download = web_file) -> None:
        """Prépare le dossier de la copie.

        Args:
            directory: Où la garder (`<données d'Iris>/portfolio/securities` par défaut).
            download: Va chercher une adresse, sans dépasser une taille.
        """
        directory = directory if directory is not None else portfolio_dir() / _DATASET
        self._file = PublishedFile(_DATASET, _CREDITED, directory, download)

    def saved(self) -> SecurityList | None:
        """Dernière copie gardée, `None` s'il n'y en a pas ou si elle ne se lit plus."""
        return self._file.saved(_list)

    def refresh(self) -> SecurityList | None:
        """Télécharge la dernière liste et la garde. Bloquant : jamais sur le fil Qt.

        Returns:
            `None` si rien de lisible n'est en ligne : la copie d'avant n'a pas bougé.
        """
        return self._file.refresh(_list)


def _list(content: bytes, notices: tuple[str, ...]) -> SecurityList:
    # Un texte qui n'est pas de l'UTF-8 lève `UnicodeDecodeError`, une `ValueError`.
    day, securities = read_securities(content.decode("utf-8"))
    return SecurityList(day, securities, *notices)
