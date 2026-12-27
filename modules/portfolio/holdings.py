"""Portefeuille de la personne, pour la fenêtre d'Iris.

Ses achats restent sur son PC, chiffrés. Pour les chiffrer, Iris télécharge les cours de tous les
titres, jamais seulement des siens : personne ne peut donc deviner ce qu'elle possède.
"""

from __future__ import annotations

import math
import threading
import uuid
from collections.abc import Callable, Sequence
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from modules.portfolio.adapters.broker_files import read_broker_file
from modules.portfolio.adapters.holdings_feeds import HoldingsFeeds, Market
from modules.portfolio.adapters.holdings_file import HoldingsFile, LockedHoldings
from modules.portfolio.adapters.typed_json import LONGEST_TEXT
from modules.portfolio.entities.broker_statement import BrokerFileError, FileProblem, Statement
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.holding import Purchase
from modules.portfolio.entities.isin import is_valid_isin
from modules.portfolio.entities.note import FollowedNote
from modules.portfolio.entities.risk import Review
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.market_prices import OLDEST_PRICES, MarketPrices, Run
from modules.portfolio.notes import Notes
from modules.portfolio.use_cases.clean_text import one_line
from modules.portfolio.use_cases.follow_note import follow_note
from modules.portfolio.use_cases.read_broker_lines import read_broker_lines
from modules.portfolio.use_cases.review_holdings import review_holdings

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


