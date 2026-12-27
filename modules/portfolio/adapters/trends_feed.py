"""Les tendances mesurées la nuit pour tout le monde, et leur dernière copie sur ce PC."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.portfolio.adapters.published_file import (
    Download,
    PublishedFile,
    portfolio_dir,
    read_json,
)
from modules.portfolio.adapters.published_trends import read_trends
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.trend import TrendBook
from shared.web_file import web_file

_DATASET = "trends"
# Mentions que ces fournisseurs demandent partout où leurs données sont montrées.
_CREDITED = ("sparcero_prices", "euronext_prices", "ecb_rates", "sparcero_etfs")


@dataclass(frozen=True)
class TrendsEdition:
    """Les tendances publiées dans chaque devise, et les mentions à montrer avec elles."""

    books: Mapping[Currency, TrendBook]
    notices: tuple[str, ...]


class TrendsFeed:
    """Le fichier des tendances, en ligne et sur ce PC."""

    def __init__(self, directory: Path | None = None, download: Download = web_file) -> None:
        """Prépare le dossier de la copie.

        Args:
            directory: Où la garder (`<données d'Iris>/portfolio/trends` par défaut).
            download: Va chercher une adresse, sans dépasser une taille.
        """
        directory = directory if directory is not None else portfolio_dir() / _DATASET
        self._file = PublishedFile(_DATASET, _CREDITED, directory, download)

    def saved(self, today: date) -> TrendsEdition | None:
        """Dernière copie gardée, `None` s'il n'y en a pas ou si elle ne se lit plus.

        Args:
            today: Date du jour.
        """
        return self._file.saved(lambda content, notices: _edition(content, notices, today))

    def refresh(self, today: date) -> TrendsEdition | None:
        """Télécharge la dernière édition et la garde. Bloquant : jamais sur le fil Qt.

        Args:
            today: Date du jour.

        Returns:
            `None` si rien de lisible n'est en ligne : la copie d'avant n'a pas bougé.
        """
        return self._file.refresh(lambda content, notices: _edition(content, notices, today))


def _edition(content: bytes, notices: tuple[str, ...], today: date) -> TrendsEdition:
    return TrendsEdition(read_trends(read_json(content), today), notices)
