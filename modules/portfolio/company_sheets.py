"""Fiche d'une société, pour la fenêtre d'Iris : ses comptes, son passé et ses semblables.

Le répertoire des sociétés est le même pour tout le monde. Une fiche est calculée sur ce PC, à la
demande : Iris n'envoie à personne le nom de la société.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from PySide6.QtCore import QObject, Signal

from modules.portfolio.adapters.company_feed import CompanyFeed, UnreadableCompany
from modules.portfolio.adapters.profile_export import export_earlier_view
from modules.portfolio.adapters.shared_feeds import Edition
from modules.portfolio.company_dossier import (
    Basis,
    Dossier,
    build_dossier,
    build_own_dossier,
)
from modules.portfolio.entities.currency import Currency
from modules.portfolio.entities.insider_trade import InsiderBook
from modules.portfolio.entities.listed_company import CompanyDirectory
from modules.portfolio.entities.profile import FinancialProfile
from modules.portfolio.market_prices import MarketPrices
from modules.portfolio.own_reports import OwnReports
from modules.portfolio.use_cases.look_back import look_back
from shared.module_status import ModuleStatus

logger = logging.getLogger(__name__)

Run = Callable[[Callable[[], None]], None]
_Directory = Edition[CompanyDirectory]


@dataclass(frozen=True)
class CompanySheet:
    """La fiche demandée, prête ou non.

    Attributes:
        code: Société demandée.
        status: Prête, en préparation, ou impossible.
        document: La fiche en données simples, voir `profile_export`. Vide tant qu'elle n'est pas
            prête. Sa vie en bourse y est jointe quand les cours sont là, voir `market_export`.
        notices: Mentions à montrer avec elle.
        profile: D'où vient ce document (voir `CompanySheets.look_back`).
    """

    code: str
    status: ModuleStatus
    document: Mapping[str, Any]
    notices: tuple[str, ...] = ()
    profile: FinancialProfile | None = field(default=None, repr=False)


class CompanySheets(QObject):
    """Toutes les fiches possibles, une à la fois. Tout s'appelle depuis le fil Qt."""

    changed = Signal()
    # Répertoire arrivé, opérations des dirigeants arrivées, fin de la recherche (vrai si le
    # répertoire est frais), fiche prête : d'un autre fil.
    _arrived = Signal(object)
    _told = Signal(object)
    _finished = Signal(bool)
    _built = Signal(int, object)

    def __init__(
        self,
        feed: CompanyFeed | None = None,
        run: Run | None = None,
        today: Callable[[], date] = date.today,
        own_reports: OwnReports | None = None,
    ) -> None:
        """Ne lit rien encore (voir `open`).

        Args:
            feed: Où lire le répertoire et les comptes.
            run: Exécute un travail lent (un fil à part par défaut).
            today: Date du jour, à l'heure universelle.
            own_reports: Rapports ouverts par la personne.
        """
        super().__init__()
        self._feed = feed or CompanyFeed()
        self._own = own_reports or OwnReports(today=today)
        self._run, self._today = run or _in_thread, today
        self._directory: _Directory | None = None
        self._insiders: Edition[InsiderBook] | None = None
        self._is_busy = False
        self._received_on: date | None = None
        self._sheet: CompanySheet | None = None
        self._turn = 0
        self._prices: MarketPrices | None = None
        self._basis: Callable[[], Basis] = lambda: (Currency.EURO, None)
        self._arrived.connect(self._on_arrived)
        self._told.connect(self._on_told)
        self._finished.connect(self._on_finished)
        self._built.connect(self._on_built)
        self._own.changed.connect(self.changed)

    @property
    def own_reports(self) -> OwnReports:
        """Rapports ouverts par la personne, pour les sociétés qu'Iris ne connaît pas."""
        return self._own

    def use_market(self, prices: MarketPrices, basis: Callable[[], Basis]) -> None:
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
        return self._is_listed(code) or self._own.find(code) is not None

    def _is_listed(self, code: str) -> bool:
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

    def look_back(self, day: date) -> Mapping[str, Any] | None:
        """Ce que les comptes de la fiche affichée disaient un jour passé.

        Args:
            day: Le jour.

        Returns:
            Voir `export_earlier_view`. `None` si aucun rapport d'avant ce jour n'est connu.
        """
        profile = self._sheet.profile if self._sheet else None
        view = None if profile is None else look_back(profile, day)
        return None if view is None else export_earlier_view(view)

    def _start(self, code: str) -> None:
        known, own, today = self._directory, self._own.find(code), self._today()
        company = known.content.find(code) if known else None
        market, basis = self._prices.market if self._prices else None, self._basis()
        insiders = self._insiders

        def build() -> Dossier | None:
            if known is not None and company is not None:
                return build_dossier(
                    self._feed, company, code, known, today, market, insiders, basis
                )
            return None if own is None else build_own_dossier(own, today, market, basis)

        self._turn += 1
        turn = self._turn
        self._run(lambda: self._prepare(turn, code, build))

    def _load(self, today: date, has_copy: bool) -> None:
        fresh = None
        try:
            if not has_copy and (saved := self._feed.directory.saved(today)):
                self._arrived.emit(saved)
            if fresh := self._feed.directory.refresh(today):
                self._arrived.emit(fresh)
            insiders = self._feed.insiders
            if told := insiders.refresh(today) or (None if has_copy else insiders.saved(today)):
                self._told.emit(told)
        finally:
            # Même après une erreur imprévue : sinon Iris ne redemanderait plus jamais.
            self._finished.emit(fresh is not None)

    def _prepare(self, turn: int, code: str, build: Callable[[], Dossier | None]) -> None:
        sheet = CompanySheet(code, ModuleStatus.UNAVAILABLE, {})
        try:
            if found := build():
                sheet = CompanySheet(
                    code, ModuleStatus.RUNNING, found.document, found.notices, found.profile
                )
        except UnreadableCompany as error:
            logger.warning("Fiche impossible : %s.", error)
        finally:
            self._built.emit(turn, sheet)

    def _on_arrived(self, directory: _Directory) -> None:
        self._directory = directory
        self.changed.emit()

    def _on_told(self, insiders: Edition[InsiderBook]) -> None:
        self._insiders = insiders
        self.refresh()

    def _on_finished(self, is_fresh: bool) -> None:
        self._is_busy = False
        if is_fresh:
            self._received_on = self._today()

    def _on_built(self, turn: int, sheet: CompanySheet) -> None:
        # Une autre fiche, ou la même avec les cours, a pu être demandée entre-temps.
        if turn == self._turn and self._sheet is not None and self._sheet.code == sheet.code:
            self._sheet = sheet
            self.changed.emit()


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la réponse.
    threading.Thread(target=work, name="iris-fiche", daemon=True).start()
