"""Fiche d'un titre d'après ses cours, pour la fenêtre d'Iris.

Les cours sont ceux de tous les titres suivis : personne ne peut deviner lequel est regardé.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, Signal

from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.price_sheet import PriceSheet
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.market_prices import MarketPrices
from modules.portfolio.use_cases.read_prices import read_prices
from shared.module_status import ModuleStatus

# Devise voulue, et ce que l'argent sans risque y rapporte.
Basis = Callable[[], tuple[Currency, float | None]]


class PriceSheets(QObject):
    """Toutes les fiches possibles. Chacune se calcule en quelques millièmes de seconde."""

    changed = Signal()

    def __init__(self, prices: MarketPrices, basis: Basis) -> None:
        """Ne demande rien encore (voir `open`).

        Args:
            prices: Les cours, partagés avec le portefeuille.
            basis: Donne la devise choisie dans le module, et son taux sans risque.
        """
        super().__init__()
        self._prices, self._basis = prices, basis
        prices.changed.connect(self.changed)

    def open(self) -> None:
        """Va chercher les cours du jour s'il le faut."""
        self._prices.ask()

    @property
    def status(self) -> ModuleStatus:
        """Prêtes, en préparation, ou sans cours."""
        if self._prices.market is not None:
            return ModuleStatus.RUNNING
        return ModuleStatus.UNAVAILABLE if self._prices.has_failed else ModuleStatus.STARTING

    @property
    def notices(self) -> tuple[str, ...]:
        """Mentions demandées par les fournisseurs des cours et des taux."""
        return self._prices.notices

    def knows(self, isin: str) -> bool:
        """Vrai si Iris a un cours récent de ce titre.

        Args:
            isin: Son code.
        """
        market = self._prices.market
        return market is not None and market.prices.content.is_alive(isin)

    def read(self, isin: str, name: str, kind: str) -> PriceSheet | None:
        """Fiche d'un titre, `None` sans cours récent.

        Args:
            isin: Son code.
            name: Son nom.
            kind: Sa nature, parmi `SecurityKind`.
        """
        market = self._prices.market
        if market is None:
            return None
        currency, risk_free = self._basis()
        return read_prices(
            isin,
            name,
            SecurityKind(kind),
            market.prices.content,
            market.rates.content,
            currency,
            risk_free,
            None if market.contents is None else market.contents.content,
            None if market.funds is None else market.funds.content,
        )
