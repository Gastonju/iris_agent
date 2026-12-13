"""Cas d'usage : confirmer par IA (niveau 2) une fenêtre ambiguë.

Fail-open à chaque étage : classifieur absent (pas de clé configurée),
consentement refusé, ou appel IA en échec retombent tous sur
`default_if_unavailable` — jamais de blocage ni de crash à cause d'un
service externe indisponible (`security.md` : timeout obligatoire, déjà
appliqué dans l'adapter Groq).
"""

from __future__ import annotations

import logging

from modules.focus_guard.use_cases.activity_classifier import ActivityClassifier
from shared.iris_memory.entities.consent import ConsentFeature, ConsentStatus
from shared.iris_memory.use_cases.manage_consent import ConsentManager

logger = logging.getLogger(__name__)


class ClassifyActivity:
    """Arbitre une fenêtre ambiguë, gatée par consentement, résiliente aux pannes IA."""

    def __init__(
        self, consent_manager: ConsentManager, classifier: ActivityClassifier | None
    ) -> None:
        """Initialise le cas d'usage.

        Args:
            consent_manager: Gestionnaire de consentement (`shared/iris_memory`).
            classifier: Port d'arbitrage IA, ou `None` si aucune clé Groq
                n'est configurée — le module reste utilisable sans IA.
        """
        self._consent_manager = consent_manager
        self._classifier = classifier

    def confirm(self, context: str, *, default_if_unavailable: bool) -> bool:
        """Confirme (ou infirme) qu'une activité ambiguë est une distraction.

        Args:
            context: Contexte textuel envoyé à l'IA si le consentement est accordé.
            default_if_unavailable: Repli si l'IA ne peut pas trancher — `True`
                pour un candidat déjà positif niveau 1 (garde l'alerte),
                `False` pour un candidat purement ambigu (pas de preuve).

        Returns:
            `True` si l'IA confirme une distraction (ou en repli), `False` sinon.
        """
        if self._classifier is None:
            logger.info("Classification IA indisponible (aucune clé configurée) — repli.")
            return default_if_unavailable
        if not self._consent_manager.is_granted(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION):
            logger.info("Classification IA non consentie — repli sans appel réseau.")
            return default_if_unavailable
        verdict = self._classifier.is_distracting(context)
        if verdict is None:
            logger.warning("Classification IA indisponible (erreur/timeout) — repli.")
            return default_if_unavailable
        return verdict

    def is_consent_granted(self) -> bool:
        """Indique si l'utilisateur autorise l'envoi de données à l'IA (niveau 2)."""
        return self._consent_manager.is_granted(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION)

    def consent_status(self) -> ConsentStatus:
        """État du consentement IA — accordé, refusé, ou jamais demandé."""
        return self._consent_manager.status(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION)

    def set_consent(self, *, granted: bool) -> None:
        """Accorde ou révoque le consentement de classification IA.

        Args:
            granted: `True` pour accorder, `False` pour révoquer.
        """
        self._consent_manager.set_consent(
            ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION, granted=granted
        )
