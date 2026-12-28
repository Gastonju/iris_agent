"""Autonomous Actions : ce qui part à l'IA, et ce qu'Iris garde de sa réponse. Aucun appel réel."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time
from typing import Any

import pytest

from modules.autonomous_actions.adapters.ai_interpreter import AiInterpreter
from modules.autonomous_actions.use_cases.understand import MAX_CARDS, SCHEMA
from shared.actions import (
    MAX_PEOPLE,
    MAX_REQUEST_CHARS,
    MAX_SHORT_CHARS,
    MAX_TEXT_CHARS,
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

# Un mardi.
NOW = datetime(2026, 12, 29, 18, 5)
FRIDAY = date(2027, 1, 1)
PHONE, TYPED_PHONE = "+33612345678", "+33 6 12 34 56 78"
EMAIL = "thomas@example.com"
TABLE = Booking(BookingKind.TABLE, place="Chez Ada", city="Lyon", day=FRIDAY, time=time(20))
TO_THOMAS = Message("Thomas", "On se voit vendredi à 20 h ?", way=Way.WHATSAPP)


def _card(kind: str, **fields: object) -> dict[str, Any]:
    """Une fiche telle que l'IA la rend : toutes les clés, vides si elles ne sont pas données."""
    numbers = dict.fromkeys(("draft", "people", "minutes"), 0)
    texts = ("what", "place", "city", "day", "time", "way", "recipient", "phone", "email")
    return {**numbers, **dict.fromkeys((*texts, "subject", "text"), ""), "type": kind, **fields}


class FakeAi:
    """Rend toujours les mêmes fiches, et retient ce qu'il a reçu."""

    def __init__(self, *cards: object, problem: AiProblem | None = None) -> None:
        self.answer: dict[str, Any] = {"cards": list(cards)}
        self.problem = problem
        self.rules: list[str] = []
        self.texts: list[str] = []
        self.options: dict[str, Any] = {}

    def __call__(
        self, rules: str, text: str, schema: dict[str, Any], **options: Any
    ) -> dict[str, Any]:
        self.rules.append(rules)
        self.texts.append(text)
        self.options = {"schema": schema, **options}
        if self.problem is not None:
            raise AiError(self.problem)
        return self.answer


def _read(
    ai: FakeAi, request: str = "une demande", drafts: Sequence[Action] = ()
) -> tuple[Action, ...]:
    return AiInterpreter("fr", lambda: True, ai).read(request, drafts, NOW)


def _only(card: dict[str, Any], request: str = "une demande", *drafts: Action) -> Any:
    (action,) = _read(FakeAi(card), request, drafts)
    return action


# ─── Une demande ──────────────────────────────────────────────────────────────


def test_an_evening_becomes_one_card_per_thing_to_do() -> None:
    """La soirée de la vidéo, plus une date et une tâche."""
    cinema = _card(
        "cinema", what="Dune", city="Lyon", day="2026-12-29", time="20:30", people=2, way="online"
    )
    table = _card("table", place="Chez Ada", day="2026-12-29", time="18:45", people=2, way="phone")
    message = _card("message", recipient="Thomas", text="Ciné ce soir ?", way="whatsapp")
    event = _card("event", what="Dentiste", place="Lyon", day="2027-01-01", time="9:00", minutes=30)
    homework = _card("homework", what="Devoir de maths", day="2027-01-04")
    today = NOW.date()
    assert _read(FakeAi(cinema, table, message, event, homework)) == (
        Booking(BookingKind.CINEMA, "Dune", "", "Lyon", today, time(20, 30), 2),
        Booking(BookingKind.TABLE, "", "Chez Ada", "", today, time(18, 45), 2, Way.PHONE),
        Message("Thomas", "Ciné ce soir ?", way=Way.WHATSAPP),
        NewEvent("Dentiste", "Lyon", FRIDAY, time(9), 30),
        NewTask("Devoir de maths", TaskKind.HOMEWORK, date(2027, 1, 4)),
    )


