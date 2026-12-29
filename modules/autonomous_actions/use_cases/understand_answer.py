"""Vérifie, champ par champ, la réponse de l'IA. Rien de ce qu'elle dit n'est cru.

Un champ impossible devient vide : la fiche le demande alors, et quand elle s'en passe,
`Reading.is_partial` le dit. Un champ que l'IA oublie ne fait rien perdre : un brouillon ne change
que là où elle a écrit autre chose.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from functools import partial
from typing import Any

from modules.autonomous_actions.use_cases.ports import Reading
from modules.autonomous_actions.use_cases.understand import (
    EVENT_TYPE,
    MAX_CARDS,
    MESSAGE_TYPE,
    card_type,
    draft_row,
    hidden_words,
)
from modules.autonomous_actions.use_cases.understand_private import (
    addresses_in,
    email_said,
    is_address_lost,
    only_given,
    phone_said,
    show,
    texts_of,
)
from shared.action_texts import length_text
from shared.actions import (
    BOOKING_WAYS,
    DEFAULT_EVENT_MIN,
    MAX_DAYS_AHEAD,
    MAX_PEOPLE,
    MAX_SHORT_CHARS,
    MAX_TEXT_CHARS,
    MESSAGE_WAYS,
    Action,
    Booking,
    BookingKind,
    Field,
    Message,
    NewEvent,
    NewTask,
    Way,
    missing_fields,
)
from shared.ask_ai import AiError, AiProblem
from shared.clean_text import one_line, several_lines
from shared.plain_text import plain
from shared.task_kind import TaskKind

logger = logging.getLogger(__name__)

_DAY_MIN = 24 * 60
_BOOKINGS = {kind.value: kind for kind in BookingKind}
_TASKS = {kind.value: kind for kind in TaskKind}
_KINDS = frozenset({*_BOOKINGS, *_TASKS, MESSAGE_TYPE, EVENT_TYPE})
# Mots que l'IA met parfois à la place de ceux de la consigne, sans accents ni majuscules.
_OTHER_WORDS = {
    **dict.fromkeys(("restaurant", "resto"), BookingKind.TABLE.value),
    **dict.fromkeys(("film", "movie"), BookingKind.CINEMA.value),
    **dict.fromkeys(("reservation", "booking"), BookingKind.OTHER.value),
    **dict.fromkeys(("sms", "mail", "email", "e-mail", "whatsapp"), MESSAGE_TYPE),
    **dict.fromkeys(("rdv", "rendez-vous", "evenement", "appointment"), EVENT_TYPE),
    "tache": TaskKind.TASK.value,
    "devoir": TaskKind.HOMEWORK.value,
    "examen": TaskKind.EXAM.value,
}
# Une table n'a pas d'autre nom que son restaurant : ces mots-là ne sont pas un souhait.
_NOT_A_WISH = frozenset({"table", "une table", "a table", "restaurant", "resto"})
# « 20:30 », « 20:30:00 », « 20 h 30 », « 20h », « 8:30 pm », « 8 p.m. ». Pas « 20 » tout seul.
_TIME = re.compile(r"([0-9]{1,2})(?: ?[:h] ?([0-9]{2})(?::[0-9]{2})?| ?h)?(?: ?([ap])\.?m\.?)?")
_NOON = 12
# L'heure d'un devoir ou d'un examen, à la fin de son titre.
_TITLE_HOUR = re.compile(r" \([0-9]{2}:[0-9]{2}\)$")
_TITLE_HOUR_CHARS = 8
# Signes que l'IA préfère et qu'un clavier ne tape pas : ils trahiraient le message d'une machine.
_TYPED_SIGNS = str.maketrans({"\u2011": "-", "\u2019": "'"})
# Ce que l'IA écrit pour effacer un champ (voir la consigne).
_ERASED = ("-", "–", "—")


def read_answer(
    answer: dict[str, Any], request: str, drafts: Sequence[Action], today: date
) -> Reading:
    """Dit ce que la demande change aux fiches.

    Args:
        answer: Réponse de l'IA, de n'importe quelle forme.
        request: La demande entière de la personne.
        drafts: Les brouillons envoyés avec, dans le même ordre, `MAX_CARDS` au plus.
        today: Le jour de la demande.

    Returns:
        Une place par brouillon, puis les fiches nouvelles : `MAX_CARDS` changements au plus.

    Raises:
        AiError: Rien n'est lisible.
    """
    cards, dropped = answer.get("cards"), _places(answer.get("dropped"), drafts)
    if not isinstance(cards, list):
        raise AiError(AiProblem.FAILED)
    rows = [row for row in cards if isinstance(row, dict) and _type_of(row) in _KINDS]
    is_partial = len(rows) < len(cards)
    if is_partial:
        logger.warning("Fiches de l'IA illisibles : %d sur %d.", len(cards) - len(rows), len(cards))
        if not rows and not dropped:
            raise AiError(AiProblem.FAILED)

    words = hidden_words(drafts)
    written = "\n".join((request, *texts_of(drafts)))
    read = partial(
        _card,
        request=request,
        words=words,
        written=several_lines(written, len(written)),
        today=today,
    )
    returned: dict[int, Action | None] = {}
    added: list[Action] = []
    for row in rows:
        place = _place(row.get("draft"), drafts)
        if place is None or place in returned:
            added.append(card := read(row))
        elif _type_of(row) == card_type(drafts[place]):
            sent = draft_row(drafts[place], words)
            returned[place] = card = _corrected(drafts[place], row, sent, read)
        else:
            # « Finalement, un ciné » : le restaurant d'avant n'a plus rien à y faire. Il est
            # retiré, et non remplacé : si l'IA s'est trompée de numéro, il pourra revenir.
            returned[place] = None
            if isinstance(drafts[place], NewTask) and _type_of(row) == EVENT_TYPE:
                # « Plutôt à 18 h » : la même chose à faire, qui a maintenant une heure.
                row = {**draft_row(drafts[place], words), **_said(row)}
            added.append(card := read(row))
        is_partial |= _loses_something(_said(row), card, today)
    # Rendu et annulé à la fois : dans le doute, il reste.
    kept = tuple(
        returned.get(place, None if place in dropped else draft)
        for place, draft in enumerate(drafts)
    )
    bookings = [card for card in (*kept, *added) if isinstance(card, Booking)]
    added = [card for card in added if not _is_noted_by_itself(card, bookings)]
    room = MAX_CARDS - sum(kept[place] not in (None, drafts[place]) for place in returned)
    is_partial |= len(added) > room
    cards = [card for card in (*drafts, *kept, *added[:room]) if card is not None]
    is_lost = is_address_lost(request, (row.get("email") for row in rows), cards)
    return Reading(kept, tuple(added[:room]), is_partial or is_lost, is_lost)


def _place(number: object, drafts: Sequence[Action]) -> int | None:
    """Place du brouillon qui porte ce numéro, `None` s'il n'y en a pas."""
    # `type` et non `isinstance` : vrai et faux sont aussi des entiers.
    return number - 1 if type(number) is int and 1 <= number <= len(drafts) else None


def _places(numbers: object, drafts: Sequence[Action]) -> set[int]:
    found = [_place(number, drafts) for number in numbers] if isinstance(numbers, list) else []
    return {place for place in found if place is not None}


def _is_noted_by_itself(card: Action, bookings: Iterable[Booking]) -> bool:
    """Cet évènement est une réservation, qu'Iris met déjà dans l'agenda une fois faite."""
    if not isinstance(card, NewEvent) or card.time is None:
        return False
    noted = plain(f"{card.title} {card.place}")
    return any(
        (booking.day, booking.time) == (card.day, card.time)
        and any(name and plain(name) in noted for name in (booking.place, booking.what))
        for booking in bookings
    )


def _loses_something(said: Mapping[str, Any], card: Action, today: date) -> bool:
    """L'IA a écrit quelque chose qui ne se lit pas, et que la fiche ne redemandera pas.

    Args:
        said: Ce que l'IA a écrit (voir `_said`).
        card: Ce qu'Iris en a fait.
        today: Le jour de la demande.
    """
    minutes = said.get("minutes")
    if isinstance(card, NewEvent) and type(minutes) is int and minutes > _DAY_MIN:
        # « Du 9 au 16 » : l'évènement n'occupe que le premier jour.
        return True
    if isinstance(card, NewTask) and not card.title:
        # Iris redemande le titre, mais lui seul aurait dit l'heure et le lieu (voir `_card`).
        if any(_word(said.get(name)) not in ("", *_ERASED) for name in ("time", "place", "city")):
            return True
    read: dict[Field, object] = {}
    if isinstance(card, Message):
        read[Field.WAY] = _way(said.get("way"), MESSAGE_WAYS)
    else:
        read[Field.DAY], read[Field.TIME] = _day(said.get("day"), today), _hour(said.get("time"))
    if isinstance(card, Booking):
        read[Field.WAY] = _way(said.get("way"), BOOKING_WAYS)
        read[Field.PEOPLE] = _people(said.get("people"))
    lost = {
        field
        for field, value in read.items()
        if value is None and field in said and _word(said[field]) not in _ERASED
    }
    return not lost <= set(missing_fields(card, datetime.combine(today, time.min)))


def _corrected(
    draft: Action,
    row: Mapping[str, Any],
    sent: Mapping[str, object],
    read: Callable[[Mapping[str, Any]], Action],
) -> Action:
    """Le brouillon, changé là où l'IA a écrit autre chose. Le même objet si rien n'a changé.

    Args:
        draft: Le brouillon de la personne.
        row: Ce que l'IA en a fait, sans changer sa sorte.
        sent: Ce qu'elle en avait reçu.
        read: Vérifie une fiche écrite dans sa forme.
    """
    left, card = read(sent), read({**sent, **_said(row)})
    changed = {name: value for name, value in vars(card).items() if value != vars(left)[name]}
    if any(old and old != new for old, new in zip(_reached(left), _reached(card), strict=True)):
        # Un autre destinataire, ou un autre lieu, n'a pas le même numéro.
        changed = {"phone": "", "email": "", **changed}
    phone, email = changed.get("phone", ""), changed.get("email", "")
    if isinstance(draft, Booking) and (phone or email):
        # Resté en ligne, il n'apparaîtrait nulle part sur la fiche.
        changed.setdefault("way", _usual_way(phone, email))
    corrected = replace(draft, **changed)
    return draft if corrected == draft else corrected


def _said(row: Mapping[str, Any]) -> dict[str, Any]:
    """Ce que l'IA a écrit. Une case vide, ou zéro, est un oubli."""
    return {
        name: value
        for name, value in row.items()
        if one_line(value, MAX_SHORT_CHARS) or (type(value) is int and value != 0)
    }


