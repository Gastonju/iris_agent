"""Cours de tous les titres, taux de change et ce qu'Iris sait des fonds, pour un portefeuille.

Le fichier contient les 8 400 titres suivis, jamais seulement ceux de la personne : la demande ne
dit donc rien de ce qu'elle possède.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from modules.portfolio.adapters.published_contents import read_contents
from modules.portfolio.adapters.published_file import (
    Download,
    OneManifest,
    PublishedFile,
    portfolio_dir,
)
from modules.portfolio.adapters.published_histories import read_histories
from modules.portfolio.adapters.published_index_funds import read_index_funds
from modules.portfolio.adapters.published_rates import read_rates
from modules.portfolio.adapters.shared_feeds import Edition, SharedFeed
from modules.portfolio.entities.fund_contents import ContentsBook
from modules.portfolio.entities.index_fund import IndexFundBook
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.rate_book import RateBook
from shared.web_file import web_file

_HISTORIES, _RATES = "histories", "exchange-rates"
_CONTENTS, _FUNDS = "fund-contents", "index-funds"


@dataclass(frozen=True)
class Market:
    """Cours, taux de change, et ce qu'Iris sait des fonds.

    Attributes:
        prices: Cours de chaque semaine.
        rates: Taux de change.
        contents: Contenu des indices, `None` s'il n'est jamais arrivé : tout le reste marche sans.
        funds: Les ETF comparés à ceux du même indice, `None` de même.
    """

    prices: Edition[HistoryBook]
    rates: Edition[RateBook]
    contents: Edition[ContentsBook] | None = None
    funds: Edition[IndexFundBook] | None = None

    @property
    def notices(self) -> tuple[str, ...]:
        """Mentions demandées par leurs fournisseurs, une seule fois chacune."""
        received = (self.prices, self.rates, self.contents, self.funds)
        return tuple(dict.fromkeys(text for part in received if part for text in part.notices))


class HoldingsFeeds:
    """Ces fichiers, toujours lus ensemble.

    Les cours ne servent à rien sans les taux. Le contenu des indices et la comparaison des fonds,
    eux, peuvent manquer.
    """

    def __init__(self, directory: Path | None = None, download: Download = web_file) -> None:
        """Prépare le dossier de leurs copies. Ne télécharge rien.

        Args:
            directory: Où les garder (`<données d'Iris>/portfolio` par défaut).
            download: Va chercher une adresse, sans dépasser une taille.
        """
        folder = directory if directory is not None else portfolio_dir()
        self._manifest = OneManifest(download)
        self._histories: SharedFeed[HistoryBook] = SharedFeed(
            PublishedFile(
                _HISTORIES,
                ("sparcero_prices", "euronext_prices", "sec_reference_prices"),
                folder / _HISTORIES,
                self._manifest,
            ),
            read_histories,
        )
        self._rates: SharedFeed[RateBook] = SharedFeed(
            PublishedFile(_RATES, ("ecb_rates",), folder / _RATES, self._manifest), read_rates
        )
        self._contents: SharedFeed[ContentsBook] = SharedFeed(
            PublishedFile(_CONTENTS, ("sec_funds",), folder / _CONTENTS, self._manifest),
            read_contents,
        )
        # En plus de celles des trois autres fichiers : la liste des ETF et les comptes.
        self._funds: SharedFeed[IndexFundBook] = SharedFeed(
            PublishedFile(
                _FUNDS,
                ("esma_securities", "sec_accounts", "french_accounts"),
                folder / _FUNDS,
                self._manifest,
            ),
            read_index_funds,
        )

    def saved(self, today: date) -> Market | None:
        """Dernières copies de ce PC, `None` si les cours ou les taux manquent.

        Args:
            today: Date du jour.
        """
        histories, rates = self._histories.saved(today), self._rates.saved(today)
        if histories is None or rates is None:
            return None
        return Market(histories, rates, self._contents.saved(today), self._funds.saved(today))

    def refresh(self, today: date) -> Market | None:
        """Télécharge les dernières éditions. Bloquant : jamais sur le fil Qt.

        Args:
            today: Date du jour.
        """
        self._manifest.forget()
        histories = self._histories.refresh(today) or self._histories.saved(today)
        rates = self._rates.refresh(today) or self._rates.saved(today)
        if histories is None or rates is None:
            return None
        contents = self._contents.refresh(today) or self._contents.saved(today)
        funds = self._funds.refresh(today) or self._funds.saved(today)
        return Market(histories, rates, contents, funds)
