"""Vérifie, champ par champ, la réponse de l'IA. Rien de ce qu'elle dit n'est cru.

Un champ impossible devient vide : Iris le demande alors à la personne. Un champ que l'IA oublie ne
fait rien perdre : tant qu'il reste de la même sorte, un brouillon ne change que là où elle a écrit
autre chose.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import replace
from datetime import date, time, timedelta
from functools import partial
from typing import Any

from modules.autonomous_actions.use_cases.ports import Reading
from modules.autonomous_actions.use_cases.understand import (
    EVENT_TYPE,
    MAX_CARDS,
    MESSAGE_TYPE,
    card_type,
    draft_row,
)
from modules.autonomous_actions.use_cases.understand_private import (
    email_said,
    phone_said,
    private_words,
    show,
)
from modules.autonomous_actions.use_cases.understand_text import one_line, several_lines
from shared.actions import (
    BOOKING_WAYS,
    DEFAULT_EVENT_MIN,
    MAX_PEOPLE,
    MAX_TEXT_CHARS,
    MESSAGE_WAYS,
    Action,
    Booking,
    BookingKind,
    Message,
    NewEvent,
    NewTask,
    Way,
)
from shared.ask_ai import AiError, AiProblem
from shared.task_kind import TaskKind

logger = logging.getLogger(__name__)

_FURTHEST = timedelta(days=2 * 365 + 1)
_LONGEST_EVENT_MIN = 24 * 60
_BOOKINGS = {kind.value: kind for kind in BookingKind}
_TASKS = {kind.value: kind for kind in TaskKind}
_KINDS = frozenset({*_BOOKINGS, *_TASKS, MESSAGE_TYPE, EVENT_TYPE})
_TIME = re.compile(r"([0-9]{1,2})[:h]([0-9]{2})?")
_WEB_ADDRESS = re.compile(r"(?:https?:/|www\.)\S*[\w/]", re.IGNORECASE)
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
    rows = [row for row in cards if isinstance(row, dict) and _word(row.get("type")) in _KINDS]
    if len(rows) < len(cards):
        logger.warning("Fiches de l'IA illisibles : %d sur %d.", len(cards) - len(rows), len(cards))
        if not rows and not dropped:
            raise AiError(AiProblem.FAILED)

    words = private_words(drafts)
    read = partial(
        _card, request=request, words=words, links=_links_in(request, drafts), today=today
    )
    returned: dict[int, Action] = {}
    added: list[Action] = []
    for row in rows:
        place = _place(row.get("draft"), drafts)
        if place is None or place in returned:
            added.append(read(row))
        else:
            returned[place] = _corrected(drafts[place], row, words, read)
    changes = sum(card is not drafts[place] for place, card in returned.items())
    return Reading(
        # Rendu et annulé à la fois : dans le doute, il reste.
        tuple(
            returned.get(place, None if place in dropped else draft)
            for place, draft in enumerate(drafts)
        ),
        tuple(added[: MAX_CARDS - changes]),
    )


def _place(number: object, drafts: Sequence[Action]) -> int | None:
    """Place du brouillon qui porte ce numéro, `None` s'il n'y en a pas."""
    # `type` et non `isinstance` : vrai et faux sont aussi des entiers.
    return number - 1 if type(number) is int and 1 <= number <= len(drafts) else None


def _places(numbers: object, drafts: Sequence[Action]) -> set[int]:
    found = [_place(number, drafts) for number in numbers] if isinstance(numbers, list) else []
    return {place for place in found if place is not None}


def _corrected(
    draft: Action,
    row: Mapping[str, Any],
    words: tuple[str, ...],
    read: Callable[[Mapping[str, Any]], Action],
) -> Action:
    """Le brouillon, changé là où l'IA a écrit autre chose. Le même objet si rien n'a changé.

    Args:
        draft: Le brouillon de la personne.
        row: Ce que l'IA en a fait.
        words: Numéros et adresses cachés à l'IA.
        read: Vérifie une fiche écrite dans sa forme.
    """
    if _word(row.get("type")) != card_type(draft):
        # « Finalement, un ciné » : le restaurant d'avant n'a plus rien à y faire.
        return read(row)
    sent = draft_row(draft, words)
    said = {name: value for name, value in row.items() if _is_said(value)}
    left, card = read(sent), read({**sent, **said})
    changed = {name: value for name, value in vars(card).items() if value != vars(left)[name]}
    if _reached(card) != _reached(left):
        # Un autre destinataire, ou un autre lieu, n'a pas le même numéro.
        changed = {"phone": "", "email": "", **changed}
    corrected = replace(draft, **changed)
    return draft if corrected == draft else corrected


def _is_said(value: object) -> bool:
    return bool(one_line(value)) or (type(value) is int and value != 0)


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
    links: Collection[str],
    today: date,
) -> Action:
    """Une fiche d'une sorte connue. Numéro et adresse : ceux de la demande, sinon rien."""
    kind = _word(row.get("type"))
    what, place, city = (_line(row.get(name), words) for name in ("what", "place", "city"))
    day, at = _day(row.get("day"), today), _time(row.get("time"))
    if kind in _TASKS:
        return NewTask(what, _TASKS[kind], day)
    if kind == EVENT_TYPE:
        return NewEvent(what, place, day, at, _minutes(row.get("minutes")))
    phone, email = phone_said(row.get("phone"), request), email_said(row.get("email"), request)
    if kind == MESSAGE_TYPE:
        return Message(
            recipient=_line(row.get("recipient"), words),
            text=_message(row.get("text"), words, links),
            subject=_line(row.get("subject"), words),
            way=_way(row.get("way"), MESSAGE_WAYS),
            phone=phone,
            email=email,
        )
    booked = _BOOKINGS[kind]
    return Booking(
        booked,
        what="" if booked is BookingKind.TABLE else what,
        place=place,
        city=city,
        day=day,
        time=at,
        people=_people(row.get("people")),
        way=_way(row.get("way"), BOOKING_WAYS) or Way.ONLINE,
        phone=phone,
        email=email,
    )


