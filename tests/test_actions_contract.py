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
    past_moment_text,
    question_about,
    summary_of,
    title_of,
)
from shared.actions import (
    Action,
    Booking,
    BookingKind,
    Contact,
    Field,
    Message,
    NewEvent,
    NewTask,
    Step,
    Way,
    missing_fields,
    moment_of,
)
from shared.i18n import translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.phone_number import is_international, tidy_phone, to_dial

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
        # Le film et la séance se choisissent sur la page. Un mail ou un appel doit les dire.
        (Booking(BookingKind.CINEMA), (Field.DAY, Field.PEOPLE)),
        (Booking(BookingKind.CINEMA, day=FRIDAY, people=2), ()),
        (
            Booking(BookingKind.CINEMA, day=FRIDAY, people=2, way=Way.PHONE, phone="0476000000"),
            (Field.WHAT, Field.TIME),
        ),
        (Booking(BookingKind.OTHER, day=FRIDAY, time=time(9)), (Field.WHAT,)),
        (Booking(BookingKind.OTHER, what="coupe", day=FRIDAY, time=time(9)), ()),
        (replace(TABLE, way=Way.PHONE), (Field.PHONE,)),
        (replace(TABLE, way=Way.EMAIL), (Field.EMAIL,)),
        (replace(TABLE, way=Way.EMAIL, email="table@exemple"), (Field.EMAIL,)),
        (replace(TABLE, people=0), (Field.PEOPLE,)),
        (replace(TABLE, people=50), ()),
        (replace(TABLE, people=51), (Field.PEOPLE,)),
        (
            Booking(BookingKind.OTHER, what="coupe", day=FRIDAY, time=time(9), people=60),
            (Field.PEOPLE,),
        ),
        # Hier, puis ce soir mais déjà passé.
        (replace(TABLE, day=date(2026, 12, 28)), (Field.DAY,)),
        (replace(TABLE, day=NOW.date(), time=time(17)), (Field.TIME,)),
        # Elle commence à l'instant : trop tard pour la réserver.
        (replace(TABLE, day=NOW.date(), time=NOW.time()), (Field.TIME,)),
        (replace(TABLE, day=NOW.date(), time=time(20)), ()),
        (Message(), (Field.TEXT, Field.WAY)),
        (Message(text="Salut", way=Way.COPY), ()),
        (Message(text="Salut", way=Way.WHATSAPP), ()),
        (Message(text="Salut", way=Way.WHATSAPP, phone="+33612345678"), ()),
        (Message(text="Salut", way=Way.WHATSAPP, phone="0470123456"), (Field.PHONE,)),
        (Message(text="Salut", way=Way.EMAIL), ()),
        (Message(text="Salut", way=Way.EMAIL, email="thomas@exemple"), (Field.EMAIL,)),
        # L'adresse ne sert pas : elle n'empêche rien.
        (Message(text="Salut", way=Way.WHATSAPP, email="thomas@exemple"), ()),
        # On ne dit rien à Iris de ce qu'on va dire : il ne faut qu'un numéro, même sans indicatif.
        (Message("Thomas", way=Way.PHONE), (Field.PHONE,)),
        (Message(way=Way.PHONE, phone="0470123456"), ()),
        (Message(way=Way.PHONE, phone="06 12 34 5O"), (Field.PHONE,)),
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
    """Une table dure deux heures, un film davantage ; sans heure, il prend la journée."""
    starts = datetime(2027, 1, 1, 20)
    assert moment_of(TABLE) == (starts, datetime(2027, 1, 1, 22), False)
    film = replace(TABLE, kind=BookingKind.CINEMA)
    assert moment_of(film) == (starts, datetime(2027, 1, 1, 22, 30), False)
    assert moment_of(replace(TABLE, kind=BookingKind.OTHER)) == (
        starts,
        datetime(2027, 1, 1, 21),
        False,
    )
    all_day = (datetime(2027, 1, 1), datetime(2027, 1, 2), True)
    assert moment_of(NewEvent("Dentiste", day=FRIDAY)) == all_day
    assert moment_of(Message(text="Salut")) is None


