"""Portefeuille de la personne, pour la fenêtre d'Iris.

Ses achats restent sur son PC, chiffrés. Pour les chiffrer, Iris télécharge les cours de tous les
titres, jamais seulement des siens : personne ne peut donc deviner ce qu'elle possède. Rien n'est
téléchargé tant qu'elle n'a rien entré.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from modules.portfolio.adapters.broker_files import read_broker_file
from modules.portfolio.adapters.holdings_feeds import HoldingsFeeds
from modules.portfolio.adapters.holdings_file import HoldingsFile, LockedHoldings
from modules.portfolio.adapters.shared_feeds import Edition
from modules.portfolio.entities.broker_statement import BrokerFileError, FileProblem, Statement
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.holding import Purchase
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.price_history import HistoryBook
from modules.portfolio.entities.rate_book import RateBook
from modules.portfolio.entities.risk import Review
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.use_cases.read_broker_lines import read_broker_lines
from modules.portfolio.use_cases.review_holdings import review_holdings

Run = Callable[[Callable[[], None]], None]
# Devise voulue, et ce que l'argent sans risque y rapporte.
Basis = Callable[[], tuple[Currency, float | None]]


class HoldingsState(StrEnum):
    """Où en est le portefeuille."""

    READING = "reading"
    # Le fichier existe, mais la clé manque : rien n'est montré, rien n'est effacé.
    LOCKED = "locked"
    EMPTY = "empty"
    WAITING_FOR_PRICES = "waiting_for_prices"
    NO_PRICES = "no_prices"
    READY = "ready"


@dataclass(frozen=True)
class _Market:
    """Cours et taux de change."""

    prices: Edition[HistoryBook]
    rates: Edition[RateBook]


class Holdings(QObject):
    """Les achats de la personne et ce qu'ils valent. Tout s'appelle depuis le fil Qt."""

    changed = Signal()
    # Émis par un autre fil : les achats lus, les cours reçus, le relevé lu.
    _opened = Signal(object)
    _received = Signal(object, bool)
    _was_read = Signal(object)

    def __init__(
        self,
        file: HoldingsFile | None = None,
        feeds: HoldingsFeeds | None = None,
        run: Run | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        """Ne lit rien encore (voir `open`).

        Args:
            file: Où sont gardés les achats.
            feeds: Où lire les cours et les taux de change.
            run: Exécute un travail lent (un fil à part par défaut).
            today: Date du jour.
        """
        super().__init__()
        self._basis: Basis = lambda: (Currency.EURO, None)
        self._today = today
        self._file, self._feeds = file or HoldingsFile(), feeds or HoldingsFeeds()
        self._run = run or _in_thread
        self._purchases: tuple[Purchase, ...] | None = None
        self._market: _Market | None = None
        self._is_locked = self._is_opening = self._is_asking = self._has_asked = False
        self._received_on: date | None = None
        self._cached: tuple[object, Review] | None = None
        self.statement: Statement | None = None
        self.file_problem: FileProblem | None = None
        self.is_reading_file = False
        self._opened.connect(self._on_opened)
        self._received.connect(self._on_received)
        self._was_read.connect(self._on_read)

    def use_basis(self, basis: Basis) -> None:
        """Suit la devise choisie dans le module.

        Args:
            basis: La donne, avec son taux sans risque, à chaque calcul.
        """
        self._basis = basis

    def open(self) -> None:
        """Lit les achats une fois, puis va chercher les cours du jour s'il y en a."""
        if self._purchases is not None:
            self._ask()
        elif not self._is_opening and not self._is_locked:
            self._is_opening = True
            self._run(self._load)

    @property
    def state(self) -> HoldingsState:
        """Ce que l'écran peut montrer."""
        if self._is_locked:
            return HoldingsState.LOCKED
        if self._purchases is None:
            return HoldingsState.READING
        if not self._purchases:
            return HoldingsState.EMPTY
        if self._market is not None:
            return HoldingsState.READY
        return HoldingsState.NO_PRICES if self._has_asked else HoldingsState.WAITING_FOR_PRICES

    @property
    def purchases(self) -> tuple[Purchase, ...]:
        """Tous les achats."""
        return self._purchases or ()

    @property
    def currencies(self) -> tuple[str, ...]:
        """Devises dans lesquelles un achat peut être entré, les plus courantes en premier."""
        known = self._market.rates.content.currencies if self._market else ()
        return tuple(dict.fromkeys((*Currency, *known)))

    @property
    def notices(self) -> tuple[str, ...]:
        """Mentions demandées par les fournisseurs des cours et des taux."""
        if self._market is None:
            return ()
        return tuple(dict.fromkeys((*self._market.prices.notices, *self._market.rates.notices)))

    @property
    def review(self) -> Review | None:
        """Le portefeuille chiffré, `None` tant qu'il est vide ou que les cours manquent."""
        if not self._purchases or self._market is None:
            return None
        basis = (self._purchases, self._market, self._basis())
        if self._cached is None or self._cached[0] != basis:
            self._cached = (basis, self._review(self._purchases, self._market))
        return self._cached[1]

    def simulate(self, purchase: Purchase) -> Review | None:
        """Ce que deviendrait le portefeuille avec un achat de plus. Rien n'est enregistré.

        Args:
            purchase: L'achat imaginé.
        """
        if self._market is None:
            return None
        return self._review((*self.purchases, purchase), self._market)

    def _review(self, purchases: Sequence[Purchase], market: _Market) -> Review:
        currency, risk_free = self._basis()
        return review_holdings(
            purchases, market.prices.content, market.rates.content, currency, risk_free
        )

    def new_purchase(
        self,
        isin: str,
        name: str,
        kind: str,
        quantity: float,
        price: float,
        currency: str,
        day: date | None,
    ) -> Purchase:
        """Prépare un achat, sans l'enregistrer.

        Args:
            isin: Code du titre.
            name: Son nom.
            kind: Sa nature, parmi `SecurityKind`.
            quantity: Nombre de titres.
            price: Prix payé pour un titre.
            currency: Devise payée.
            day: Jour de l'achat, `None` s'il est inconnu.

        Raises:
            ValueError: Une valeur est impossible.
        """
        today = self._today()
        if not is_valid_isin(isin) or not quantity > 0 or not price >= 0:
            raise ValueError("achat impossible")
        if currency not in self.currencies or (day is not None and day > today):
            raise ValueError("devise ou date impossible")
        return Purchase(
            uuid.uuid4().hex, isin, name, SecurityKind(kind), quantity, price, currency, day, today
        )

    def add(self, purchases: Sequence[Purchase], replacing: str = "") -> bool:
        """Enregistre des achats.

        Args:
            purchases: Achats préparés par `new_purchase`.
            replacing: Achat qu'ils remplacent, désigné par son `key`.

        Returns:
            Faux si le PC a refusé : rien n'a changé.
        """
        kept = [purchase for purchase in self.purchases if purchase.key != replacing]
        return self._save((*kept, *purchases))

    def remove(self, key: str) -> bool:
        """Retire un achat.

        Args:
            key: Son numéro.

        Returns:
            Faux si le PC a refusé : rien n'a changé.
        """
        return self._save(tuple(bought for bought in self.purchases if bought.key != key))

    def start_over(self) -> bool:
        """Repart d'un portefeuille vide. L'ancien fichier est mis de côté, pas effacé."""
        try:
            self._file.set_aside(datetime.now())
        except LockedHoldings:
            return False
        self._is_locked, self._purchases = False, ()
        self.changed.emit()
        return True

    def read_file(self, path: Path) -> None:
        """Lit le relevé d'un courtier, sans rien enregistrer (voir `statement`).

        Args:
            path: Fichier choisi par la personne.
        """
        if self.is_reading_file:
            return
        self.forget_file()
        self.is_reading_file = True
        currencies, today = self.currencies, self._today()
        self._run(lambda: self._read(path, currencies, today))
        self.changed.emit()

    def forget_file(self) -> None:
        """Oublie le relevé lu."""
        self.statement = self.file_problem = None

    def _save(self, purchases: tuple[Purchase, ...]) -> bool:
        if self._purchases is None:
            return False
        try:
            self._file.save(purchases)
        except LockedHoldings:
            return False
        self._purchases = purchases
        self._ask()
        self.changed.emit()
        return True

    def _load(self) -> None:
        found: tuple[Purchase, ...] | None = None
        try:
            found = self._file.load()
        except LockedHoldings:
            pass
        finally:
            self._opened.emit(found)

    def _on_opened(self, found: tuple[Purchase, ...] | None) -> None:
        self._is_opening, self._is_locked, self._purchases = False, found is None, found
        self._ask()
        self.changed.emit()

    def _ask(self) -> None:
        """Va chercher les cours, une fois par jour."""
        today = self._today()
        if not self._purchases or self._is_asking or self._received_on == today:
            return
        self._is_asking = True
        is_first = self._market is None
        self._run(lambda: self._fetch(today, is_first))

    def _fetch(self, today: date, is_first: bool) -> None:
        fresh = None
        try:
            if is_first and (saved := self._feeds.saved(today)):
                self._received.emit(_Market(*saved), False)
            fresh = self._feeds.refresh(today)
        finally:
            # Même après une erreur imprévue : sinon Iris ne redemanderait plus jamais.
            self._received.emit(None if fresh is None else _Market(*fresh), True)

    def _on_received(self, market: _Market | None, is_last: bool) -> None:
        self._market = market or self._market
        if is_last:
            self._is_asking, self._has_asked = False, True
            self._received_on = self._today() if market else None
        self.changed.emit()

    def _read(self, path: Path, currencies: Sequence[str], today: date) -> None:
        found: Statement | FileProblem = FileProblem.UNREADABLE
        try:
            statement = read_broker_lines(read_broker_file(path), currencies, today)
            has_code = statement.lines or statement.sold or statement.unclear
            found = statement if has_code else FileProblem.NO_ISIN
        except BrokerFileError as error:
            found = error.problem
        finally:
            self._was_read.emit(found)

    def _on_read(self, found: Statement | FileProblem) -> None:
        self.is_reading_file = False
        if isinstance(found, Statement):
            self.statement = found
        else:
            self.file_problem = found
        self.changed.emit()


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la réponse.
    threading.Thread(target=work, name="iris-portefeuille", daemon=True).start()
