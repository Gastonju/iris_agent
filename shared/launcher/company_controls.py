"""Ce que la fenêtre d'Iris peut lire de la fiche d'une société."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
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


class CompaniesControls(Protocol):
    """Les sociétés dont Iris connaît les comptes."""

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
