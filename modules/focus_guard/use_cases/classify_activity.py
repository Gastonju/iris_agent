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

    def confirm_verdict(self, context: str) -> bool | None:
        """Tranche une activité ambiguë, sans repli : `None` si aucun vrai verdict.

        Contrairement à `confirm()`, ne masque jamais l'indisponibilité
        derrière une valeur par défaut — nécessaire pour que l'appelant
        sache s'il peut compter ce temps comme confirmé (distraction ou
        productif) ou doit l'ignorer (`FocusGuard._flush_classified_window_time`) :
        un repli "pas de preuve" ne doit jamais être compté comme un verdict réel.

        Args:
            context: Contexte textuel envoyé à l'IA si le consentement est accordé.

        Returns:
            `True`/`False` si l'IA (ou l'absence d'IA) a pu trancher, `None` si
            indisponible (pas de classifieur, consentement refusé, ou erreur IA).
        """
        if self._classifier is None:
            logger.info("Classification IA indisponible (aucune clé configurée) — repli.")
            return None
        if not self._consent_manager.is_granted(ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION):
            logger.info("Classification IA non consentie — repli sans appel réseau.")
            return None
        verdict = self._classifier.is_distracting(context)
        if verdict is None:
            logger.warning("Classification IA indisponible (erreur/timeout) — repli.")
            return None
        # Sans ce log, un verdict NON (légitime) est indiscernable d'un mute
        # (`FocusGuard.snooze_alerts_for`) ou d'un autre repli silencieux —
        # aucune trace ne permettait de savoir pourquoi une alerte attendue
        # n'arrivait pas (retour de Gaston, 2026-12-15 : vidéo clairement
        # distrayante sans popup, cause indiscernable du log existant).
        logger.info("Verdict IA (niveau 2) : %s.", "distraction" if verdict else "légitime")
        return verdict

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
        verdict = self.confirm_verdict(context)
        return default_if_unavailable if verdict is None else verdict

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