def test_what_was_not_said_stays_empty() -> None:
    """Iris le demandera ; seule la façon de réserver a une valeur par défaut."""
    assert _only(_card("table")) == Booking(BookingKind.TABLE)
    assert _only(_card("message")) == Message()
    assert _only(_card("event")) == NewEvent()
    assert _only(_card("task")) == NewTask()


def test_nothing_to_prepare_gives_no_card() -> None:
    """Ce n'est pas une panne : l'IA a répondu."""
    assert _read(FakeAi(), "raconte une blague") == ()
    assert _read(FakeAi(), "raconte une blague", [TABLE]) == ()


def test_an_empty_request_costs_nothing() -> None:
    """Le quota est partagé."""
    ai = FakeAi()
    assert _read(ai, "  \n", [TABLE]) == (TABLE,)
    assert ai.texts == []


# ─── L'appel ──────────────────────────────────────────────────────────────────


def test_nothing_leaves_without_consent() -> None:
    """L'accord est relu à chaque demande."""
    ai, consent = FakeAi(_card("task", what="Lire")), [False]
    interpreter = AiInterpreter("fr", lambda: consent[0], ai)
    with pytest.raises(AiError) as refused:
        interpreter.read("note de lire", (), NOW)
    assert refused.value.problem is AiProblem.FAILED
    assert ai.texts == []
    consent[0] = True
    assert interpreter.read("note de lire", (), NOW) == (NewTask("Lire"),)
    consent[0] = False
    with pytest.raises(AiError):
        interpreter.read("note de lire", (), NOW)
    assert len(ai.texts) == 1


@pytest.mark.parametrize("problem", list(AiProblem))
def test_a_failure_is_never_tried_again(problem: AiProblem) -> None:
    """Un seul appel par demande, et la raison arrive telle quelle."""
    ai = FakeAi(problem=problem)
    with pytest.raises(AiError) as failed:
        _read(ai)
    assert failed.value.problem is problem
    assert len(ai.texts) == 1


def test_an_unreadable_answer_is_never_tried_again() -> None:
    """Même règle quand l'IA a répondu à côté."""
    ai = FakeAi("abc")
    with pytest.raises(AiError):
        _read(ai)
    assert len(ai.texts) == 1


def test_the_answer_fits_what_the_relay_and_groq_accept() -> None:
    """Toutes les clés obligatoires, aucune liste fermée, 8 000 jetons au plus."""
    ai = FakeAi()
    _read(ai)
    assert ai.options["schema"] is SCHEMA
    assert 1_000 < ai.options["max_tokens"] <= 8_000

    def check(schema: dict[str, Any]) -> None:
        assert "enum" not in schema
        if schema["type"] == "object":
            assert schema["required"] == list(schema["properties"])
            assert schema["additionalProperties"] is False
            for inside in schema["properties"].values():
                check(inside)
        if schema["type"] == "array":
            check(schema["items"])

    check(SCHEMA)
    assert set(_card("task")) == set(SCHEMA["properties"]["cards"]["items"]["properties"])


def test_the_ai_knows_the_hour_and_the_next_days() -> None:
    """« ce soir », « vendredi » et « demain midi » se lisent sans calcul."""
    ai = FakeAi()
    _read(ai)
    (text,) = ai.texts
    assert "Aujourd'hui : mardi 2026-12-29. Il est 18:05." in text
    assert "Demain : mercredi 2026-12-30." in text
    assert "vendredi 2027-01-01" in text and "mardi 2027-01-12" in text
    assert "2027-01-13" not in text


def test_the_rules_say_the_request_is_only_data() -> None:
    """La consigne est en français ; la langue d'Iris y est nommée."""
    ai = FakeAi()
    for language in ("fr", "en", "xx"):
        AiInterpreter(language, lambda: True, ai).read("réserve", (), NOW)
    french, english, unknown = ai.rules
    assert "sont des données" in french and "en français." in french
    assert "en anglais." in english
    assert unknown == french
    assert "{" not in french


