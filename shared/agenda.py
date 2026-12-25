"""Agendas et comptes en ligne, partagés par le module Planner et la fenêtre d'Iris."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

# Un titre ou un nom reçu d'ailleurs n'a pas de limite.
MAX_TITLE_CHARS = 200
MAX_NAME_CHARS = 80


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


class AccountStatus(StrEnum):
    """Où en est un compte en ligne."""

    SIGNED_OUT = "signed_out"
    # Déconnecté aussi, après un essai : l'utilisateur doit savoir pourquoi.
    REFUSED = "refused"
    INCOMPLETE = "incomplete"
    FAILED = "failed"
    DUPLICATE = "duplicate"
    EXPIRED = "expired"
    SIGNING_IN = "signing_in"
    READY = "ready"
    LATE = "late"


@dataclass(frozen=True)
class Account:
    """Une place pour un compte Google ou Outlook, connectée ou non.

    `name` est le service : plusieurs comptes peuvent avoir le même.
    """

    key: str
    name: str
    status: AccountStatus
    owner: str = field(default="", repr=False)
    synced_at: datetime | None = None

    @property
    def is_connected(self) -> bool:
        """Ses agendas sont dans Iris."""
        return self.status in (AccountStatus.READY, AccountStatus.LATE)
