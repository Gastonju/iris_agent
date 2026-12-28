"""Fiches d'Autonomous Actions : ce qui manque, quand elles ont lieu, ce qu'Iris en écrit."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime, time

import pytest

from shared import action_texts
from shared.action_texts import (
    FIELD_NAMES,
    booking_request,
    booking_subject,
    question_about,
    summary_of,
    title_of,
)
from shared.actions import (
    Action,
    Booking,
    BookingKind,
    Field,
    Message,
    NewEvent,
    NewTask,
    Way,
    missing_fields,
    moment_of,
)
from shared.i18n import translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.phone_number import is_international, tidy_phone

NOW = datetime(2026, 12, 29, 18, 0)
FRIDAY = date(2027, 1, 1)
TABLE = Booking(BookingKind.TABLE, place="La Table d'Ada", day=FRIDAY, time=time(20), people=2)


@pytest.fixture(autouse=True)
def _back_to_french() -> Iterator[None]:
    yield
    translator.set_language("fr")


@pytest.mark.parametrize(
    ("action", "missing"),
    [
        (TABLE, ()),
        (replace(TABLE, place=""), ()),
        (Booking(BookingKind.TABLE), (Field.DAY, Field.TIME, Field.PEOPLE)),
        (Booking(BookingKind.CINEMA), (Field.WHAT, Field.DAY, Field.TIME, Field.PEOPLE)),
        (Booking(BookingKind.OTHER, what="coupe", day=FRIDAY, time=time(9)), ()),
        (replace(TABLE, way=Way.PHONE), (Field.PHONE,)),
        (replace(TABLE, way=Way.EMAIL), (Field.EMAIL,)),
        # Hier, puis ce soir mais déjà passé.
        (replace(TABLE, day=date(2026, 12, 28)), (Field.DAY,)),
        (replace(TABLE, day=NOW.date(), time=time(17)), (Field.TIME,)),
        (replace(TABLE, day=NOW.date(), time=time(20)), ()),
        (Message(), (Field.TEXT, Field.WAY)),
        (Message(text="Salut", way=Way.COPY), ()),
        (Message(text="Salut", way=Way.WHATSAPP), ()),
        (Message(text="Salut", way=Way.WHATSAPP, phone="+33612345678"), ()),
        (Message(text="Salut", way=Way.WHATSAPP, phone="0470123456"), (Field.PHONE,)),
        (NewEvent(), (Field.WHAT, Field.DAY)),
        (NewEvent("Dentiste", day=FRIDAY), ()),
        (NewTask(), (Field.WHAT,)),
        (NewTask("Rendre le devoir"), ()),
        (NewTask("Rendre le devoir", due=date(2026, 12, 1)), (Field.DAY,)),
    ],
)
def test_what_is_missing(action: Action, missing: tuple[Field, ...]) -> None:
    """Une date passée compte comme manquante."""
    assert missing_fields(action, NOW) == missing


def test_when_it_takes_place() -> None:
    """Une table dure deux heures ; sans heure, un évènement prend la journée."""
    assert moment_of(TABLE) == (datetime(2027, 1, 1, 20), datetime(2027, 1, 1, 22), False)
    all_day = (datetime(2027, 1, 1), datetime(2027, 1, 2), True)
    assert moment_of(NewEvent("Dentiste", day=FRIDAY)) == all_day
    assert moment_of(Message(text="Salut")) is None


def test_iris_asks_only_for_what_is_missing() -> None:
    """Un film se demande par son nom."""
    booking = Booking(BookingKind.CINEMA, day=FRIDAY, people=2)
    assert question_about(booking, missing_fields(booking, NOW)) == (
        "Il me manque le film et l'heure."
    )
    assert question_about(TABLE, ()) == ""


def test_the_request_says_everything_the_restaurant_needs() -> None:
    """Dans les deux langues, avec et sans nom."""
    assert booking_request(TABLE, "Martin") == (
        "Bonjour,\n"
        "Je voudrais réserver une table pour 2 personnes, vendredi 1er janvier 2027 à 20:00.\n"
        "La réservation est au nom de Martin.\n"
        "Est-ce possible ?\n"
        "Merci d'avance."
    )
    assert "au nom de" not in booking_request(TABLE, "")
    assert booking_subject(TABLE) == "Réservation, vendredi 1er janvier 2027 à 20:00"
    translator.set_language("en")
    assert "a table for 2 people, Friday" in booking_request(TABLE, "")


def test_titles_and_summaries() -> None:
    """Le texte d'un message n'est jamais dans son titre."""
    assert title_of(TABLE) == "Table : La Table d'Ada"
    assert summary_of(TABLE) == "vendredi 1er janvier 2027 à 20:00 · 2 personnes"
    assert title_of(Message(recipient="Thomas", text="secret")) == "Message à Thomas"
    assert summary_of(Message(text="secret")) == ""


def test_every_text_exists_in_english() -> None:
    """Une phrase oubliée s'afficherait en français au milieu de l'anglais."""
    assert set(FIELD_NAMES) == set(Field)
    assert {*FIELD_NAMES.values(), action_texts._FILM} <= set(_EN_TRANSLATIONS)


def test_private_words_stay_out_of_repr() -> None:
    """Un `repr` peut finir dans un journal."""
    message = Message(
        "Thomas", "On se voit ?", "Ce soir", Way.EMAIL, "+33612345678", "t@example.com"
    )
    shown = repr(message) + repr(TABLE)
    for private in ("Thomas", "On se voit", "Ce soir", "336", "example", "Ada"):
        assert private not in shown


@pytest.mark.parametrize(
    ("text", "country", "tidy"),
    [
        ("06 12 34 56 78", "FR", "+33612345678"),
        ("+33 (0)6 12 34 56 78", "FR", "+33612345678"),
        ("0033 6 12 34 56 78", "BE", "+33612345678"),
        # Un numéro belge a la même longueur : ne pas en faire un numéro français.
        ("0470 12 34 56", "BE", "0470123456"),
        ("+372 5123 4567", "FR", "+37251234567"),
        # Des chiffres arabes, que `\d` accepterait.
        ("+1 \u0662\u0663\u0664", "FR", "+1"),
        ("", "FR", ""),
        ("abc", "FR", ""),
    ],
)
def test_a_phone_number_is_never_guessed(text: str, country: str, tidy: str) -> None:
    """L'indicatif n'est ajouté que sur un PC français, à un numéro français."""
    assert tidy_phone(text, country) == tidy


@pytest.mark.parametrize(
    "phone",
    ["", "+", "0612345678", "+0612345678", "+33 6", "+3361234567812345", "+1" + "\u0662" * 9],
)
def test_an_incomplete_number_is_not_international(phone: str) -> None:
    """Le lien de WhatsApp ouvrirait une page d'erreur."""
    assert not is_international(phone)