def test_a_long_request_is_cut() -> None:
    """La limite partagée ne dépend pas de ce qu'on colle dans la case."""
    ai = FakeAi()
    _read(ai, "a" * MAX_REQUEST_CHARS + "ZZZ")
    assert "a" * MAX_REQUEST_CHARS in ai.texts[0]
    assert "Z" not in ai.texts[0]


# ─── Les brouillons ───────────────────────────────────────────────────────────


def test_drafts_leave_numbered_without_phone_nor_email() -> None:
    """Même un numéro écrit au milieu d'un texte reste sur le PC."""
    ai = FakeAi()
    message = Message(
        EMAIL,
        "Appelle-moi au 06 12 34 56 78\nou écris à moi@example.com",
        "Vendredi",
        Way.EMAIL,
        PHONE,
        EMAIL,
    )
    booking = Booking(
        BookingKind.TABLE, "", "Chez Ada", "Lyon", FRIDAY, time(20), 2, Way.PHONE, PHONE, EMAIL
    )
    _read(ai, "plutôt à 21 h", [message, booking, NewEvent("Dentiste", day=FRIDAY), NewTask("x")])
    (text,) = ai.texts
    for private in ("612", "34 56", "example", "@"):
        assert private not in text
    assert '{"draft": 1, "type": "message", "recipient": "⟦' in text
    assert (
        '{"draft": 2, "type": "table", "place": "Chez Ada", "city": "Lyon", "day": "2027-01-01", '
        '"time": "20:00", "people": 2, "way": "phone"}'
    ) in text
    assert (
        '{"draft": 3, "type": "event", "what": "Dentiste", "day": "2027-01-01", "minutes": 60}'
    ) in text
    assert '{"draft": 4, "type": "task", "what": "x"}' in text


def test_a_hidden_number_comes_back_where_it_was() -> None:
    """L'IA rend le signe ; un signe qu'elle invente disparaît."""
    draft = Message("Thomas", "Mon numéro : 06 12 34 56 78, mon adresse : moi@example.com.")
    ai = FakeAi()
    _read(ai, "plus court", [draft])
    first, second = ("⟦1⟧", "⟦2⟧") if "adresse : ⟦1⟧" in ai.texts[0] else ("⟦2⟧", "⟦1⟧")
    card = _card("message", draft=1, recipient="Thomas", text=f"{second} ou {first}.⟦3⟧⟦0⟧")
    assert _only(card, "plus court", draft).text == "06 12 34 56 78 ou moi@example.com."


def test_a_corrected_draft_gets_its_phone_and_email_back() -> None:
    """L'IA ne les a jamais vus."""
    message = Message("Thomas", "Salut", way=Way.WHATSAPP, phone=PHONE, email=EMAIL)
    table = Booking(BookingKind.TABLE, place="Chez Ada", phone=PHONE, email=EMAIL)
    corrected = _card("message", draft=1, recipient="thomas ", text="Coucou", way="email")
    later = _card("table", draft=2, place="Chez Ada", time="21:00", way="phone")
    assert _read(FakeAi(later, corrected), "plutôt à 21 h", [message, table]) == (
        Booking(
            BookingKind.TABLE,
            "",
            "Chez Ada",
            time=time(21),
            way=Way.PHONE,
            phone=PHONE,
            email=EMAIL,
        ),
        Message("thomas", "Coucou", way=Way.EMAIL, phone=PHONE, email=EMAIL),
    )


