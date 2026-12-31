"""Agendas et comptes en ligne, partagés par le module Planner et la fenêtre d'Iris."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, StrEnum, auto

# Un titre ou un nom reçu d'ailleurs n'a pas de limite.
MAX_TITLE_CHARS = 200
MAX_NAME_CHARS = 80


# `EventKey.account` d'un évènement importé d'un fichier : il n'existe que dans Iris.
FILE_ACCOUNT = "file"

# Agenda des évènements ajoutés sans compte en ligne. Écrit dans la base : ne pas le changer.
# À traduire avec `tr()`.
OWN_AGENDA = "Ajoutés par Iris"


@dataclass(frozen=True)
class EventKey:
    """Où retrouver un évènement que l'utilisateur peut changer.

    `account` est la place du compte (`Account.key`), connue une fois l'évènement rangé. Dans un
    fichier importé, `calendar_id` est le nom de l'agenda, et les évènements n'ont pas de numéro.
    """

    calendar_id: str = field(repr=False)
    event_id: str = field(repr=False)
    account: str = ""


class EventProblem(StrEnum):
    """Pourquoi un évènement en ligne n'a pas été changé."""

    GONE = "gone"
    FAILED = "failed"


@dataclass(frozen=True)
class Event:
    """Un moment d'un agenda, à l'heure de l'ordinateur.

    Une journée entière va de minuit au minuit suivant. `key` manque quand Iris ne doit pas le
    changer, comme dans un agenda en lecture seule. `tells_guests` : l'utilisateur l'organise, et
    ses invités reçoivent un mail à chaque changement.
    """

    title: str = field(repr=False)
    place: str = field(repr=False)
    starts: datetime
    ends: datetime
    is_all_day: bool
    key: EventKey | None = None
    tells_guests: bool = False

    @property
    def span(self) -> tuple[datetime, datetime, bool]:
        """Quand il a lieu."""
        return self.starts, self.ends, self.is_all_day


class Saved(Enum):
    """Où un nouvel évènement a été enregistré."""

    # Dans le compte connecté, ou dans Iris si aucun compte n'est connecté.
    EVERYWHERE = auto()
    # Un compte est connecté, mais n'a pas répondu : l'évènement n'est que dans Iris.
    ONLY_HERE = auto()
    NOWHERE = auto()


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