def _reached(card: Action) -> tuple[str, ...]:
    """Qui répond au numéro et à l'adresse de cette fiche."""
    if isinstance(card, Message):
        return (card.recipient.casefold(),)
    return (card.place.casefold(), card.city.casefold()) if isinstance(card, Booking) else ()


def _card(
    row: Mapping[str, Any],
    *,
    request: str,
    words: tuple[str, ...],
    written: str,
    today: date,
) -> Action:
    """Une fiche d'une sorte connue. Numéro et adresse : ceux de la demande, sinon rien."""
    kind = _type_of(row)
    text = partial(_text, words=words, written=written)
    what, place, city = (
        one_line(text(row.get(name)), MAX_SHORT_CHARS) for name in ("what", "place", "city")
    )
    day, at = _moment(row, today)
    phone, email = phone_said(row.get("phone"), request), email_said(row.get("email"), request)
    # Ce que l'IA range dans une case que la fiche n'a pas va dans une autre.
    if kind in _TASKS:
        length = _length(row.get("minutes"))
        title = what and _joined(what, place, city, phone, email, length)
        return NewTask(_with_hour(title, at), _TASKS[kind], day)
    if kind == EVENT_TYPE:
        title, where = what and _joined(what, phone, email), _joined(place, city)
        return NewEvent(title, where, day, at, _minutes(row.get("minutes")))
    if kind == MESSAGE_TYPE:
        return Message(
            recipient=one_line(text(row.get("recipient")), MAX_SHORT_CHARS),
            text=text(row.get("text")),
            subject=one_line(text(row.get("subject")), MAX_SHORT_CHARS),
            way=_way(row.get("way"), MESSAGE_WAYS),
            phone=phone,
            email=email,
        )
    booked = _BOOKINGS[kind]
    if booked is BookingKind.TABLE and plain(what) in (*_NOT_A_WISH, plain(place)):
        what = ""
    if booked is BookingKind.OTHER and what:
        what = _joined(what, _length(row.get("minutes")))
    return Booking(
        booked,
        what=what,
        place=place,
        city=city,
        day=day,
        time=at,
        people=_people(row.get("people")),
        way=_way(row.get("way"), BOOKING_WAYS) or _usual_way(phone, email),
        phone=phone,
        email=email,
    )


