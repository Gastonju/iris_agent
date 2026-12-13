"""Port (interface) d'accès au stockage des consentements.

`ConsentManager` dépend de ce `Protocol`, jamais d'un moteur de stockage
concret (Dependency Inversion) — l'adapter SQLite dans `adapters/` n'est
qu'une implémentation parmi d'autres possibles.
"""

from __future__ import annotations

from typing import Protocol

from shared.iris_memory.entities.consent import ConsentFeature, ConsentRecord


class ConsentRepository(Protocol):
    """Port de lecture/écriture d'un consentement par fonctionnalité."""

    def get(self, feature: ConsentFeature) -> ConsentRecord | None:
        """Lit l'état actuel d'un consentement.

        Args:
            feature: Fonctionnalité concernée.

        Returns:
            L'enregistrement le plus récent, ou `None` si jamais statué.
        """
        ...

    def set(self, feature: ConsentFeature, *, granted: bool) -> None:
        """Enregistre l'état d'un consentement.

        Args:
            feature: Fonctionnalité concernée.
            granted: `True` si l'utilisateur a accordé le consentement.
        """
        ...
