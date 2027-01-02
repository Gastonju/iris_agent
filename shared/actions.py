"""Ce qu'Iris prépare à la demande : réserver, écrire, noter une date ou une tâche.

Types partagés par le module Autonomous Actions et la fenêtre d'Iris. Rien ici n'agit : une action
n'est qu'une fiche, montrée en entier à la personne avant qu'elle la confirme.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import TypeGuard

from shared.email_address import is_email
from shared.phone_number import is_international, to_dial
from shared.task_kind import TaskKind

MAX_SHORT_CHARS = 120
MAX_TEXT_CHARS = 2_000
MAX_REQUEST_CHARS = 600
MAX_PEOPLE = 50
# Un carnet de téléphone entier, par compte. À 5 000, l'écrire prend 30 ms et le lire 0,2 s.
MAX_CONTACTS = 5_000
DEFAULT_EVENT_MIN = 60
# Iris relit deux ans d'un compte en ligne : un évènement plus lointain disparaîtrait de son
# calendrier à la lecture suivante.
MAX_DAYS_AHEAD = 2 * 364


class BookingKind(StrEnum):
    """Ce qu'on réserve. Les valeurs sont enregistrées : ne pas les changer."""

    TABLE = "table"
    CINEMA = "cinema"
    OTHER = "other"


class Way(StrEnum):
    """Par où passe une réservation ou un message. C'est toujours la personne qui finit."""

    # Page de recherche ouverte dans le navigateur.
    ONLINE = "online"
    # Iris montre le numéro, et le passe d'un clic à l'appli d'appels. C'est la personne qui parle.
    PHONE = "phone"
    EMAIL = "email"
    WHATSAPP = "whatsapp"
    # Dans le presse-papiers, à coller où l'on veut.
    COPY = "copy"


BOOKING_WAYS = (Way.ONLINE, Way.PHONE, Way.EMAIL)
MESSAGE_WAYS = (Way.WHATSAPP, Way.EMAIL, Way.PHONE, Way.COPY)


class Field(StrEnum):
    """Une ligne de la fiche, pour dire laquelle manque."""

    WHAT = "what"
    DAY = "day"
    TIME = "time"
    PEOPLE = "people"
    WAY = "way"
    PHONE = "phone"
    EMAIL = "email"
    TEXT = "text"


@dataclass(frozen=True)
class Booking:
    """Une réservation à faire. Iris n'en paie aucune."""

    kind: BookingKind
    # Le film, ce qu'on réserve (« coupe de cheveux »), ou un souhait pour une table (« en
    # terrasse »).
    what: str = field(default="", repr=False)
    # Nom du restaurant, du cinéma… et sa ville. Vides : à choisir sur la page ouverte.
    place: str = field(default="", repr=False)
    city: str = field(default="", repr=False)
    day: date | None = None
    time: time | None = None
    people: int | None = None
    way: Way = Way.ONLINE
    phone: str = field(default="", repr=False)
    email: str = field(default="", repr=False)


@dataclass(frozen=True)
class Message:
    """Quelqu'un à joindre. Iris écrit le message, la personne appuie sur « Envoyer ».

    Par téléphone, c'est un appel : son texte ne sert pas. `to_say` et `language` ne servent
    qu'à lui.
    """

    recipient: str = field(default="", repr=False)
    text: str = field(default="", repr=False)
    # Pour un e-mail seulement.
    subject: str = field(default="", repr=False)
    way: Way | None = None
    phone: str = field(default="", repr=False)
    email: str = field(default="", repr=False)
    # Ce qu'Iris doit demander ou annoncer dans l'appel. Vide : la personne parle elle-même.
    to_say: str = field(default="", repr=False)
    # La langue où Iris parle dans l'appel (`fr` ou `en`). Vide : la sienne.
    language: str = ""


@dataclass(frozen=True)
class NewEvent:
    """Un évènement à ajouter à l'agenda. Sans heure : toute la journée."""

    title: str = field(default="", repr=False)
    place: str = field(default="", repr=False)
    day: date | None = None
    time: time | None = None
    minutes: int = DEFAULT_EVENT_MIN


@dataclass(frozen=True)
class NewTask:
    """Une tâche à noter dans « À faire »."""

    title: str = field(default="", repr=False)
    kind: TaskKind = TaskKind.TASK
    due: date | None = None