def _type_of(row: Mapping[str, Any]) -> str:
    """Sorte d'une fiche, dans les mots de la consigne si elle en a une."""
    word = plain(_word(row.get("type")))
    kind = _OTHER_WORDS.get(word, word)
    # Une tâche n'a pas d'heure : ce qu'il faut faire à 18 h est un rendez-vous.
    is_timed = kind == TaskKind.TASK and _hour(row.get("time")) is not None
    return EVENT_TYPE if is_timed else kind


def _word(value: object) -> str:
    return one_line(value, MAX_SHORT_CHARS).lower()


def _text(value: object, *, words: tuple[str, ...], written: str) -> str:
    """Texte de l'IA, avec les signes d'un clavier et les numéros qui lui étaient cachés.

    Les liens, adresses et numéros qu'elle ajoute n'y restent pas.
    """
    text = value.translate(_TYPED_SIGNS) if isinstance(value, str) else ""
    if text.strip() in _ERASED:
        return ""
    # Nettoyé avant : un signe invisible au milieu d'un lien le ferait passer.
    text = several_lines(show(text, words), MAX_TEXT_CHARS)
    return several_lines(only_given(text, written), MAX_TEXT_CHARS)


def _joined(text: str, *others: str) -> str:
    """Le texte, puis ce qu'il ne dit pas déjà. Jamais coupé : un numéro en serait un autre."""
    for other in others:
        address = addresses_in([other])
        is_there = address <= addresses_in([text]) if address else plain(other) in plain(text)
        longer = f"{text}, {other}" if text else other
        if not is_there and len(longer) <= MAX_SHORT_CHARS:
            text = longer
    return text