def test_iris_asks_only_for_what_is_missing() -> None:
    """Un film se demande par son nom."""
    booking = Booking(
        BookingKind.CINEMA, day=FRIDAY, people=2, way=Way.EMAIL, email="cine@example.com"
    )
    assert question_about(booking, missing_fields(booking, NOW)) == (
        "Il me manque le film et l'heure."
    )
    assert question_about(TABLE, ()) == ""


@pytest.mark.parametrize(
    ("action", "asked"),
    [
        (replace(TABLE, day=NOW.date(), time=time(17)), "Cette heure est passée."),
        (replace(TABLE, day=date(2026, 12, 1)), "Ce jour est passé."),
        (
            replace(TABLE, day=NOW.date(), time=time(0), people=None),
            "Cette heure est passée. Il me manque le nombre de personnes.",
        ),
        (
            Message(way=Way.WHATSAPP, phone="0470123456"),
            "Vérifie le numéro : il commence par l'indicatif du pays, comme +33. Il me manque le "
            "texte du message.",
        ),
        (replace(TABLE, people=60), "Le nombre de personnes va de 1 à 50."),
        (replace(TABLE, way=Way.EMAIL, email="table@"), "Vérifie l'adresse e-mail."),
        (Message("Thomas", "Salut"), "Il me manque le moyen d'envoi."),
        (replace(TABLE, way=Way.PHONE), "Il me manque le numéro de téléphone."),
        (NewTask("Rendre", due=date(2026, 12, 1)), "Ce jour est passé."),
        (NewTask("  "), "Il me manque le titre."),
        (NewEvent(), "Il me manque le titre et le jour."),
        (
            Booking(BookingKind.OTHER, day=FRIDAY, time=time(9)),
            "Il me manque ce que tu réserves.",
        ),
    ],
)
def test_what_is_wrong_is_not_called_missing(action: Action, asked: str) -> None:
    """Dire « il me manque l'heure » devant une heure remplie n'aide personne."""
    assert question_about(action, missing_fields(action, NOW)) == asked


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


def test_a_wish_is_said_to_the_restaurant() -> None:
    """Une allergie n'est pas un « si possible ». Le point de la personne ne fait pas doublon."""
    request = booking_request(replace(TABLE, what="allergie aux noix, en terrasse."), "Martin")
    assert request.splitlines()[2:4] == [
        "Précision : allergie aux noix, en terrasse.",
        "La réservation est au nom de Martin.",
    ]
    assert "Précision" not in booking_request(replace(TABLE, what=" . "), "")
    # Déjà dit : c'est ce qu'elle réserve.
    haircut = Booking(BookingKind.OTHER, "coupe", day=FRIDAY, time=time(9))
    assert "Précision" not in booking_request(haircut, "")


def test_any_other_booking_is_asked_in_the_words_of_the_person() -> None:
    """« Réserver coupe de cheveux » ne se dit pas au téléphone."""
    haircut = Booking(BookingKind.OTHER, "coupe de cheveux", day=FRIDAY, time=time(9))
    asked = "Je voudrais faire une réservation : coupe de cheveux"
    assert f"{asked}, vendredi 1er janvier 2027 à 09:00." in booking_request(haircut, "")
    for_two = replace(haircut, people=2)
    assert f"{asked} pour 2 personnes, vendredi" in booking_request(for_two, "")
    longer = replace(haircut, what="coupe de cheveux · 1 h")
    assert f"{asked}, 1 h, vendredi" in booking_request(longer, "")
    assert "au nom de Martin." in booking_request(haircut, "Martin")


