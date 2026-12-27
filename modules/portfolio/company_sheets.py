"""Fiche d'une société, pour la fenêtre d'Iris : ses comptes, son passé et ses semblables.

Le répertoire des sociétés est le même pour tout le monde. Une fiche est calculée sur ce PC, à la
demande : Iris n'envoie à personne le nom de la société.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from PySide6.QtCore import QObject, Signal

from modules.portfolio.adapters.company_feed import (
    CompanyFeed,
    UnreadableCompany,
    gather_company,
)
from modules.portfolio.adapters.market_export import export_market
from modules.portfolio.adapters.profile_export import export_profile
from modules.portfolio.adapters.shared_feeds import Edition
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.listed_company import CompanyDirectory, ListedCompany
from modules.portfolio.entities.price_story import MarketView
from modules.portfolio.entities.profile import FinancialProfile
from modules.portfolio.entities.quote import Quote
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.market_prices import Market, MarketPrices
from modules.portfolio.use_cases.build_financial_profile import build_financial_profile
from modules.portfolio.use_cases.explain_price import explain_price
from modules.portfolio.use_cases.read_prices import read_prices
from shared.module_status import ModuleStatus

logger = logging.getLogger(__name__)

Run = Callable[[Callable[[], None]], None]
# Devise choisie, et ce que l'argent sans risque y rapporte.
Basis = Callable[[], tuple[Currency, float | None]]
_Directory = Edition[CompanyDirectory]
_MARKET = "market"


@dataclass(frozen=True)
class CompanySheet:
    """La fiche demandée, prête ou non.

    Attributes:
        code: Société demandée.
        status: Prête, en préparation, ou impossible.
        document: La fiche en données simples, voir `profile_export`. Vide tant qu'elle n'est pas
            prête. Sa vie en bourse y est jointe quand les cours sont là, voir `market_export`.
        notices: Mentions à montrer avec elle.
    """

    code: str
    status: ModuleStatus
    document: Mapping[str, Any]
    notices: tuple[str, ...] = ()


class CompanySheets(QObject):
    """Toutes les fiches possibles, une à la fois. Tout s'appelle depuis le fil Qt."""

    changed = Signal()
    # Répertoire arrivé, fin de sa recherche (vrai s'il est frais), fiche prête : d'un autre fil.
    _arrived = Signal(object)
    _finished = Signal(bool)
    _built = Signal(int, object)

    def __init__(
        self,
        feed: CompanyFeed | None = None,
        run: Run | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        """Ne lit rien encore (voir `open`).

        Args:
            feed: Où lire le répertoire et les comptes.
            run: Exécute un travail lent (un fil à part par défaut).
            today: Date du jour, à l'heure universelle.
        """
        super().__init__()
        self._feed = feed or CompanyFeed()
        self._run, self._today = run or _in_thread, today
        self._directory: _Directory | None = None
        self._is_busy = False
        self._received_on: date | None = None
        self._sheet: CompanySheet | None = None
        self._turn = 0
        self._prices: MarketPrices | None = None
        self._basis: Basis = lambda: (Currency.EURO, None)
        self._arrived.connect(self._on_arrived)
        self._finished.connect(self._on_finished)
        self._built.connect(self._on_built)

    def use_market(self, prices: MarketPrices, basis: Basis) -> None:
        """Joint aux comptes la vie en bourse de la société.

        Args:
            prices: Les cours, partagés avec le portefeuille.
            basis: Donne la devise choisie dans le module, et son taux sans risque.
        """
        self._prices, self._basis = prices, basis
        prices.changed.connect(self.refresh)

    def refresh(self) -> None:
        """Refait la fiche demandée, sans la cacher : les cours ou la devise ont changé."""
        if self._sheet is not None and self._sheet.status is not ModuleStatus.UNAVAILABLE:
            self._start(self._sheet.code)

    def open(self) -> None:
        """Lit la copie de ce PC, puis va chercher un répertoire plus récent, une fois par jour."""
        if self._is_busy or self._received_on == self._today():
            return
        self._is_busy = True
        today, has_copy = self._today(), self._directory is not None
        self._run(lambda: self._load(today, has_copy))

    def knows(self, code: str) -> bool:
        """Vrai si Iris a les comptes de cette société.

        Args:
            code: Code ISIN d'un de ses titres, ou son numéro à la SEC.
        """
        return self._directory is not None and self._directory.content.find(code) is not None

    @property
    def sheet(self) -> CompanySheet | None:
        """Dernière fiche demandée, `None` si aucune ne l'a été."""
        return self._sheet

    def show(self, code: str) -> None:
        """Prépare la fiche d'une société, sans bloquer.

        Args:
            code: Code ISIN d'un de ses titres, ou son numéro à la SEC.
        """
        if self._prices is not None:
            self._prices.ask()
        is_known = self.knows(code)
        status = ModuleStatus.STARTING if is_known else ModuleStatus.UNAVAILABLE
        self._sheet = CompanySheet(code, status, {})
        self.changed.emit()
        if is_known:
            self._start(code)

    def _start(self, code: str) -> None:
        known, today = self._directory, self._today()
        company = known.content.find(code) if known else None
        if known is None or company is None:
            return
        market, basis = self._prices.market if self._prices else None, self._basis()
        self._turn += 1
        turn = self._turn
        self._run(lambda: self._prepare(turn, code, company, known, today, market, basis))

    def _load(self, today: date, has_copy: bool) -> None:
        fresh = None
        try:
            if not has_copy and (saved := self._feed.directory.saved(today)):
                self._arrived.emit(saved)
            if fresh := self._feed.directory.refresh(today):
                self._arrived.emit(fresh)
        finally:
            # Même après une erreur imprévue : sinon Iris ne redemanderait plus jamais.
            self._finished.emit(fresh is not None)

    def _prepare(
        self,
        turn: int,
        code: str,
        company: ListedCompany,
        known: _Directory,
        today: date,
        market: Market | None,
        basis: tuple[Currency, float | None],
    ) -> None:
        sheet = CompanySheet(code, ModuleStatus.UNAVAILABLE, {})
        try:
            sheet = self._build(code, company, known, today, market, basis) or sheet
        except UnreadableCompany as error:
            logger.warning("Fiche impossible : %s.", error)
        finally:
            self._built.emit(turn, sheet)

    def _build(
        self,
        code: str,
        company: ListedCompany,
        known: _Directory,
        today: date,
        market: Market | None,
        basis: tuple[Currency, float | None],
    ) -> CompanySheet | None:
        feed = self._feed.accounts(company.group)
        accounts = feed.refresh(today) or feed.saved(today)
        if accounts is None:
            return None
        found = gather_company(company, code, accounts.content, known.content, today)
        profile = build_financial_profile(found.record, today, found.others)
        if profile is None:
            return None
        document, notices = export_profile(profile), (*accounts.notices, *known.notices)
        if market is not None:
            isin = code if code in company.quotes else next(iter(company.quotes), code)
            view = _look_at_market(profile, found.record.quote, isin, market, basis)
            document[_MARKET] = export_market(view)
            notices = (*notices, *market.prices.notices, *market.rates.notices)
        return CompanySheet(code, ModuleStatus.RUNNING, document, tuple(dict.fromkeys(notices)))

    def _on_arrived(self, directory: _Directory) -> None:
        self._directory = directory
        self.changed.emit()

    def _on_finished(self, is_fresh: bool) -> None:
        self._is_busy = False
        if is_fresh:
            self._received_on = self._today()

    def _on_built(self, turn: int, sheet: CompanySheet) -> None:
        # Une autre fiche, ou la même avec les cours, a pu être demandée entre-temps.
        if turn == self._turn and self._sheet is not None and self._sheet.code == sheet.code:
            self._sheet = sheet
            self.changed.emit()


def _look_at_market(
    profile: FinancialProfile,
    quote: Quote | None,
    isin: str,
    market: Market,
    basis: tuple[Currency, float | None],
) -> MarketView:
    """Ce que les cours disent de l'action, et ce qu'ils disent face aux comptes."""
    prices, rates = market.prices.content, market.rates.content
    currency, risk_free = basis
    sheet = None
    if prices.is_alive(isin):
        name = profile.company.name
        sheet = read_prices(isin, name, SecurityKind.SHARE, prices, rates, currency, risk_free)
    metrics = {metric.definition.id: metric for metric in profile.metrics}
    moves, usual = explain_price(metrics, profile.history, quote, isin, prices, rates, currency)
    return MarketView(sheet, moves, usual, currency)


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la réponse.
    threading.Thread(target=work, name="iris-fiche", daemon=True).start()
