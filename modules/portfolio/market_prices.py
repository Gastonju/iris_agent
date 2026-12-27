"""Cours de tous les titres et taux de change, demandés une fois par jour pour tout le module.

Le portefeuille et les fiches lisent la même copie. Rien n'est téléchargé tant qu'aucun des deux
n'en a besoin.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from PySide6.QtCore import QObject, Signal

from modules.portfolio.adapters.holdings_feeds import HoldingsFeeds
from modules.portfolio.adapters.shared_feeds import Edition
from modules.portfolio.entities.fund_contents import ContentsBook
from modules.portfolio.entities.index_fund import IndexFundBook
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.rate_book import RateBook

Run = Callable[[Callable[[], None]], None]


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


class MarketPrices(QObject):
    """La dernière copie reçue. Tout s'appelle depuis le fil Qt."""

    changed = Signal()
    # Émis par un autre fil : les cours reçus, et si c'est la dernière réponse.
    _received = Signal(object, bool)

    def __init__(self, feeds: HoldingsFeeds, run: Run, today: Callable[[], date]) -> None:
        """Ne demande rien encore (voir `ask`).

        Args:
            feeds: Où lire les cours et les taux de change.
            run: Exécute un travail lent.
            today: Date du jour.
        """
        super().__init__()
        self._feeds, self._run, self._today = feeds, run, today
        self._market: Market | None = None
        self._is_asking = self._has_asked = False
        self._received_on: date | None = None
        self._received.connect(self._on_received)

    @property
    def market(self) -> Market | None:
        """Les cours, `None` si aucun n'est encore arrivé."""
        return self._market

    @property
    def has_failed(self) -> bool:
        """Vrai si rien n'est arrivé alors qu'une demande est terminée."""
        return self._market is None and self._has_asked

    @property
    def notices(self) -> tuple[str, ...]:
        """Mentions demandées par les fournisseurs de ces données."""
        return () if self._market is None else self._market.notices

    def ask(self) -> None:
        """Lit la copie de ce PC, puis va chercher les cours du jour, une fois par jour."""
        today = self._today()
        if self._is_asking or self._received_on == today:
            return
        self._is_asking = True
        is_first = self._market is None
        self._run(lambda: self._fetch(today, is_first))

    def _fetch(self, today: date, is_first: bool) -> None:
        fresh = None
        try:
            if is_first and (saved := self._feeds.saved(today)):
                self._received.emit(Market(*saved), False)
            fresh = self._feeds.refresh(today)
        finally:
            # Même après une erreur imprévue : sinon Iris ne redemanderait plus jamais.
            self._received.emit(None if fresh is None else Market(*fresh), True)

    def _on_received(self, market: Market | None, is_last: bool) -> None:
        self._market = market or self._market
        if is_last:
            self._is_asking, self._has_asked = False, True
            self._received_on = self._today() if market else None
        self.changed.emit()