def test_titles_and_summaries() -> None:
    """Le texte d'un message n'est jamais dans son titre."""
    assert title_of(TABLE) == "Table : La Table d'Ada"
    assert summary_of(TABLE) == "vendredi 1er janvier 2027 à 20:00 · 2 personnes"
    # Le souhait se lit encore une fois la page ouverte. Un film est déjà dans le titre.
    on_terrace = replace(TABLE, what="en terrasse")
    assert summary_of(on_terrace) == f"{summary_of(TABLE)} · en terrasse"
    assert summary_of(Booking(BookingKind.CINEMA, "Dune", people=2)) == "2 personnes"
    dentist = NewEvent("Dentiste", day=FRIDAY)
    assert summary_of(dentist) == "vendredi 1er janvier 2027 · toute la journée"
    assert summary_of(replace(dentist, time=time(9))) == "vendredi 1er janvier 2027 à 09:00"
    assert summary_of(NewEvent("Dentiste")) == ""
    # Le signe d'Iris entre un titre et ses détails ne se dit pas.
    exam = "Maths · salle B12 · 14:00"
    for action in (NewEvent(exam), NewTask(exam), Booking(BookingKind.OTHER, exam)):
        assert title_of(action) == "Maths, salle B12, 14:00"
    assert title_of(Message(recipient="Thomas", text="secret")) == "Message à Thomas"
    assert summary_of(Message(text="secret")) == ""
    assert title_of(Message("Thomas", way=Way.PHONE)) == "Appel à Thomas"
    assert title_of(Message(way=Way.PHONE, phone="0470123456")) == "Appel"


def test_the_past_does_not_invent_an_hour() -> None:
    """Une journée entière commence à minuit, ce que personne n'a dit."""
    midnight = datetime(2027, 1, 1)
    assert past_moment_text(midnight, is_all_day=True) == "vendredi 1er janvier 2027"
    assert past_moment_text(midnight, is_all_day=False) == "vendredi 1er janvier 2027 à 00:00"


def test_what_is_wrong_is_said_in_english_too() -> None:
    """Deux traductions échangées feraient corriger la mauvaise ligne."""
    translator.set_language("en")
    too_late = replace(TABLE, day=NOW.date(), time=time(17))
    no_mail = replace(TABLE, way=Way.EMAIL, email="table@")
    no_phone = Message("Thomas", "Salut", way=Way.WHATSAPP, phone="0470123456")
    said = {
        "This day has passed.": replace(TABLE, day=date(2026, 12, 1)),
        "This time has passed.": too_late,
        "Check the email address.": no_mail,
        "Check the number: it starts with the country code, like +33.": no_phone,
        "The number of people goes from 1 to 50.": replace(TABLE, people=60),
        "I still need the day, the time and the number of people.": Booking(BookingKind.TABLE),
    }
    for text, action in said.items():
        assert question_about(action, missing_fields(action, NOW)) == text


def test_every_text_exists_in_english() -> None:
    """Une phrase oubliée s'afficherait en français au milieu de l'anglais."""
    assert set(FIELD_NAMES) == set(Field)
    texts = {*FIELD_NAMES.values(), *action_texts.WRONG_TEXTS.values()}
    texts |= {action_texts._FILM, action_texts._TITLE}
    texts |= {action_texts._ASKED, action_texts._ASKED_IN_ITS_WORDS}
    texts |= {action_texts.NOT_UNDERSTOOD, action_texts.NOTHING_TO_CHANGE}
    texts |= {action_texts.ALREADY_NOTED}
    texts |= {action_texts.PARTLY_READ, action_texts.TELL_THE_PLACE}
    assert texts <= set(_EN_TRANSLATIONS)


@pytest.mark.parametrize(
    ("button", "word"),
    [
        ("Confirmer et ouvrir Google Maps", "Google Maps"),
        ("Confirmer et voir quoi dire", "say"),
        ("Confirmer et ouvrir l'e-mail", "email"),
        ("Confirmer et ouvrir WhatsApp", "WhatsApp"),
        ("Confirmer et appeler", "call"),
        ("Confirmer : Iris appelle", "Iris calls"),
        ("Raccrocher", "Hang up"),
        ("Reprendre la main", "Take over"),
        ("Appeler le {number}", "Call {number}"),
        ("Confirmer et copier le texte", "copy"),
        ("Confirmer et ajouter à l'agenda", "calendar"),
        ("Confirmer et noter la tâche", "task"),
        ("C'est réservé", "booked"),
        ("C'est envoyé", "sent"),
        ("C'est fait", "done"),
    ],
)
def test_a_button_announces_the_same_thing_in_english(button: str, word: str) -> None:
    """La personne accepte ce que dit le bouton, dans sa langue."""
    assert word in _EN_TRANSLATIONS[button]