def _word(value: object) -> str:
    return one_line(value).lower()


def _typed(value: object, words: tuple[str, ...]) -> str:
    """Texte de l'IA, avec les signes d'un clavier et les numéros qui lui étaient cachés."""
    text = value.translate(_TYPED_SIGNS) if isinstance(value, str) else ""
    return "" if text.strip() in _ERASED else show(text, words)


def _line(value: object, words: tuple[str, ...]) -> str:
    return one_line(_WEB_ADDRESS.sub("", _typed(value, words)))


def _message(value: object, words: tuple[str, ...], links: Collection[str]) -> str:
    """Texte d'un message. Une adresse web n'y reste que si elle vient de la personne."""
    kept = _WEB_ADDRESS.sub(lambda link: link[0] if link[0] in links else "", _typed(value, words))
    return several_lines(kept, MAX_TEXT_CHARS)


def _links_in(request: str, drafts: Sequence[Action]) -> frozenset[str]:
    texts = [request, *(draft.text for draft in drafts if isinstance(draft, Message))]
    return frozenset(link for text in texts for link in _WEB_ADDRESS.findall(text))


def _day(value: object, today: date) -> date | None:
    try:
        day = date.fromisoformat(one_line(value))
    except ValueError:
        return None
    return day if today <= day <= today + _FURTHEST else None


def _time(value: object) -> time | None:
    found = _TIME.fullmatch(_word(value))
    if found is None:
        return None
    try:
        return time(int(found[1]), int(found[2] or 0))
    except ValueError:
        return None


def _people(value: object) -> int | None:
    return value if type(value) is int and 1 <= value <= MAX_PEOPLE else None


def _minutes(value: object) -> int:
    return min(value, _LONGEST_EVENT_MIN) if type(value) is int and value > 0 else DEFAULT_EVENT_MIN


def _way(value: object, allowed: Collection[Way]) -> Way | None:
    word = _word(value)
    return next((way for way in allowed if way.value == word), None)
