"""Ce que la fenêtre d'Iris peut lire de la fiche d'une société."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from shared.module_status import ModuleStatus


class CompanySheetItem(Protocol):
    """Une fiche demandée."""

    @property
    def code(self) -> str:
        """Code demandé."""
        ...

    @property
    def status(self) -> ModuleStatus:
        """Prête, en préparation, ou impossible."""
        ...

    @property
    def document(self) -> Mapping[str, Any]:
        """La fiche en données simples, vide tant qu'elle n'est pas prête.

        Sa forme est décrite dans `docs/financial-intelligence-architecture.md`.
        """
        ...

    @property
    def notices(self) -> Sequence[str]:
        """Mentions demandées par les fournisseurs de ces données."""
        ...


class OwnReportsControls(Protocol):
    """Les rapports annuels que la personne a ouverts."""

    def is_possible(self, isin: str) -> bool:
        """Vrai si une société de ce pays publie un rapport qu'Iris sait lire."""
        ...

    def years(self, isin: str) -> Sequence[date]:
        """Fin de chaque exercice lu, du plus récent au plus ancien."""
        ...

    def is_reading(self, isin: str) -> bool:
        """Vrai pendant la lecture d'un rapport de cette société."""
        ...

    def problem(self, isin: str) -> str | None:
        """Pourquoi le dernier n'a pas été gardé, parmi `own_report_card.REPORT_PROBLEMS`."""
        ...

    def add(self, isin: str, name: str, path: Path) -> None:
        """Lit un rapport, sans bloquer."""
        ...

    def add_doubtful(self) -> None:
        """Garde le dernier rapport refusé : la personne confirme que c'est la bonne société."""
        ...

    def remove(self, isin: str) -> None:
        """Oublie les rapports d'une société."""
        ...


class CompaniesControls(Protocol):
    """Les sociétés dont Iris connaît les comptes."""

    @property
    def own_reports(self) -> OwnReportsControls:
        """Les rapports ouverts par la personne, pour les autres."""
        ...

    @property
    def changed(self) -> Any:
        """Signal Qt sans argument."""
        ...

    @property
    def sheet(self) -> CompanySheetItem | None:
        """Dernière fiche demandée."""
        ...

    def open(self) -> None:
        """Prépare la liste de ces sociétés, et en cherche une plus récente."""
        ...

    def knows(self, code: str) -> bool:
        """Vrai si la fiche de cette société existe."""
        ...

    def show(self, code: str) -> None:
        """Prépare la fiche d'une société, sans bloquer."""
        ...

    def look_back(self, day: date) -> Mapping[str, Any] | None:
        """Ce que les comptes de la fiche affichée disaient un jour passé, `None` si inconnu."""
        ...