def test_private_words_stay_out_of_repr() -> None:
    """Un `repr` peut finir dans un journal."""
    message = Message(
        *("Thomas", "On se voit ?", "Ce soir", Way.EMAIL, "+33612345678", "t@example.com"),
        to_say="Demander s'il vient",
    )
    shown = repr(message) + repr(TABLE) + repr(Contact("Thomas", message.phone, message.email))
    shown += repr(Step(1, message, result="Il vient."))
    for private in ("Thomas", "On se voit", "Ce soir", "336", "example", "Ada", "vient"):
        assert private not in shown


@pytest.mark.parametrize(
    ("text", "country", "tidy"),
    [
        ("06 12 34 56 78", "FR", "+33612345678"),
        ("+33 (0)6 12 34 56 78", "FR", "+33612345678"),
        ("0033 6 12 34 56 78", "BE", "+33612345678"),
        # Le zéro du numéro local, gardé après l'indicatif.
        ("+33 06 12 34 56 78", "FR", "+33612345678"),
        ("0033 06 12 34 56 78", "BE", "+33612345678"),
        ("0033 (0)6 12 34 56 78", "FR", "+33612345678"),
        ("0049 (0)30 123456", "FR", "+4930123456"),
        # En Italie, ce zéro fait partie du numéro.
        ("+39 06 1234 5678", "FR", "+390612345678"),
        ("+262 692 12 34 56", "FR", "+262692123456"),
        ("00", "FR", ""),
        # Un numéro belge a la même longueur : ne pas en faire un numéro français.
        ("0470 12 34 56", "BE", "0470123456"),
        ("+372 5123 4567", "FR", "+37251234567"),
        # Des chiffres arabes : les mêmes, écrits autrement.
        ("+1 \u0662\u0663\u0664", "FR", "+1234"),
        ("", "FR", ""),
        ("abc", "FR", ""),
        # Un O pour un zéro : sans lui, il resterait le numéro de quelqu'un d'autre.
        ("06 12 34 56 7O", "FR", ""),
        ("+33 6 12 34 56 78 9l", "FR", ""),
    ],
)
def test_a_phone_number_is_never_guessed(text: str, country: str, tidy: str) -> None:
    """L'indicatif n'est ajouté que sur un PC français, à un numéro français."""
    assert tidy_phone(text, country) == tidy


@pytest.mark.parametrize(
    ("text", "dialed"),
    [
        ("+33612345678", "+33612345678"),
        ("04 76 00 00 00", "0476000000"),
        ("0470/12.34.56", "0470123456"),
        ("3631", "3631"),
        # Deux numéros, un poste, une lettre : lequel appeler ?
        ("04 76 00 00 00 / 06 12 34 56 78", ""),
        ("04 76 00 00 00 poste 12", ""),
        ("06 12 34 56 7O", ""),
        ("", ""),
        ("5", ""),
        # Des commandes du téléphone : renvoyer ses appels, cacher son numéro.
        ("*21*0612345678#", ""),
        ("#31#0612345678", ""),
        ("\uff0a21\uff0a0612345678\uff03", ""),
    ],
)
def test_only_a_number_is_dialed(text: str, dialed: str) -> None:
    """Un signe en trop, et le téléphone obéirait au lieu d'appeler."""
    assert to_dial(text) == dialed


def test_a_number_from_overseas_does_not_get_the_code_of_france() -> None:
    """La Réunion, Mayotte, les Antilles, la Guyane et Saint-Pierre ont chacun le leur."""
    overseas = "0262 0263 0269 0508 0590 0594 0596 0639 0690 0691 0692 0693 0694 0696 0697"
    for start in overseas.split():
        assert tidy_phone(f"{start} 12 34 56", "FR") == f"{start}123456"
    for start in ("0261", "0509", "0591", "0595", "0638", "0695", "0698"):
        assert tidy_phone(f"{start} 12 34 56", "FR") == f"+33{start[1:]}123456"


@pytest.mark.parametrize(
    "phone",
    [
        *("", "+", "0612345678", "+0612345678", "+33 6", "+3361234567812345", "+1" + "\u0662" * 9),
        # Français, avec un chiffre de moins, un de plus, ou le zéro du numéro local.
        *("+3361234567", "+336123456789", "+33012345678"),
    ],
)
def test_an_incomplete_number_is_not_international(phone: str) -> None:
    """Le lien de WhatsApp ouvrirait une page d'erreur."""
    assert not is_international(phone)