Action = Booking | Message | NewEvent | NewTask


def is_call(action: Action) -> bool:
    """La personne veut parler à quelqu'un, et non lui écrire. Réserver par téléphone est à part."""
    return isinstance(action, Message) and action.way is Way.PHONE


def is_led_by_iris(action: Action) -> TypeGuard[Message]:
    """Un appel où la personne a écrit quoi dire : c'est Iris qui parle, si ce PC le permet."""
    return isinstance(action, Message) and is_call(action) and bool(action.to_say.strip())


def missing_fields(action: Action, now: datetime) -> tuple[Field, ...]:
    """Ce qu'il faut encore remplir, ou corriger, avant de pouvoir confirmer.

    Une date passée compte comme manquante.

    Args:
        action: La fiche.
        now: Moment présent.
    """
    if isinstance(action, Booking):
        return _missing_in_booking(action, now)
    if isinstance(action, Message):
        if action.way is Way.PHONE:
            return () if to_dial(action.phone) else (Field.PHONE,)
        found = [] if action.text.strip() else [Field.TEXT]
        if action.way is None:
            found.append(Field.WAY)
        elif action.way is Way.WHATSAPP and action.phone and not is_international(action.phone):
            # Sans numéro, WhatsApp demande lui-même à qui écrire.
            found.append(Field.PHONE)
        elif action.way is Way.EMAIL and action.email and not is_email(action.email):
            # Le mail s'ouvrirait sans destinataire.
            found.append(Field.EMAIL)
        return tuple(found)
    if isinstance(action, NewEvent):
        found = [] if action.title.strip() else [Field.WHAT]
        return (*found, *_missing_moment(action.day, action.time, now))
    return (
        *(() if action.title.strip() else (Field.WHAT,)),
        *((Field.DAY,) if action.due is not None and action.due < now.date() else ()),
    )


def is_filled(action: Action, field: Field) -> bool:
    """Le champ dit quelque chose. S'il compte parmi les `missing_fields`, il est à corriger.

    Args:
        action: La fiche.
        field: Un champ de cette sorte de fiche.
    """
    name = field.value
    if isinstance(action, NewTask) and field is Field.DAY:
        name = "due"
    elif isinstance(action, NewEvent | NewTask) and field is Field.WHAT:
        name = "title"
    # Zéro personne est une réponse, à corriger.
    return getattr(action, name) not in (None, "")


def _missing_in_booking(booking: Booking, now: datetime) -> tuple[Field, ...]:
    found: list[Field] = []
    # Le film et la séance se choisissent souvent sur la page ouverte : elle ne les attend pas.
    is_chosen_later = booking.kind is BookingKind.CINEMA and booking.way is Way.ONLINE
    is_table = booking.kind is BookingKind.TABLE
    if not (is_chosen_later or is_table or booking.what.strip()):
        found.append(Field.WHAT)
    found += _missing_moment(booking.day, booking.time, now)
    if booking.time is None and not is_chosen_later and Field.TIME not in found:
        found.append(Field.TIME)
    if booking.people is None:
        if booking.kind is not BookingKind.OTHER:
            found.append(Field.PEOPLE)
    elif not 1 <= booking.people <= MAX_PEOPLE:
        found.append(Field.PEOPLE)
    if booking.way is Way.PHONE and not booking.phone:
        found.append(Field.PHONE)
    if booking.way is Way.EMAIL and not is_email(booking.email):
        found.append(Field.EMAIL)
    return tuple(found)


def _missing_moment(day: date | None, at: time | None, now: datetime) -> tuple[Field, ...]:
    if day is None or day < now.date():
        return (Field.DAY,)
    is_over = at is not None and datetime.combine(day, at) <= now.replace(tzinfo=None)
    return (Field.TIME,) if is_over else ()


# Durée notée dans l'agenda : la page de réservation ne la dit pas à Iris.
_BOOKING_LENGTHS = {
    BookingKind.TABLE: timedelta(hours=2),
    BookingKind.CINEMA: timedelta(hours=2, minutes=30),
    BookingKind.OTHER: timedelta(hours=1),
}


