"""Cas d'usage : consulter et modifier les consentements utilisateur."""

from __future__ import annotations

from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.consent_repository import ConsentRepository


class ConsentManager:
    """Point d'accès unique aux consentements (refusé par défaut, opt-in strict)."""

    def __init__(self, repository: ConsentRepository) -> None:
        """Initialise le gestionnaire.

        Args:
            repository: Port de stockage des consentements.
        """
        self._repository = repository

    def is_granted(self, feature: ConsentFeature) -> bool:
        """Indique si l'utilisateur a accordé ce consentement.

        Args:
            feature: Fonctionnalité concernée.

        Returns:
            `False` si jamais statué (défaut sûr) ou explicitement refusé.
        """
        record = self._repository.get(feature)
        return record is not None and record.granted

    def set_consent(self, feature: ConsentFeature, *, granted: bool) -> None:
        """Accorde ou révoque un consentement.

        Args:
            feature: Fonctionnalité concernée.
            granted: `True` pour accorder, `False` pour révoquer.
        """
        self._repository.set(feature, granted=granted)
