"""Vérifie, champ par champ, les fiches rendues par l'IA. Rien de ce qu'elle dit n'est cru.

Un champ impossible devient vide : Iris le demande alors à la personne.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Collection, Sequence
from dataclasses import replace
from datetime import date, time, timedelta
from typing import Any

from modules.autonomous_actions.use_cases.understand import (
    EVENT_TYPE,
    MAX_CARDS,
    MESSAGE_TYPE,
    card_type,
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
_TIME = re.compile(r"([0-9]{1,2})[:h]([0-9]{2})?")
_WEB_ADDRESS = re.compile(r"(?:https?:/|www\.)\S*[\w/]", re.IGNORECASE)
# Signes que l'IA préfère et qu'un clavier ne tape pas : ils trahiraient le message d'une machine.
_TYPED_SIGNS = str.maketrans({"\u2011": "-", "\u2019": "'"})


def read_cards(
    answer: dict[str, Any], request: str, drafts: Sequence[Action], today: date
) -> tuple[Action, ...]:
    """Transforme la réponse de l'IA en fiches.

    Args:
        answer: Sa réponse, de n'importe quelle forme.
        request: La demande entière de la personne.
        drafts: Les brouillons envoyés avec, dans le même ordre.
        today: Le jour de la demande.

    Returns:
        `MAX_CARDS` fiches au plus. Vide si l'IA n'a rien trouvé à préparer.

    Raises:
        AiError: Rien n'est lisible.
    """
    rows = answer.get("cards")
    if not isinstance(rows, list):
        raise AiError(AiProblem.FAILED)
    words = private_words(drafts)
    links = _links_in(request, drafts)
    cards: list[Action] = []
    for row in rows:
        card = _card(row, words, links, today) if isinstance(row, dict) else None
        if card is not None:
            cards.append(_with_reach(card, row, request, drafts))
    if len(cards) < len(rows):
        logger.warning("Fiches de l'IA illisibles : %d sur %d.", len(rows) - len(cards), len(rows))
        if not cards:
            raise AiError(AiProblem.FAILED)
    return tuple(cards[:MAX_CARDS])


def _card(
    row: dict[str, Any], words: tuple[str, ...], links: Collection[str], today: date
) -> Action | None:
    """La fiche, sans numéro ni adresse. `None` si sa sorte est inconnue."""
    kind = _word(row.get("type"))
    what, place, city = (_line(row.get(name), words) for name in ("what", "place", "city"))
    day, at = _day(row.get("day"), today), _time(row.get("time"))
    if kind in _BOOKINGS:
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
        )
    if kind in _TASKS:
        return NewTask(what, _TASKS[kind], day)
    if kind == EVENT_TYPE:
        return NewEvent(what, place, day, at, _minutes(row.get("minutes")))
    if kind == MESSAGE_TYPE:
        return Message(
            recipient=_line(row.get("recipient"), words),
            text=_message(row.get("text"), words, links),
            subject=_line(row.get("subject"), words),
            way=_way(row.get("way"), MESSAGE_WAYS),
        )
    return None


def _with_reach(
    card: Action, row: dict[str, Any], request: str, drafts: Sequence[Action]
) -> Action:
    """Ajoute le numéro et l'adresse : ceux de la demande, sinon ceux du brouillon corrigé."""
    if not isinstance(card, Booking | Message):
        return card
    phone, email = phone_said(row.get("phone"), request), email_said(row.get("email"), request)
    number = row.get("draft")
    if type(number) is int and 1 <= number <= len(drafts):
        draft = drafts[number - 1]
        # Un autre destinataire, ou un autre lieu, n'a pas le même numéro.
        if isinstance(draft, Booking | Message) and _reached(draft) == _reached(card):
            phone, email = phone or draft.phone, email or draft.email
    return replace(card, phone=phone, email=email)


def _reached(card: Booking | Message) -> tuple[str, ...]:
    """Qui répond à ce numéro, écrit comme `_line` rend un texte."""
    names = (card.recipient,) if isinstance(card, Message) else (card.place, card.city)
    return (card_type(card), *(_line(name, ()).casefold() for name in names))


def _word(value: object) -> str:
    return one_line(value).lower()


def _line(value: object, words: tuple[str, ...]) -> str:
    if not isinstance(value, str):
        return ""
    return one_line(_WEB_ADDRESS.sub("", show(value.translate(_TYPED_SIGNS), words)))


def _message(value: object, words: tuple[str, ...], links: Collection[str]) -> str:
    """Texte d'un message. Une adresse web n'y reste que si elle vient de la personne."""
    if not isinstance(value, str):
        return ""
    text = show(value.translate(_TYPED_SIGNS), words)
    kept = _WEB_ADDRESS.sub(lambda link: link[0] if link[0] in links else "", text)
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
    # `type` et non `isinstance` : vrai et faux sont aussi des entiers.
    return value if type(value) is int and 1 <= value <= MAX_PEOPLE else None


def _minutes(value: object) -> int:
    return min(value, _LONGEST_EVENT_MIN) if type(value) is int and value > 0 else DEFAULT_EVENT_MIN


def _way(value: object, allowed: Collection[Way]) -> Way | None:
    word = _word(value)
    return next((way for way in allowed if way.value == word), None)