def _with_hour(title: str, at: time | None) -> str:
    """Titre d'un devoir ou d'un examen : « À faire » ne garde que son jour."""
    if not title or at is None:
        return title
    title = _TITLE_HOUR.sub("", title)[: MAX_SHORT_CHARS - _TITLE_HOUR_CHARS].rstrip()
    return f"{title} ({at:%H:%M})"


def _moment(row: Mapping[str, Any], today: date) -> tuple[date | None, time | None]:
    """Jour et heure. « 24:00 » est le début du lendemain."""
    day, minutes = _day(row.get("day"), today), _hour(row.get("time"))
    if minutes is None:
        return day, None
    if day is not None and minutes == _DAY_MIN:
        day = _day((day + timedelta(days=1)).isoformat(), today)
    hours, minutes = divmod(minutes % _DAY_MIN, 60)
    return day, time(hours, minutes)


def _day(value: object, today: date) -> date | None:
    try:
        day = date.fromisoformat(one_line(value, MAX_SHORT_CHARS))
    except ValueError:
        return None
    return day if today <= day <= today + timedelta(MAX_DAYS_AHEAD) else None


def _hour(value: object) -> int | None:
    """Une heure écrite, en minutes depuis minuit."""
    found = _TIME.fullmatch(_word(value))
    if found is None or found[0].isdecimal():
        return None
    hours, minutes, half = int(found[1]), int(found[2] or 0), found[3]
    if half is not None:
        if not 1 <= hours <= _NOON:
            return None
        hours = hours % _NOON + (_NOON if half == "p" else 0)
    is_hour = minutes < 60 and hours * 60 + minutes <= _DAY_MIN
    return hours * 60 + minutes if is_hour else None


def _people(value: object) -> int | None:
    return value if type(value) is int and 1 <= value <= MAX_PEOPLE else None


def _minutes(value: object) -> int:
    return min(value, _DAY_MIN) if type(value) is int and value > 0 else DEFAULT_EVENT_MIN


def _length(minutes: object) -> str:
    """Durée dite par la personne, en toutes lettres. Vide sinon."""
    if type(minutes) is int and 0 < minutes <= _DAY_MIN:
        return length_text(minutes)
    return ""


def _usual_way(phone: str, email: str) -> Way:
    """Comment réserver, si la personne ne le dit pas : son numéro ou son adresse sert à ça."""
    return Way.PHONE if phone else Way.EMAIL if email else Way.ONLINE


def _way(value: object, allowed: Collection[Way]) -> Way | None:
    word = _word(value)
    return next((way for way in allowed if way.value == word), None)