class Holdings(QObject):
    """Les achats de la personne et ce qu'ils valent. Tout s'appelle depuis le fil Qt."""

    changed = Signal()
    # Émis par un autre fil : les achats lus, le relevé lu.
    _opened = Signal(object)
    _was_read = Signal(object)

    def __init__(
        self,
        file: HoldingsFile | None = None,
        feeds: HoldingsFeeds | None = None,
        run: Run | None = None,
        today: Callable[[], date] = date.today,
        notes: Notes | None = None,
    ) -> None:
        """Ne lit rien encore (voir `open`).

        Args:
            file: Où sont gardés les achats.
            feeds: Où lire les cours et les taux de change.
            run: Exécute un travail lent (un fil à part par défaut).
            today: Date du jour.
            notes: Pourquoi la personne a chaque titre.
        """
        super().__init__()
        self._basis: Basis = lambda: (Currency.EURO, None)
        self._today = today
        self._file, self._run = file or HoldingsFile(), run or _in_thread
        self._prices = MarketPrices(feeds or HoldingsFeeds(), self._run, today)
        self._notes = notes or Notes(run=self._run, today=today)
        self._purchases: tuple[Purchase, ...] | None = None
        self._is_locked = self._is_opening = False
        self._cached: tuple[object, Review] | None = None
        self.statement: Statement | None = None
        self.file_problem: FileProblem | None = None
        self.is_reading_file = False
        self._opened.connect(self._on_opened)
        self._prices.changed.connect(self.changed)
        self._notes.changed.connect(self.changed)
        self._was_read.connect(self._on_read)

    def use_basis(self, basis: Basis) -> None:
        """Suit la devise choisie dans le module.

        Args:
            basis: La donne, avec son taux sans risque, à chaque calcul.
        """
        self._basis = basis

    def open(self) -> None:
        """Lit les achats une fois, puis va chercher les cours du jour s'il y en a.

        Un fichier qui ne s'est pas ouvert est essayé à nouveau : un antivirus ou une copie en ligne
        le tient parfois quelques secondes.
        """
        self._notes.open()
        if self._purchases is not None:
            self._ask()
        elif not self._is_opening:
            self._is_opening = True
            self._run(self._load)

    @property
    def prices(self) -> MarketPrices:
        """Cours de tous les titres suivis, que les fiches lisent aussi."""
        return self._prices

    @property
    def notes(self) -> Notes:
        """Pourquoi la personne a chaque titre."""
        return self._notes

    def follow(self, isin: str) -> FollowedNote | None:
        """Ce que la personne a écrit pour un titre, et ce que son cours a fait depuis.

        Args:
            isin: Son code.

        Returns:
            `None` si rien n'est écrit.
        """
        note, market, today = self._notes.find(isin), self._prices.market, self._today()
        if note is None:
            return None
        if market is None:
            return FollowedNote(note, None, None, is_stale=False)
        currency, _ = self._basis()
        return follow_note(note, market.prices.content, market.rates.content, currency, today)

    @property
    def state(self) -> HoldingsState:
        """Ce que l'écran peut montrer."""
        if self._is_locked:
            return HoldingsState.LOCKED
        if self._purchases is None:
            return HoldingsState.READING
        if not self._purchases:
            return HoldingsState.EMPTY
        if self._prices.market is not None:
            return HoldingsState.READY
        has_failed = self._prices.has_failed
        return HoldingsState.NO_PRICES if has_failed else HoldingsState.WAITING_FOR_PRICES

    @property
    def purchases(self) -> tuple[Purchase, ...]:
        """Tous les achats."""
        return self._purchases or ()

    @property
    def currencies(self) -> tuple[str, ...]:
        """Devises dans lesquelles un achat peut être entré, les plus courantes en premier."""
        market = self._prices.market
        known = market.rates.content.currencies if market else ()
        return tuple(dict.fromkeys((*Currency, *known)))

    @property
    def notices(self) -> tuple[str, ...]:
        """Mentions demandées par les fournisseurs des cours et des taux."""
        return self._prices.notices

    @property
    def review(self) -> Review | None:
        """Le portefeuille chiffré, `None` tant qu'il est vide ou que les cours manquent."""
        market = self._prices.market
        if not self._purchases or market is None:
            return None
        basis = (self._purchases, market, self._basis())
        if self._cached is None or self._cached[0] != basis:
            self._cached = (basis, self._review(self._purchases, market))
        return self._cached[1]

    @property
    def has_old_prices(self) -> bool:
        """Vrai si les cours datent trop pour dire ce que le portefeuille vaut aujourd'hui."""
        review = self.review
        return review is not None and self._today() - review.valuation.until > OLDEST_PRICES

    def simulate(self, purchase: Purchase) -> Review | None:
        """Ce que deviendrait le portefeuille avec un achat de plus. Rien n'est enregistré.

        Args:
            purchase: L'achat imaginé.
        """
        market = self._prices.market
        return None if market is None else self._review((*self.purchases, purchase), market)

    def _review(self, purchases: Sequence[Purchase], market: Market) -> Review:
        return review_in_market(purchases, market, *self._basis())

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
            name: Son nom, coupé s'il est trop long.
            kind: Sa nature, parmi `SecurityKind`.
            quantity: Nombre de titres.
            price: Prix payé pour un titre.
            currency: Devise payée.
            day: Jour de l'achat, `None` s'il est inconnu.

        Raises:
            ValueError: Une valeur est impossible.
        """
        today = self._today()
        if not is_valid_isin(isin) or not 0 < quantity < math.inf or not 0 <= price < math.inf:
            raise ValueError("achat impossible")
        if currency not in self.currencies or (day is not None and day > today):
            raise ValueError("devise ou date impossible")
        name, nature = one_line(name, LONGEST_TEXT), SecurityKind(kind)
        return Purchase(uuid.uuid4().hex, isin, name, nature, quantity, price, currency, day, today)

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
        gone = {purchase.isin for purchase in self._purchases}
        self._purchases = purchases
        # Seulement ce que la personne vient de retirer : après un nouveau départ, les raisons des
        # titres qu'elle n'a pas encore entrés à nouveau l'attendent.
        self._notes.forget(gone - {purchase.isin for purchase in purchases})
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
        """Va chercher les cours, sauf s'il n'y a rien à chiffrer."""
        if self._purchases:
            self._prices.ask()

    def _read(self, path: Path, currencies: Sequence[str], today: date) -> None:
        found: Statement | FileProblem = FileProblem.UNREADABLE
        try:
            statement = read_broker_lines(read_broker_file(path), currencies, today)
            has_code = statement.lines or statement.sold or statement.unclear or statement.cancelled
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


def review_in_market(
    purchases: Sequence[Purchase], market: Market, currency: Currency, risk_free: float | None
) -> Review:
    """Chiffre des achats avec les derniers cours reçus.

    Args:
        purchases: Les achats.
        market: Cours, taux de change, et ce qu'Iris sait des fonds.
        currency: Devise du résultat.
        risk_free: Ce que l'argent sans risque y rapporte, `None` s'il est inconnu.
    """
    return review_holdings(
        purchases,
        market.prices.content,
        market.rates.content,
        currency,
        risk_free,
        None if market.contents is None else market.contents.content,
        market.funds.content.hidden_hedges if market.funds else (),
    )


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la réponse.
    threading.Thread(target=work, name="iris-portefeuille", daemon=True).start()
