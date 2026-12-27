"""Les idées préparées la nuit pour tout le monde, et leur dernière copie sur ce PC."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.portfolio.adapters.published_file import (
    Download,
    PublishedFile,
    UnreadableFile,
    portfolio_dir,
    read_json,
)
from modules.portfolio.adapters.published_ideas import read_books, read_stop
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.idea import IdeaBook, Market
from shared.web_file import web_file

_DATASET = "ideas"
# Mentions que ces fournisseurs demandent partout où leurs données sont montrées.
_CREDITED = ("sparcero_prices", "euronext_prices", "sec_accounts")
# Une édition d'avant la recherche hors des États-Unis ne connaît pas ces sources. Une nuit où elles
# ont manqué les cite encore : les idées déjà sorties en viennent.
_CREDITED_ABROAD = ("sparcero_accounts", "french_accounts", "ecb_rates")


@dataclass(frozen=True)
class Edition:
    """Les idées publiées dans chaque devise, et les mentions à montrer avec elles.

    `stopped_on` est le jour où Iris a cessé d'en montrer, dans toutes les devises à la fois.
    """

    books: Mapping[Currency, IdeaBook]
    notices: tuple[str, ...]
    stopped_on: date | None = None


class IdeasFeed:
    """Le fichier d'idées, en ligne et sur ce PC."""

    def __init__(self, directory: Path | None = None, download: Download = web_file) -> None:
        """Prépare le dossier de la copie.

        Args:
            directory: Où la garder (`<données d'Iris>/portfolio` par défaut).
            download: Va chercher une adresse, sans dépasser une taille.
        """
        directory = directory if directory is not None else portfolio_dir()
        self._file = PublishedFile(_DATASET, _CREDITED, directory, download, _CREDITED_ABROAD)

    def saved(self, today: date) -> Edition | None:
        """Dernière copie gardée, `None` s'il n'y en a pas ou si elle ne se lit plus.

        Args:
            today: Date du jour.
        """
        return self._file.saved(lambda content, notices: _edition(content, notices, today))

    def refresh(self, today: date) -> Edition | None:
        """Télécharge la dernière édition et la garde. Bloquant : jamais sur le fil Qt.

        Args:
            today: Date du jour.

        Returns:
            `None` si rien de lisible n'est en ligne : la copie d'avant n'a pas bougé.
        """
        return self._file.refresh(lambda content, notices: _edition(content, notices, today))

    @property
    def needs_update(self) -> bool:
        """Vrai si le fichier en ligne est écrit pour un Iris plus récent."""
        return self._file.needs_update


def _edition(content: bytes, notices: tuple[str, ...], today: date) -> Edition:
    published = read_json(content)
    books = read_books(published, today)
    uses_all = Currency.DOLLAR in books or Market.WORLD in books[Currency.EURO].steps
    if uses_all and len(notices) < len(_CREDITED) + len(_CREDITED_ABROAD):
        raise UnreadableFile("mention d'une source absente")
    return Edition(books, notices, read_stop(published, today))