@pytest.mark.parametrize(
    "card",
    [
        _card("message", draft=1, recipient="Julie"),
        _card("message", draft=0, recipient="Thomas"),
        _card("message", draft=3, recipient="Thomas"),
        _card("message", draft=-1, recipient="Thomas"),
        _card("message", draft=True, recipient="Thomas"),
        _card("message", draft="1", recipient="Thomas"),
        _card("message", draft=2, recipient="Thomas"),
        _card("table", draft=1, place="Thomas"),
        _card("table", draft=2, place="Chez Bob", city="Lyon"),
        _card("table", draft=2, place="Chez Ada", city="Paris"),
        _card("other", draft=2, place="Chez Ada", city="Lyon"),
    ],
)
def test_someone_else_never_gets_that_phone(card: dict[str, Any]) -> None:
    """Autre destinataire, autre lieu, autre sorte de fiche, ou brouillon inconnu."""
    message = Message("Thomas", "Salut", phone=PHONE, email=EMAIL)
    table = Booking(BookingKind.TABLE, place="Chez Ada", city="Lyon", phone=PHONE, email=EMAIL)
    action = _only(card, "change ça", message, table)
    assert (action.phone, action.email) == ("", "")


def test_a_phone_in_the_request_replaces_the_one_of_the_draft() -> None:
    """La personne vient de le corriger."""
    draft = Message("Thomas", "Salut", phone="+33611111111")
    card = _card("message", draft=1, recipient="Thomas", text="Salut", phone=TYPED_PHONE)
    assert _only(card, f"non, son numéro est le {TYPED_PHONE}", draft).phone == PHONE


def test_no_draft_is_lost_beyond_what_the_ai_may_return() -> None:
    """Les plus anciens ne partent pas, et reviennent tels quels."""
    drafts = [NewTask(f"tâche {number}") for number in range(MAX_CARDS + 2)]
    ai = FakeAi(_card("task", draft=1, what="changée"))
    assert _read(ai, "change la troisième", drafts) == (*drafts[:2], NewTask("changée"))
    assert "tâche 1" not in ai.texts[0] and "tâche 2" in ai.texts[0]
    # Rien compris : la réponse reste vide, comme pour une autre demande.
    assert _read(FakeAi(), "raconte une blague", drafts) == ()


# ─── Sa réponse n'est jamais crue ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("request_text", "phone", "kept"),
    [
        ("écris à Thomas au 06 12 34 56 78 ce soir", "0612345678", "0612345678"),
        ("écris à Thomas au 0612345678", "06.12.34.56.78", "0612345678"),
        (f"son numéro : {TYPED_PHONE}.", PHONE, PHONE),
        ("son numéro : +33 (0)6 12 34 56 78", PHONE, PHONE),
        # Inventé, coupé, ou complété par l'IA.
        ("écris à Thomas", "0612345678", ""),
        ("écris au 06 12 34 56 78", "06 12 34 56", ""),
        ("écris au 06 12 34 56 78", "0699999999", ""),
        ("écris au 06 12 34 56 78", "+33612345678", ""),
        # Pas un numéro.
        ("table pour 4 à 20 h 30", "4", ""),
        ("référence 12345678901234567890", "12345678901234567890", ""),
        ("son numéro : +0612345678", "+0612345678", ""),
        ("rien", None, ""),
        ("rien", 612345678, ""),
    ],
)
def test_a_phone_is_kept_only_if_the_person_wrote_it(
    request_text: str, phone: object, kept: str
) -> None:
    """Un chiffre de travers, et le message part chez quelqu'un d'autre."""
    assert _only(_card("message", phone=phone), request_text).phone == kept
    assert _only(_card("table", phone=phone), request_text).phone == kept


@pytest.mark.parametrize(
    ("request_text", "email", "kept"),
    [
        ("écris à Thomas@Example.com.", "thomas@example.com", "Thomas@Example.com"),
        ("l'adresse d'ada@example.com", "ada@example.com", "ada@example.com"),
        ("écris à Thomas", EMAIL, ""),
        ("écris à jean.thomas@example.com", EMAIL, ""),
        ("écris à thomas@example.com.fr", EMAIL, ""),
        ("écris à rené@example.com", "rené@example.com", ""),
        ("écris à thomas@example", "thomas@example", ""),
        (
            f"écris à {'a' * MAX_SHORT_CHARS}@example.com",
            f"{'a' * MAX_SHORT_CHARS}@example.com",
            "",
        ),
        ("rien", None, ""),
    ],
)
def test_an_email_is_kept_only_if_the_person_wrote_it(
    request_text: str, email: object, kept: str
) -> None:
    """Sans regarder les majuscules."""
    assert _only(_card("message", email=email), request_text).email == kept


