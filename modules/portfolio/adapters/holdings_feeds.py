"""Cours de tous les titres et taux de change, pour chiffrer un portefeuille.

Le fichier contient les 8 400 titres suivis, jamais seulement ceux de la personne : la demande ne
dit donc rien de ce qu'elle possède.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from modules.portfolio.adapters.published_file import Download, PublishedFile, portfolio_dir
from modules.portfolio.adapters.published_histories import read_histories
from modules.portfolio.adapters.published_rates import read_rates
from modules.portfolio.adapters.shared_feeds import Edition, SharedFeed
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.rate_book import RateBook
from shared.web_file import web_file

_HISTORIES, _RATES = "histories", "exchange-rates"
_Market = tuple[Edition[HistoryBook], Edition[RateBook]]


class HoldingsFeeds:
    """Ces deux fichiers, toujours lus ensemble : l'un ne sert à rien sans l'autre."""

    def __init__(self, directory: Path | None = None, download: Download = web_file) -> None:
        """Prépare le dossier de leurs copies. Ne télécharge rien.

        Args:
            directory: Où les garder (`<données d'Iris>/portfolio` par défaut).
            download: Va chercher une adresse, sans dépasser une taille.
        """
        folder = directory if directory is not None else portfolio_dir()
        self._histories: SharedFeed[HistoryBook] = SharedFeed(
            PublishedFile(
                _HISTORIES,
                ("sparcero_prices", "euronext_prices", "sec_reference_prices"),
                folder / _HISTORIES,
                download,
            ),
            read_histories,
        )
        self._rates: SharedFeed[RateBook] = SharedFeed(
            PublishedFile(_RATES, ("ecb_rates",), folder / _RATES, download), read_rates
        )

    def saved(self, today: date) -> _Market | None:
        """Dernières copies de ce PC, `None` si l'une manque.

        Args:
            today: Date du jour.
        """
        histories, rates = self._histories.saved(today), self._rates.saved(today)
        return None if histories is None or rates is None else (histories, rates)

    def refresh(self, today: date) -> _Market | None:
        """Télécharge les dernières éditions. Bloquant : jamais sur le fil Qt.

        Args:
            today: Date du jour.
        """
        histories = self._histories.refresh(today) or self._histories.saved(today)
        rates = self._rates.refresh(today) or self._rates.saved(today)
        return None if histories is None or rates is None else (histories, rates)
