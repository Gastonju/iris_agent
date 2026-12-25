"""Agenda importé, partagé par le module Planner et la fenêtre d'Iris."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Event:
    """Un moment d'un agenda, à l'heure de l'ordinateur.

    Une journée entière va de minuit au minuit suivant.
    """

    title: str = field(repr=False)
    place: str = field(repr=False)
    starts: datetime
    ends: datetime
    is_all_day: bool


@dataclass(frozen=True)
class Agenda:
    """Un agenda et ses évènements. Son nom peut être une adresse e-mail."""

    name: str = field(repr=False)
    events: tuple[Event, ...] = field(repr=False)