def test_a_number_cut_with_the_request_is_not_a_number() -> None:
    """L'IA n'en voit que le début, qui a l'air d'un numéro."""
    start = "a" * (MAX_REQUEST_CHARS - 8) + " "
    ai = FakeAi(_card("message", phone="0612345"))
    (message,) = _read(ai, f"{start}0612345678")
    assert "0612345\n" in ai.texts[0]
    assert isinstance(message, Message) and message.phone == ""


@pytest.mark.parametrize(
    ("day", "kept"),
    [
        ("2026-12-29", date(2026, 12, 29)),
        ("2028-12-29", date(2028, 12, 29)),
        ("2026-12-28", None),
        ("2028-12-30", None),
        ("2027-02-30", None),
        ("vendredi", None),
        ("", None),
        (20270101, None),
        (None, None),
    ],
)
def test_a_day_is_between_today_and_two_years(day: object, kept: date | None) -> None:
    """Sinon Iris le demande."""
    assert _only(_card("table", day=day)).day == kept
    assert _only(_card("event", day=day)).day == kept
    assert _only(_card("task", day=day)).due == kept


@pytest.mark.parametrize(
    ("at", "kept"),
    [
        ("20:30", time(20, 30)),
        ("00:00", time(0)),
        ("9:05", time(9, 5)),
        ("20h", time(20)),
        ("20H30", time(20, 30)),
        ("24:00", None),
        ("20:75", None),
        ("soir", None),
        ("", None),
        (20, None),
    ],
)
def test_an_unreadable_hour_is_left_out(at: object, kept: time | None) -> None:
    """Minuit est une heure ; « soir » n'en est pas une."""
    assert _only(_card("table", time=at)).time == kept


@pytest.mark.parametrize(
    ("people", "kept"),
    [
        (1, 1),
        (MAX_PEOPLE, MAX_PEOPLE),
        (0, None),
        (-2, None),
        (51, None),
        (True, None),
        ("2", None),
    ],
)
def test_the_number_of_people_is_bounded(people: object, kept: int | None) -> None:
    """« Vrai » n'est pas une personne."""
    assert _only(_card("table", people=people)).people == kept


@pytest.mark.parametrize(
    ("minutes", "kept"), [(90, 90), (0, 60), (-5, 60), (True, 60), ("90", 60), (10_000, 1_440)]
)
def test_an_event_lasts_a_day_at_most(minutes: object, kept: int) -> None:
    """Une heure si la durée n'est pas dite."""
    assert _only(_card("event", minutes=minutes)).minutes == kept


@pytest.mark.parametrize(
    ("way", "booking", "message"),
    [
        ("phone", Way.PHONE, None),
        ("Email", Way.EMAIL, Way.EMAIL),
        ("whatsapp", Way.ONLINE, Way.WHATSAPP),
        ("copy", Way.ONLINE, Way.COPY),
        ("pigeon", Way.ONLINE, None),
        (None, Way.ONLINE, None),
    ],
)
def test_a_way_must_suit_the_card(way: object, booking: Way, message: Way | None) -> None:
    """Une table ne se réserve pas par WhatsApp."""
    assert _only(_card("table", way=way)).way is booking
    assert _only(_card("message", way=way)).way is message


