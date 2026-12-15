"""Entité du journal d'événements Focus Guard (un événement = une ligne horodatée).

Distinct de `activity_summary.py` : celui-ci agrège des durées, celui-ci
journalise des faits ponctuels (une alerte envoyée, un verdict IA rendu) —
deux responsabilités, deux fichiers.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class EventKind(StrEnum):
    """Nature d'un événement journalisé."""

    ALERT_SENT = "alert_sent"
    AI_CONFIRMED_DISTRACTING = "ai_confirmed_distracting"
    AI_CONFIRMED_PRODUCTIVE = "ai_confirmed_productive"


@dataclass(frozen=True)
class EventLogEntry:
    """Un événement ponctuel du journal, pour une application donnée."""

    moment: datetime
    kind: EventKind
    label: str