def moment_of(action: Action) -> tuple[datetime, datetime, bool] | None:
    """Début, fin, et « toute la journée ». `None` si l'action n'a pas de date.

    Une journée entière va de minuit au minuit suivant, comme dans `shared.agenda.Event`.
    """
    if isinstance(action, Message | NewTask) or action.day is None:
        return None
    if action.time is None:
        start = datetime.combine(action.day, time.min)
        return start, start + timedelta(days=1), True
    start = datetime.combine(action.day, action.time)
    length = (
        _BOOKING_LENGTHS[action.kind]
        if isinstance(action, Booking)
        else timedelta(minutes=action.minutes)
    )
    return start, start + length, False


class StepStatus(StrEnum):
    """Où en est une action."""

    # Attend la confirmation de la personne.
    DRAFT = "draft"
    # Confirmée : Iris l'ajoute à l'agenda, ou parle au téléphone.
    WORKING = "working"
    # Page ou appli ouverte : à la personne de finir, puis de le dire à Iris.
    OPENED = "opened"
    DONE = "done"


class StepProblem(StrEnum):
    """Pourquoi une action confirmée n'est pas allée au bout."""

    # Aucune appli de ce PC n'ouvre ce lien.
    NOT_OPENED = "not_opened"
    # L'agenda ou la liste des tâches n'a pas pu être écrit.
    NOT_SAVED = "not_saved"
    # Un appel où Iris parle : il n'est pas parti, ou personne n'a répondu.
    NOT_CALLED = "not_called"
    NO_ANSWER = "no_answer"
    # Aucun son n'est arrivé du téléphone : quelqu'un a peut-être répondu.
    NOTHING_HEARD = "nothing_heard"
    # L'autre a raccroché avant la fin, l'IA n'a plus répondu, ou Iris n'entend plus.
    CALL_CUT = "call_cut"
    AI_FAILED = "ai_failed"
    CALL_BROKEN = "call_broken"
    # Personne n'a été appelé : Iris n'a pas pu se préparer, ou la personne est déjà au téléphone.
    NOT_READY = "not_ready"
    ALREADY_ON_CALL = "already_on_call"


@dataclass(frozen=True)
class Step:
    """Une action, et où elle en est."""

    id: int
    action: Action = field(repr=False)
    status: StepStatus = StepStatus.DRAFT
    problem: StepProblem | None = None
    # Trop long pour un lien : le texte est dans le presse-papiers, à coller.
    is_text_copied: bool = False
    # L'évènement est dans l'agenda d'Iris, mais pas dans le compte en ligne, qui n'a pas répondu.
    is_only_on_this_pc: bool = False
    # La dernière demande vient de changer cette fiche, que la personne avait peut-être déjà relue.
    is_corrected: bool = False
    # Ce que l'autre a répondu à Iris au téléphone, en une phrase. Jamais dans l'historique.
    result: str = field(default="", repr=False)


def is_correctable(step: Step) -> bool:
    """Une demande peut encore changer cette fiche : à confirmer, ou ouverte et pas finie."""
    return step.status in (StepStatus.DRAFT, StepStatus.OPENED)


def as_agreed(opened: Booking, agreed: Booking) -> Booking:
    """Une réservation ouverte, avec ce qui a été convenu sur la page ou au téléphone.

    Rien d'autre ne change encore : le reste est déjà parti avec la demande.

    Args:
        opened: La réservation confirmée.
        agreed: Celle que la personne a sous les yeux, corrigée.
    """
    return replace(opened, what=agreed.what, place=agreed.place, day=agreed.day, time=agreed.time)


@dataclass(frozen=True)
class Contact:
    """Quelqu'un que la personne joint. Jamais envoyé à l'IA."""

    name: str = field(repr=False)
    phone: str = field(default="", repr=False)
    email: str = field(default="", repr=False)
    # Compte d'où il vient, comme « google » ou « icloud ». Vide : la personne l'a écrit elle-même.
    source: str = ""


@dataclass(frozen=True)
class PastAction:
    """Une action terminée. Le texte d'un message n'y est pas gardé."""

    done_at: datetime
    title: str = field(repr=False)
    # Quand elle a lieu, pour une réservation ou un évènement.
    starts: datetime | None = None
    is_all_day: bool = False