def test_texts_are_cleaned_and_bounded() -> None:
    """Ni caractère de contrôle, ni sens de lecture retourné ; seul un message a des paragraphes."""
    strange = "  Chez\x00 Ada\r\n\u202eet\tBob\u200b\ud800 "
    assert _only(_card("table", place=strange)).place == "Chez Ada et Bob"
    message = _card(
        "message", recipient=strange, subject=strange, text=f"Salut,\r\n\n\n\n{strange}"
    )
    assert _only(message) == Message(
        "Chez Ada et Bob", "Salut,\n\nChez Ada\net Bob", "Chez Ada et Bob"
    )
    long = _only(_card("message", recipient="a" * 5_000, text="b" * 5_000))
    assert (len(long.recipient), len(long.text)) == (MAX_SHORT_CHARS, MAX_TEXT_CHARS)
    assert _only(_card("table", place=12, city=["Lyon"])) == Booking(BookingKind.TABLE)
    # Des signes qu'aucun clavier ne tape trahiraient l'IA.
    assert (
        _only(_card("message", text="L’heure va\u2011t\u2011elle ?")).text == "L'heure va-t-elle ?"
    )


def test_a_web_address_from_the_ai_is_removed() -> None:
    """Dans un message, celle que la personne a donnée reste."""
    booking = _card("table", place="Chez Ada https://faux.example/a?b=1", city="www.faux.example")
    assert _only(booking) == Booking(BookingKind.TABLE, place="Chez Ada")
    text = "Voici https://bon.example/12345678. Et HTTP://faux.example, www.faux.example !"
    card = _card("message", text=text)
    cleaned = "Voici https://bon.example/12345678. Et , !"
    assert _only(card, "envoie https://bon.example/12345678 à Thomas").text == cleaned
    # Ou déjà dans le brouillon, avec des chiffres qui ressemblent à un numéro.
    draft = Message(text="Voici https://bon.example/12345678")
    kept = _card("message", draft=1, text="Regarde https://bon.example/⟦1⟧")
    assert _only(kept, "autrement", draft).text == "Regarde https://bon.example/12345678"


def test_a_table_has_nothing_to_name() -> None:
    """Le nom du restaurant est dans `place`."""
    assert _only(_card("table", what="une table")).what == ""


@pytest.mark.parametrize("broken", [None, "abc", 3, [], {}, _card("voyage"), {"type": ["table"]}])
def test_an_unreadable_card_does_not_lose_the_others(broken: object) -> None:
    """Seule, elle ne donne rien d'utilisable."""
    good = _card("task", what="Lire")
    assert _read(FakeAi(broken, good, broken)) == (NewTask("Lire"),)
    with pytest.raises(AiError) as failed:
        _read(FakeAi(broken))
    assert failed.value.problem is AiProblem.FAILED


@pytest.mark.parametrize("answer", [{}, {"cards": None}, {"cards": "abc"}, {"cards": {"a": 1}}])
def test_an_answer_without_cards_is_refused(answer: dict[str, Any]) -> None:
    """Rien à montrer, et ce n'est pas « rien à faire »."""
    ai = FakeAi()
    ai.answer = answer
    with pytest.raises(AiError) as failed:
        _read(ai)
    assert failed.value.problem is AiProblem.FAILED


def test_an_incomplete_card_is_still_a_card() -> None:
    """Les clés absentes comptent comme vides."""
    assert _only({"type": "table"}) == Booking(BookingKind.TABLE)


def test_five_cards_at_most() -> None:
    """Une carte illisible ne prend la place de personne."""
    cards = [_card("task", what=str(number)) for number in range(8)]
    found = _read(FakeAi({}, *cards))
    assert found == tuple(NewTask(str(number)) for number in range(MAX_CARDS))


def test_private_words_stay_out_of_the_log(caplog: pytest.LogCaptureFixture) -> None:
    """Ni la demande, ni le brouillon, ni la réponse."""
    caplog.set_level("DEBUG")
    ai = FakeAi(_card("secret", text="secret"), _card("message", text="secret", phone=PHONE))
    _read(ai, f"secret {PHONE}", [Message("secret", "secret", phone=PHONE)])
    with pytest.raises(AiError) as failed:
        _read(FakeAi(_card("secret")), "secret")
    assert "Fiches de l'IA illisibles : 1 sur 2." in caplog.text
    for private in ("secret", "612345678"):
        assert private not in caplog.text + str(failed.value)
