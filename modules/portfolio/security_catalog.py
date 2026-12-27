"""Recherche d'une action ou d'un ETF, pour la fenêtre d'Iris.

La liste officielle est la même pour tout le monde : ce que la personne tape reste sur son PC. Rien
n'est lu ni téléchargé tant qu'elle n'a pas ouvert la page.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from PySide6.QtCore import QObject, Signal

from modules.portfolio.adapters.securities_feed import SecuritiesFeed, SecurityList
from modules.portfolio.entities.security import SecurityKind
from modules.portfolio.use_cases.find_daily_bets import is_daily_bet
from modules.portfolio.use_cases.search_securities import SearchResult, SecuritySearch
from shared.module_status import ModuleStatus

Run = Callable[[Callable[[], None]], None]


@dataclass(frozen=True)
class _Ready:
    """Une liste, prête à être cherchée."""

    day: date
    count: int
    notice: str
    search: SecuritySearch


class SecurityCatalog(QObject):
    """Tous les titres échangés en Europe. Tout s'appelle depuis le fil Qt."""

    changed = Signal()
    # Liste prête, et fin du travail (vrai si une liste est arrivée). Émis par un autre fil.
    _prepared = Signal(object)
    _finished = Signal(bool)

    def __init__(
        self,
        feed: SecuritiesFeed | None = None,
        run: Run | None = None,
        today: Callable[[], date] = date.today,
    ) -> None:
        """Ne lit rien encore (voir `open`).

        Args:
            feed: Où lire la liste.
            run: Exécute un travail lent (un fil à part par défaut).
            today: Date du jour.
        """
        super().__init__()
        self._feed = feed or SecuritiesFeed()
        self._run, self._today = run or _in_thread, today
        self._ready: _Ready | None = None
        self._is_busy = self._has_failed = False
        self._received_on: date | None = None
        self._prepared.connect(self._on_prepared)
        self._finished.connect(self._on_finished)

    def open(self) -> None:
        """Lit la copie de ce PC, puis va chercher une liste plus récente, une fois par jour."""
        if self._is_busy or self._received_on == self._today():
            return
        self._is_busy, self._has_failed = True, False
        known = self._ready.day if self._ready else None
        self._run(lambda: self._load(known))

    @property
    def status(self) -> ModuleStatus:
        """Prêt, en préparation, ou sans aucune liste."""
        if self._ready is not None:
            return ModuleStatus.RUNNING
        return ModuleStatus.UNAVAILABLE if self._has_failed else ModuleStatus.STARTING

    @property
    def count(self) -> int:
        """Nombre de titres de la liste."""
        return self._ready.count if self._ready else 0

    @property
    def listed_on(self) -> date | None:
        """Jour de la liste."""
        return self._ready.day if self._ready else None

    @property
    def notice(self) -> str:
        """Mention demandée par le fournisseur de la liste."""
        return self._ready.notice if self._ready else ""

    def find(self, text: str) -> SearchResult:
        """Cherche un titre par son nom ou son code. Vide tant que la liste n'est pas prête.

        Args:
            text: Ce que la personne a tapé.
        """
        return self._ready.search.find(text) if self._ready else SearchResult()

    def issuer_of(self, isin: str) -> str:
        """Code LEI de la société d'une action, vide s'il est inconnu.

        Args:
            isin: Code de l'action.
        """
        return next((known.issuer for known in self.find(isin).securities), "")

    def is_daily_bet(self, name: str, kind: str) -> bool:
        """Vrai pour un fonds qui multiplie les mouvements de la bourse, ou parie sur sa baisse.

        Args:
            name: Son nom.
            kind: Sa nature, parmi `SecurityKind`.
        """
        return is_daily_bet(name, SecurityKind(kind))

    def _load(self, known: date | None) -> None:
        has_received = False
        try:
            if known is None and (saved := self._feed.saved()):
                self._prepare(saved)
                known = saved.day
            if fresh := self._feed.refresh():
                has_received = True
                if fresh.day != known:
                    self._prepare(fresh)
        finally:
            # Même après une erreur imprévue : sinon Iris ne redemanderait plus jamais.
            self._finished.emit(has_received)

    def _prepare(self, found: SecurityList) -> None:
        search = SecuritySearch(found.securities)
        self._prepared.emit(_Ready(found.day, len(found.securities), found.notice, search))

    def _on_prepared(self, ready: _Ready) -> None:
        self._ready = ready
        self.changed.emit()

    def _on_finished(self, has_received: bool) -> None:
        self._is_busy, self._has_failed = False, not has_received
        if has_received:
            self._received_on = self._today()
        if self._ready is None:
            self.changed.emit()


def _in_thread(work: Callable[[], None]) -> None:
    # Fil `daemon` : quitter Iris n'attend pas la réponse.
    threading.Thread(target=work, name="iris-titres", daemon=True).start()
