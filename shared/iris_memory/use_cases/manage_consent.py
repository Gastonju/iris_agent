"""Cas d'usage : consulter et modifier les consentements utilisateur."""

from __future__ import annotations

from shared.iris_memory.entities.consent import (
    ENABLED_BY_DEFAULT,
    ConsentFeature,
    ConsentStatus,
)
from shared.iris_memory.use_cases.consent_repository import ConsentRepository


class ConsentManager:
    """Point d'accès unique aux consentements."""

    def __init__(self, repository: ConsentRepository) -> None:
        """Initialise le gestionnaire.

        Args:
            repository: Port de stockage des consentements.
        """
        self._repository = repository

    def is_granted(self, feature: ConsentFeature) -> bool:
        """Indique si la fonctionnalité est autorisée.

        Args:
            feature: Fonctionnalité concernée.

        Returns:
            Le choix de l'utilisateur s'il en a fait un ; sinon `True` seulement
            pour les fonctionnalités de `ENABLED_BY_DEFAULT`.
        """
        status = self.status(feature)
        if status is ConsentStatus.UNDECIDED:
            return feature in ENABLED_BY_DEFAULT
        return status is ConsentStatus.GRANTED

    def status(self, feature: ConsentFeature) -> ConsentStatus:
        """Indique si `feature` a été accordée, refusée, ou jamais demandée.

        Args:
            feature: Fonctionnalité concernée.

        Returns:
            `UNDECIDED` si jamais statué, quel que soit le réglage par défaut.
        """
        record = self._repository.get(feature)
        if record is None:
            return ConsentStatus.UNDECIDED
        return ConsentStatus.GRANTED if record.granted else ConsentStatus.DECLINED

    def needs_answer(self, feature: ConsentFeature) -> bool:
        """Indique si la question reste à poser : pas de réponse, ni de réglage par défaut."""
        undecided = self.status(feature) is ConsentStatus.UNDECIDED
        return undecided and feature not in ENABLED_BY_DEFAULT

    def set_consent(self, feature: ConsentFeature, *, granted: bool) -> None:
        """Accorde ou révoque un consentement.

        Args:
            feature: Fonctionnalité concernée.
            granted: `True` pour accorder, `False` pour révoquer.
        """
        self._repository.set(feature, granted=granted)
