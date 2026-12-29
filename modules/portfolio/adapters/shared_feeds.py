"""Fichiers préparés la nuit pour tout le monde, et leur dernière copie sur ce PC."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Generic, TypeVar

from modules.portfolio.adapters.ideas_feed import Edition as IdeasEdition
from modules.portfolio.adapters.ideas_feed import IdeasFeed
from modules.portfolio.adapters.published_economy import read_economy
from modules.portfolio.adapters.published_file import (
    Download,
    OneManifest,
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
# Mentions que ces fournisseurs demandent partout où leurs données sont montrées. La BCE veut aussi
# qu'un chiffre calculé à partir des siens le dise : c'est la mention d'Iris lui-même.
_PRICES = ("sparcero_prices", "euronext_prices", "ecb_rates")
_STATISTICS = ("ecb_yields", "us_treasury", "eurostat", "bls", "world_bank", "cftc", "eia")
# Une édition d'avant l'arrivée du pétrole ne cite pas cette source, et doit se lire encore.
_OIL = ("eia_oil",)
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

    @property
    def needs_update(self) -> bool:
        """Vrai si le fichier en ligne est écrit pour un Iris plus récent."""
        return self._file.needs_update

    def _edition(self, content: bytes, notices: tuple[str, ...], today: date) -> Edition[_T]:
        return Edition(self._read(read_json(content), today), notices)


@dataclass(frozen=True)
class Received:
    """Dernière édition de chaque fichier, `None` pour ce qui n'est jamais arrivé.

    Attributes:
        ideas: Sociétés à étudier, et leur bilan.
        trends: Tendances, dans chaque devise.
        news: Ce dont parle la presse.
        economy: Chiffres officiels de l'économie.
        young: Jeunes sociétés à surveiller.
        needs_update: Vrai si l'un d'eux est écrit pour un Iris plus récent.
    """

    ideas: IdeasEdition | None = None
    trends: Edition[Mapping[Currency, TrendBook]] | None = None
    news: Edition[NewsBook] | None = None
    economy: Edition[EconomyBook] | None = None
    young: Edition[YoungBook] | None = None
    needs_update: bool = False

    def updated(self, fresh: Received) -> Received:
        """Garde l'ancienne édition de ce qui a manqué cette fois.

        Args:
            fresh: Ce qui vient d'arriver.
        """
        return Received(
            fresh.ideas or self.ideas,
            fresh.trends or self.trends,
            fresh.news or self.news,
            fresh.economy or self.economy,
            fresh.young or self.young,
            fresh.needs_update,
        )


class SharedFeeds:
    """Tous ces fichiers, demandés ensemble."""

    def __init__(self, directory: Path | None = None, download: Download = web_file) -> None:
        """Prépare le dossier de leurs copies. Ne télécharge rien.

        Args:
            directory: Où les garder (`<données d'Iris>/portfolio` par défaut).
            download: Va chercher une adresse, sans dépasser une taille.
        """
        folder = directory if directory is not None else portfolio_dir()
        self._manifest = OneManifest(download)

        def file(
            dataset: str, credited: tuple[str, ...], if_cited: tuple[str, ...] = ()
        ) -> PublishedFile:
            return PublishedFile(dataset, credited, folder / dataset, self._manifest, if_cited)

        self._ideas = IdeasFeed(folder, self._manifest)
        self._trends: SharedFeed[Mapping[Currency, TrendBook]] = SharedFeed(
            file("trends", (*_PRICES, "sparcero_etfs", "trends")), read_trends
        )
        self._news: SharedFeed[NewsBook] = SharedFeed(
            file("news", ("press", *_PRICES, "news")), read_news
        )
        self._economy: SharedFeed[EconomyBook] = SharedFeed(
            file("economy", _STATISTICS, _OIL), read_economy
        )
        self._young: SharedFeed[YoungBook] = SharedFeed(file("young-companies", _YOUNG), read_young)

    def saved(self, today: date) -> Received:
        """Dernières copies gardées.

        Args:
            today: Date du jour.
        """
        return Received(
            self._ideas.saved(today),
            self._trends.saved(today),
            self._news.saved(today),
            self._economy.saved(today),
            self._young.saved(today),
        )

    def refresh(self, today: date) -> Received:
        """Télécharge les dernières éditions et les garde. Bloquant : jamais sur le fil Qt.

        Args:
            today: Date du jour.
        """
        self._manifest.forget()
        feeds = (self._ideas, self._trends, self._news, self._economy, self._young)
        return Received(
            self._ideas.refresh(today),
            self._trends.refresh(today),
            self._news.refresh(today),
            self._economy.refresh(today),
            self._young.refresh(today),
            any(feed.needs_update for feed in feeds),
        )
