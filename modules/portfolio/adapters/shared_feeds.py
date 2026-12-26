"""Fichiers préparés la nuit pour tout le monde, et leur dernière copie sur ce PC.

Les idées ont leur propre lecture (`ideas_feed`) : elles se lisent encore dans une ancienne forme.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Generic, TypeVar

from modules.portfolio.adapters.published_economy import read_economy
from modules.portfolio.adapters.published_file import (
    Download,
    PublishedFile,
    portfolio_dir,
    read_json,
)
from modules.portfolio.adapters.published_news import read_news
from modules.portfolio.adapters.published_trends import read_trends
from modules.portfolio.adapters.published_young import read_young
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.economy import EconomyBook
from modules.portfolio.entities.news import NewsBook
from modules.portfolio.entities.trend import TrendBook
from modules.portfolio.entities.young_company import YoungBook
from shared.web_file import web_file

_T = TypeVar("_T")
# Mentions que ces fournisseurs demandent partout où leurs données sont montrées.
_PRICES = ("sparcero_prices", "euronext_prices", "ecb_rates")
_STATISTICS = ("ecb_yields", "us_treasury", "eurostat", "bls", "world_bank", "cftc", "eia")
_YOUNG = ("sec_registers", "sec_accounts", "sec_raises", "cordis", *_PRICES)


@dataclass(frozen=True)
class Edition(Generic[_T]):
    """Contenu d'un fichier, et les mentions à montrer avec lui."""

    content: _T
    notices: tuple[str, ...]


class SharedFeed(Generic[_T]):
    """Un de ces fichiers, en ligne et sur ce PC."""

    def __init__(self, file: PublishedFile, read: Callable[[Any, date], _T]) -> None:
        """Associe un fichier et sa lecture.

        Args:
            file: Le fichier.
            read: Vérifie et lit son contenu. Lève `ValueError` s'il n'est pas correct.
        """
        self._file, self._read = file, read

    def saved(self, today: date) -> Edition[_T] | None:
        """Dernière copie gardée, `None` s'il n'y en a pas ou si elle ne se lit plus.

        Args:
            today: Date du jour.
        """
        return self._file.saved(lambda content, notices: self._edition(content, notices, today))

    def refresh(self, today: date) -> Edition[_T] | None:
        """Télécharge la dernière édition et la garde. Bloquant : jamais sur le fil Qt.

        Args:
            today: Date du jour.

        Returns:
            `None` si rien de lisible n'est en ligne : la copie d'avant n'a pas bougé.
        """
        return self._file.refresh(lambda content, notices: self._edition(content, notices, today))

    def _edition(self, content: bytes, notices: tuple[str, ...], today: date) -> Edition[_T]:
        return Edition(self._read(read_json(content), today), notices)


class SharedFeeds:
    """Tous ces fichiers, sauf les idées.

    Attributes:
        trends: Tendances, dans chaque devise.
        news: Ce dont parle la presse.
        economy: Chiffres officiels de l'économie.
        young: Jeunes sociétés à surveiller.
    """

    def __init__(self, directory: Path | None = None, download: Download = web_file) -> None:
        """Prépare le dossier de leurs copies. Ne télécharge rien.

        Args:
            directory: Où les garder (`<données d'Iris>/portfolio` par défaut).
            download: Va chercher une adresse, sans dépasser une taille.
        """
        folder = directory if directory is not None else portfolio_dir()

        def file(dataset: str, credited: tuple[str, ...]) -> PublishedFile:
            return PublishedFile(dataset, credited, folder / dataset, download)

        self.trends: SharedFeed[Mapping[Currency, TrendBook]] = SharedFeed(
            file("trends", (*_PRICES, "sparcero_etfs")), read_trends
        )
        self.news: SharedFeed[NewsBook] = SharedFeed(file("news", ("press", *_PRICES)), read_news)
        self.economy: SharedFeed[EconomyBook] = SharedFeed(
            file("economy", _STATISTICS), read_economy
        )
        self.young: SharedFeed[YoungBook] = SharedFeed(file("young-companies", _YOUNG), read_young)
