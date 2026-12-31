"""Entités de consentement utilisateur.

Chaque fonctionnalité qui envoie une donnée hors de la machine (ex. titre de
fenêtre envoyé à Groq pour classification) doit être couverte par un
`ConsentFeature` dédié, refusé par défaut (voir `security.md`) sauf s'il figure
dans `ENABLED_BY_DEFAULT`. Un refus explicite l'emporte toujours.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class ConsentFeature(StrEnum):
    """Fonctionnalité nécessitant un consentement explicite de l'utilisateur."""

    CLOUD_ACTIVITY_CLASSIFICATION = "cloud_activity_classification"
    CLOUD_READING = "cloud_reading"
    CLOUD_WRITING = "cloud_writing"
    CLOUD_TUTORING = "cloud_tutoring"
    CLOUD_ACTIONS = "cloud_actions"
    # Une app reliée à Iris (Claude Desktop) lit la fiche publique des sociétés.
    LINKED_APP_COMPANIES = "linked_app_companies"
    # Elle lit aussi la répartition du portefeuille : des pourcentages, jamais un montant.
    LINKED_APP_PORTFOLIO_SHARES = "linked_app_portfolio_shares"
    # Iris demande les comptes de la personne au service qui parle à sa banque (Enable Banking).
    BANK_CONNECTION = "bank_connection"
    # Le micro reste ouvert pour entendre « Hi Iris ». Rien ne sort de la machine.
    HANDS_FREE_MICROPHONE = "hands_free_microphone"


# Actifs tant que l'utilisateur n'a rien décidé (demande de Gaston, 2026-12-22 :
# la classification IA doit fonctionner dès l'installation).
ENABLED_BY_DEFAULT: frozenset[ConsentFeature] = frozenset(
    {ConsentFeature.CLOUD_ACTIVITY_CLASSIFICATION}
)


class ConsentStatus(StrEnum):
    """Choix exprimé par l'utilisateur, distingue "rien décidé" de "refusé"."""

    GRANTED = "granted"
    DECLINED = "declined"
    UNDECIDED = "undecided"


@dataclass(frozen=True)
class ConsentRecord:
    """État d'un consentement à un instant donné."""

    feature: ConsentFeature
    granted: bool
    updated_at: datetime
