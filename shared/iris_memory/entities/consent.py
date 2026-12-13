"""Entités de consentement utilisateur.

Chaque fonctionnalité qui envoie une donnée hors de la machine (ex. titre de
fenêtre envoyé à Groq pour classification) doit être couverte par un
`ConsentFeature` dédié, refusé par défaut (opt-in strict, voir `security.md`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class ConsentFeature(str, Enum):
    """Fonctionnalité nécessitant un consentement explicite de l'utilisateur."""

    CLOUD_ACTIVITY_CLASSIFICATION = "cloud_activity_classification"


class ConsentStatus(str, Enum):
    """État d'un consentement, distingue "jamais demandé" de "refusé".

    Permet d'afficher une incitation une seule fois (`UNDECIDED`), sans
    jamais re-solliciter un utilisateur ayant explicitement refusé
    (`DECLINED`) — les deux retombent sur `False` côté `is_granted()`, mais
    doivent être traités différemment côté UI.
    """

    GRANTED = "granted"
    DECLINED = "declined"
    UNDECIDED = "undecided"


@dataclass(frozen=True)
class ConsentRecord:
    """État d'un consentement à un instant donné."""

    feature: ConsentFeature
    granted: bool
    updated_at: datetime
