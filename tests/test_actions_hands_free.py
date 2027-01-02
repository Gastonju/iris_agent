"""« Hi Iris, appelle Martial ». Aucun micro, aucune appli et aucun appel : tout est imité."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from threading import Event, Thread
from typing import ClassVar
from unittest.mock import Mock

import numpy
import pytest
from PySide6.QtCore import QCoreApplication, QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLabel, QPushButton

from modules.autonomous_actions import hands_free as hands_free_module
from modules.autonomous_actions.adapters.desktop import QtDesktop
from modules.autonomous_actions.adapters.phone_link import (
    AppNotReady,
    PhoneLink,
    PressUnknown,
    place_call,
)
from modules.autonomous_actions.hands_free import CARD_TEXTS, HandsFree
from modules.autonomous_actions.use_cases.hold_call import CallEnd
from modules.autonomous_actions.use_cases.recipient import MAX_CHOICES, closest, to_call
from modules.autonomous_actions.use_cases.spoken_call import (
    after_wake_word,
    is_no,
    is_yes,
    who_to_call,
)
from modules.autonomous_actions.wake_word import WakeWord
from shared.actions import MAX_CONTACTS, Contact, Message, Way
from shared.contact_accounts import ContactAccount, ContactAccountStatus, ContactSource
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.iris_memory.entities.consent import ConsentFeature
from shared.launcher.actions_controls import VoiceState, WakeState
from shared.page_corner.corner_card import CornerCard
from shared.voice.ear import BYTES_PER_S, SAMPLE_RATE, Ear, EarError
from shared.voice.microphone import SoundSink
from tests._actions import ActionsBench, FakeTalker
from tests._actions_screen import FakeVoice

pytestmark = pytest.mark.usefixtures("qt_app")

MARTIAL = Contact("Martial Dupont", "+33612345678")
MAMAN = Contact("Maman", "+33687654321")
JULIE = Contact("Julie Martin", "+33611111111")
BENOIT = Contact("Benoît Lefèvre", "+33622222222")
PEOPLE = (BENOIT, JULIE, MAMAN, MARTIAL)
NUMBER = MARTIAL.phone


# ─── La phrase ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("sentence", "name"),
    [
        # Ce que l'oreille a vraiment écrit le 2026-12-31, avec deux voix de synthèse.
        ("Iris, appel martial.", "martial"),
        ("Airis, appel martial.", "martial"),
        ("Et Iris appelle maman.", "maman"),
        ("Salut Iris, appelle Julie Martin.", "Julie Martin"),
        ("Ayris téléphone à Thomas.", "Thomas"),
        ("Hi Iris, call Marshall.", "Marshall"),
        ("Hi Iris, called Julie Martin.", "Julie Martin"),
        ("Hi Iris, please call Thomas.", "Thomas"),
        # D'autres façons de le dire.
        ("Hi Iris, tu peux appeler Martial s'il te plaît ?", "Martial"),
        ("Hi Iris, est-ce que tu peux appeler Martial, merci.", "Martial"),
        ("Dis Iris, passe un appel à Julie Martin", "Julie Martin"),
        ("HI IRIS APPELLE MARTIAL", "MARTIAL"),
        ("Hi Iris, rappelle Martial.", "Martial"),
        ("Hi Iris, je veux appeler Martial.", "Martial"),
        ("Hi Iris, je voudrais que", ""),
    ],
)
def test_iris_hears_who_to_call(sentence: str, name: str) -> None:
    words = after_wake_word(sentence)
    assert words is not None
    assert who_to_call(words) == name


@pytest.mark.parametrize("sentence", ["Hi Iris.", "Aéris", "Disiris", "Hey Iris !"])
def test_iris_hears_its_name_alone(sentence: str) -> None:
    assert after_wake_word(sentence) == ""


@pytest.mark.parametrize(
    "sentence",
    [
        "",
        "I read about the iris of the eye.",
        "Il fait beau aujourd'hui, on sort.",
        "Paris, appelle Thomas.",
        "Appelle Martial.",
        "J'ai dit hier : hi Iris, appelle Martial.",
        "Harris a appelé Thomas.",
    ],
)
def test_iris_ignores_what_is_not_said_to_it(sentence: str) -> None:
    assert after_wake_word(sentence) is None


@pytest.mark.parametrize(
    "words",
    [
        "est une jolie fleur.",
        "réserve une table",
        "rappelle-moi le pain",
        "rappelle moi d'appeler Thomas",
        "n'appelle pas Martial",
        "appelle",
        "",
    ],
)
def test_another_request_calls_nobody(words: str) -> None:
    assert who_to_call(words) == ""


@pytest.mark.parametrize(
    "words",
    [
        *("Stop !", "Stoppe.", "Annule", "Annulé.", "Annulez.", "Arrêter.", "Arrêtez.", "Arrête"),
        # Ce que l'oreille a vraiment écrit pour « Stop ! » le 2026-12-31.
        *("\u0421\u0442\u043e\u043f.", "Stopp."),
        *("Non", "Euh non.", "Ah non !", "Mais non !", "Oh non, stop.", "N'appelle pas."),
        *("N\u2019appelle pas", "Attends !", "Attendez", "Pas lui.", "Oui mais pas lui"),
        *("Ok, laisse tomber.", "Yes, no, wait", "Don't call", "Cancel.", "Wait!"),
    ],
)
def test_a_refusal_is_heard_wherever_it_is(words: str) -> None:
    assert is_no(words) and not is_yes(words)


@pytest.mark.parametrize("words", ["Il fait beau.", "Appelle Nora Stoppard", "On arrive.", ""])
def test_the_rest_is_not_a_refusal(words: str) -> None:
    assert not is_no(words)


@pytest.mark.parametrize(
    "words", ["Oui.", "Oui, vas-y", "oui oui", "Yes please", "Ouais, c'est lui.", "Oui appelle-le"]
)
def test_a_plain_yes_is_a_yes(words: str) -> None:
    assert is_yes(words) and not is_no(words)


@pytest.mark.parametrize(
    "words",
    ["Ok Google, quelle heure est-il ?", "Ok.", "Oui, bonjour, entrez.", "Oui j'arrive", "", "…"],
)
def test_a_yes_said_to_someone_else_calls_nobody(words: str) -> None:
    assert not is_yes(words)


# ─── Le contact ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", ["martial", "Martial", "martial dupont", "MARTIAL DUPONT"])
def test_a_known_name_leaves_no_doubt(name: str) -> None:
    assert to_call(name, PEOPLE) == (MARTIAL,)


def test_two_people_of_the_same_first_name_are_both_given() -> None:
    other = Contact("Martial Petit", "+33633333333")
    assert to_call("Martial", (*PEOPLE, other)) == (MARTIAL, other)
    assert to_call("Martial Petit", (*PEOPLE, other)) == (other,)


def test_a_whole_name_wins_over_a_first_name() -> None:
    short = Contact("Martial", "+33633333333")
    assert to_call("martial", (*PEOPLE, short)) == (short,)


def test_the_same_person_in_two_accounts_is_one_person() -> None:
    google = Contact("Martial Dupont", "+33 6 12 34 56 78", source="google")
    assert to_call("Martial", (MARTIAL, google)) == (MARTIAL,)


def test_someone_without_a_number_cannot_be_called() -> None:
    no_phone = Contact("Sophie", email="sophie@example.com")
    command = Contact("Sofia", "*21*0612345678#")
    assert to_call("Sophie", (no_phone, command)) == ()
    assert closest("Sophie", (no_phone, command)) == ()


@pytest.mark.parametrize(
    ("heard", "meant"),
    [
        ("Marshall", MARTIAL),
        ("Marcial", MARTIAL),
        ("Dupont", MARTIAL),
        ("Benoît Lefebvre", BENOIT),
        ("Benoit", BENOIT),
        ("Lefèvre", BENOIT),
        ("Julie Martinez", JULIE),
        ("Mamant", MAMAN),
        # Ce qui se dit autour du nom.
        ("Martial sur son portable", MARTIAL),
        ("Martial Dupont sur son téléphone", MARTIAL),
        ("mon ami Martial", MARTIAL),
        ("ma copine Julie au travail", JULIE),
    ],
)
def test_the_most_likely_contact_comes_first(heard: str, meant: Contact) -> None:
    found = closest(heard, PEOPLE)
    assert found == (meant,)


def test_several_likely_contacts_are_all_proposed() -> None:
    """Aucun ne se détache : trois au plus, et la personne choisit."""
    crowd = [Contact(f"Mari{letter}", f"+3366666666{n}") for n, letter in enumerate("abklo")]
    assert len(closest("Marin", crowd)) == MAX_CHOICES


@pytest.mark.parametrize(
    "heard", ["Kevin", "le plombier", "Joséphine", "mon voisin sur son portable", "", "…"]
)
def test_nobody_is_proposed_when_nothing_is_close(heard: str) -> None:
    assert closest(heard, (*PEOPLE, Contact("Mona Porta", "+33655555555"))) == ()


def test_a_whole_phone_book_is_searched_quickly() -> None:
    crowd = tuple(
        Contact(f"{PEOPLE[n % 4].name} {n}", f"+3361{n:07d}") for n in range(MAX_CONTACTS)
    )
    for heard in ("Marshall", "mon vieux copain Marcial sur son portable"):
        start = time.perf_counter()
        assert closest(heard, crowd)
        # Mesuré : 0,15 s, et 0,5 s pour le second. Large, pour un PC chargé.
        assert time.perf_counter() - start < 3


# ─── « Mobile connecté » ──────────────────────────────────────────────────────


class FakeKeypad:
    """Le numéro et son bouton, tels que l'appli les montre."""

    def __init__(self, *shown: str, waits: int = 0) -> None:
        """`shown` : ce que l'appli montre, regard après regard. Le dernier reste."""
        self.shown, self.waits = list(shown or (NUMBER,)), waits
        self.is_lit, self.is_on = True, False
        self.called: list[str] = []
        self.on_press: Callable[[], None] = lambda: None
        self._read = ""

    def number(self) -> str:
        if self.waits:
            self.waits -= 1
            raise AppNotReady
        self._read = self.shown.pop(0) if len(self.shown) > 1 else self.shown[0]
        return self._read

    def press_call(self) -> bool:
        if self.is_lit:
            self.called.append(self._read)
            self.on_press()
        return self.is_lit

    def is_calling(self) -> bool:
        return self.is_on


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("modules.autonomous_actions.adapters.phone_link._RETRY_S", 0.001)
    monkeypatch.setattr("modules.autonomous_actions.adapters.phone_link._STARTS_S", 0.05)


def test_iris_calls_once_the_number_is_there() -> None:
    keypad = FakeKeypad(waits=3)
    assert place_call(keypad, NUMBER, Event(), timeout_s=5)
    assert keypad.called == [NUMBER]


@pytest.mark.parametrize(
    "shown",
    ["+33 6 12 34 56 78", "06 12 34 56 78", "+33 (0)6 12 34 56 78", "0033612345678", NUMBER],
)
def test_the_number_may_be_written_another_way(shown: str) -> None:
    keypad = FakeKeypad(shown)
    assert place_call(keypad, NUMBER, Event(), timeout_s=5)
    assert keypad.called == [shown]


@pytest.mark.parametrize(
    "shown",
    [
        *("", "+33 6 99 99 99 99", "0612345", "12345678", "36", "612345678", "012345678"),
        # Les mêmes neuf derniers chiffres, mais quelqu'un d'autre.
        *("06987654320612345678", "+49612345678", "+44 612345678", "+1 (261) 234-5678"),
        *("0899 0612345678", "*21*+33612345678#", "**21*0612345678#", "#31#0612345678"),
    ],
)
def test_another_number_is_never_called(shown: str) -> None:
    """Celui d'avant, que l'appli montre encore."""
    keypad = FakeKeypad(shown)
    assert not place_call(keypad, NUMBER, Event(), timeout_s=0.03)
    assert keypad.called == []


def test_iris_waits_for_the_link_to_replace_the_number_before() -> None:
    keypad = FakeKeypad("+33699999999", "+33699999999", NUMBER)
    assert place_call(keypad, NUMBER, Event(), timeout_s=5)
    assert keypad.called == [NUMBER]


@pytest.mark.parametrize(
    ("number", "shown"),
    [
        ("+12125550100", "(212) 555-0100"),
        ("+12125550100", "1 212 555 0100"),
        ("+390612345678", "06 1234 5678"),
        ("+447911123456", "07911 123456"),
        ("+353861234567", "086 123 4567"),
    ],
)
def test_a_number_written_as_in_its_country_is_the_same(number: str, shown: str) -> None:
    keypad = FakeKeypad(shown)
    assert place_call(keypad, number, Event(), timeout_s=5)
    assert keypad.called == [shown]


@pytest.mark.parametrize("is_on", [True, False])
def test_an_answer_that_does_not_come_is_not_a_second_press(is_on: bool) -> None:
    """Un autre appui appellerait deux fois. L'appel se voit, s'il est parti."""
    keypad, results = FakeKeypad(), list[bool]()

    def no_answer() -> None:
        keypad.is_on = is_on
        raise PressUnknown

    keypad.on_press = no_answer
    phone = PhoneLink(open_keypad=lambda: keypad)
    phone.finished.connect(results.append)
    phone.call(NUMBER)
    _wait(lambda: bool(results))
    assert (keypad.called, results, phone.has_called) == ([NUMBER], [is_on], True)


def test_a_press_without_an_answer_is_known_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """« Annuler » juste après : sans cela, l'appel partait, et Iris ne disait rien."""
    monkeypatch.setattr("modules.autonomous_actions.adapters.phone_link._STARTS_S", 5.0)
    keypad = FakeKeypad()

    def no_answer() -> None:
        raise PressUnknown

    keypad.on_press = no_answer
    phone = PhoneLink(open_keypad=lambda: keypad)
    phone.call(NUMBER)
    start = time.monotonic()
    _wait(lambda: phone.has_called)
    assert time.monotonic() - start < 2
    keypad.is_on = True
    _wait_thread("phone-link")


@pytest.mark.parametrize(("shown", "is_called"), [(NUMBER, True), ("+33699999999", False)])
def test_a_call_started_by_the_person_counts(shown: str, is_called: bool) -> None:
    """Vu en vrai le 2027-01-01 : Gaston a appuyé lui-même, et Iris se taisait."""
    # Le grand clavier reste là pendant l'appel, vide. Un autre numéro : l'appel n'est pas le nôtre.
    keypad = FakeKeypad(shown, "")
    keypad.is_lit = False
    read = keypad.number

    def number() -> str:
        # Elle appuie une fois le numéro montré.
        number, keypad.is_on = read(), True
        return number

    keypad.number = number  # type: ignore[method-assign]
    assert place_call(keypad, NUMBER, Event(), timeout_s=0.1) is is_called


def test_the_call_of_someone_else_does_not_count() -> None:
    """Iris parlerait à la mauvaise personne."""
    # Un appel était déjà là.
    keypad = FakeKeypad()
    keypad.is_lit, keypad.is_on = False, True
    assert not place_call(keypad, NUMBER, Event(), timeout_s=0.05)
    # La personne tape un autre numéro, et l'appelle.
    keypad = FakeKeypad(NUMBER, "+33699999999")
    keypad.is_lit = False
    read = keypad.number

    def number() -> str:
        shown = read()
        keypad.is_on = shown != NUMBER
        return shown

    keypad.number = number  # type: ignore[method-assign]
    assert not place_call(keypad, NUMBER, Event(), timeout_s=0.05)
    assert keypad.called == []


@pytest.mark.parametrize("shown", ["0800003631", "3631"])
def test_a_short_number_must_be_the_same(shown: str) -> None:
    keypad = FakeKeypad(shown)
    assert place_call(keypad, "3631", Event(), timeout_s=0.05) is (shown == "3631")
    assert keypad.called == (["3631"] if shown == "3631" else [])


def test_iris_gives_up_when_the_button_stays_off() -> None:
    keypad = FakeKeypad()
    keypad.is_lit = False
    assert not place_call(keypad, NUMBER, Event(), timeout_s=0.1)
    assert keypad.called == []


def test_a_cancelled_call_does_not_start() -> None:
    keypad, cancelled = FakeKeypad(), Event()
    cancelled.set()
    assert not place_call(keypad, NUMBER, cancelled, timeout_s=5)
    assert keypad.called == []


def _wait(condition: Callable[[], bool]) -> None:
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, "rien ne s'est passé"
        QCoreApplication.processEvents()
        time.sleep(0.002)


def test_the_phone_app_says_how_it_went(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    keypads: list[FakeKeypad] = []

    def broken() -> FakeKeypad:
        raise OSError(NUMBER)

    def ready() -> FakeKeypad:
        keypads.append(FakeKeypad())
        return keypads[-1]

    for open_keypad, is_called in ((ready, True), (broken, False)):
        phone, results = PhoneLink(open_keypad=open_keypad), list[bool]()
        phone.finished.connect(results.append)
        phone.call(NUMBER)
        _wait(lambda results=results: bool(results))
        assert results == [is_called]
    assert keypads[0].called == [NUMBER]
    # Jamais un numéro dans le journal.
    assert "612345678" not in caplog.text


def test_a_new_call_replaces_the_one_that_waits() -> None:
    first, second = FakeKeypad(waits=10**6), FakeKeypad()
    keypads = iter((first, second))
    phone, results = PhoneLink(open_keypad=lambda: next(keypads)), list[bool]()
    phone.finished.connect(results.append)
    phone.call("0600000000")
    _wait(lambda: first.waits < 10**6)
    phone.call(NUMBER)
    _wait(lambda: bool(results))
    assert (first.called, second.called, results) == ([], [NUMBER], [True])


def test_an_answer_on_its_way_is_forgotten_after_a_stop() -> None:
    keypad, results = FakeKeypad(), list[bool]()
    phone = PhoneLink(open_keypad=lambda: keypad)
    phone.finished.connect(results.append)
    phone.call(NUMBER)
    _wait_thread("phone-link")
    phone.stop()
    QCoreApplication.processEvents()
    assert (keypad.called, results) == ([NUMBER], [])


def _wait_thread(name: str) -> None:
    """Attend la fin d'un fil, sans laisser passer un seul évènement Qt."""
    end = time.monotonic() + 5
    while any(one.name == name for one in _threads()):
        assert time.monotonic() < end
        time.sleep(0.002)


@pytest.mark.parametrize(
    ("address", "is_opened", "called"),
    [
        (f"tel:{NUMBER}", True, [NUMBER]),
        (f"tel:{NUMBER}", False, []),
        ("tel:*21*0612345678#", True, []),
        ("mailto:a@b.fr", True, []),
    ],
)
def test_only_an_opened_number_is_called(
    monkeypatch: pytest.MonkeyPatch, address: str, is_opened: bool, called: list[str]
) -> None:
    def open_url(_url: QUrl) -> bool:
        return is_opened

    monkeypatch.setattr(QDesktopServices, "openUrl", open_url)
    seen: list[str] = []
    QtDesktop(seen.append).open(address)
    assert seen == called


# ─── L'écoute ─────────────────────────────────────────────────────────────────


def _sound(seconds: float, loudness: float) -> bytes:
    points = numpy.random.default_rng(1).normal(0, loudness, int(seconds * SAMPLE_RATE))
    return bytes(points.astype(numpy.float32).tobytes())


SPEECH, SILENCE = _sound(1.5, 0.2), _sound(1.0, 0.0005)


class FakeEar:
    """Rend les phrases prévues, et compte ce qu'on lui a donné à écrire."""

    def __init__(self, *said: str | Exception) -> None:
        self.said = list(said)
        self.is_installed = True
        self.awake_for: set[str] = set()
        self.rested = 0
        self.written: list[bytes] = []

    def write_down(self, sounds: list[bytes]) -> list[str]:
        self.written += sounds
        told = [self.said.pop(0) for _ in sounds]
        for one in told:
            if isinstance(one, Exception):
                raise one
        return [str(one) for one in told]

    def rest(self) -> None:
        self.rested += 1


class FakeMicrophone:
    """Un micro que le test fait parler."""

    def __init__(self) -> None:
        self.is_missing = False
        self.sinks: list[SoundSink] = []
        self.is_open = False

    def start(self, queue: SoundSink) -> None:
        self.is_open = not self.is_missing
        self.sinks.append(queue)
        if self.is_missing:
            queue.end(failed=True)

    def stop(self) -> None:
        self.is_open = False
        self.sinks[-1].end()

    def hear(self, *sounds: bytes) -> None:
        for sound in sounds:
            self.sinks[-1].add(sound)


class WakeScene:
    """L'écoute seule."""

    opened: ClassVar[list[WakeScene]] = []

    def __init__(self, *said: str | Exception) -> None:
        self.opened.append(self)
        self.ear, self.microphone = FakeEar(*said), FakeMicrophone()
        self.wake = WakeWord(self.ear, microphone=self.microphone)  # type: ignore[arg-type]
        self.said: list[str] = []
        self.wake.said.connect(self.said.append)

    def go_until(self, state: WakeState) -> None:
        _wait(lambda: self.wake.state is state)


@pytest.fixture
def quiet_threads() -> Iterator[None]:
    WakeScene.opened.clear()
    yield
    end = time.monotonic() + 5
    try:
        while any(one.name in ("wake-word", "ear-rest") for one in _threads()):
            assert time.monotonic() < end, "l'écoute ne s'arrête pas"
            time.sleep(0.005)
    finally:
        # Un essai raté laisse son écoute ouverte : les suivants échoueraient avec lui.
        for scene in WakeScene.opened:
            scene.wake.stop()


def _threads() -> list[Thread]:
    import threading

    return threading.enumerate()


@pytest.mark.usefixtures("quiet_threads")
def test_each_short_sentence_is_written_down(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    scene = WakeScene("Hi Iris, appelle Martial.", "Il fait beau.")
    scene.wake.start()
    scene.go_until(WakeState.LISTENING)
    assert scene.ear.awake_for == {"wake-word"}
    scene.microphone.hear(SILENCE, SPEECH, SILENCE, SPEECH, SILENCE)
    _wait(lambda: len(scene.said) == 2)
    assert scene.said == ["Hi Iris, appelle Martial.", "Il fait beau."]
    scene.wake.stop()
    assert (scene.wake.state, scene.microphone.is_open) == (WakeState.OFF, False)
    assert not scene.ear.awake_for
    _wait(lambda: scene.ear.rested == 1)
    # Ce qui se dit dans la pièce n'est noté nulle part.
    assert "Martial" not in caplog.text
    assert "beau" not in caplog.text


@pytest.mark.usefixtures("quiet_threads")
def test_a_long_speech_is_never_written_down() -> None:
    """Une vidéo, un cours : ni son début, ni sa fin."""
    scene = WakeScene("Hi Iris.")
    scene.wake.start()
    # Une voix a des creux : sans eux, ce serait le bruit d'une machine.
    talk = SPEECH + _sound(0.1, 0.0005)
    scene.microphone.hear(SILENCE, *[talk] * 9, SILENCE, SPEECH, SILENCE)
    _wait(lambda: bool(scene.said))
    assert (scene.said, len(scene.ear.written)) == (["Hi Iris."], 1)
    scene.wake.stop()


@pytest.mark.usefixtures("quiet_threads")
@pytest.mark.parametrize("seconds", [5.0, 5.4, 5.8, 6.5])
def test_what_follows_a_long_sentence_is_heard(seconds: float) -> None:
    scene = WakeScene(*["Hi Iris."] * 3)
    scene.wake.start()
    scene.microphone.hear(SILENCE, *_pieces(_sound(seconds, 0.2) + _sound(2, 0.0005)))
    scene.microphone.hear(*_pieces(SPEECH + SILENCE))
    _wait(lambda: bool(scene.said))
    assert 1.5 <= len(scene.ear.written[-1]) / BYTES_PER_S < 3
    scene.wake.stop()


@pytest.mark.usefixtures("quiet_threads")
def test_a_fan_does_not_make_iris_deaf() -> None:
    """Un bruit régulier qui commence n'est pas quelqu'un qui parle sans fin."""
    scene = WakeScene("Hi Iris.")
    scene.wake.start()
    fan = _sound(20, 0.0045)
    voice = numpy.frombuffer(fan, numpy.float32).copy()
    at = int(17 * SAMPLE_RATE)
    voice[at : at + SAMPLE_RATE] += numpy.frombuffer(_sound(1, 0.1), numpy.float32)
    scene.microphone.hear(*[SILENCE] * 5, *_pieces(voice.tobytes()))
    _wait(lambda: bool(scene.said))
    assert len(scene.ear.written) == 1
    scene.wake.stop()


@pytest.mark.usefixtures("quiet_threads")
def test_iris_knows_when_someone_is_speaking() -> None:
    """Du premier mot jusqu'à la phrase écrite."""
    scene = WakeScene("Stop.")
    scene.wake.start()
    scene.go_until(WakeState.LISTENING)
    scene.microphone.hear(SILENCE)
    QCoreApplication.processEvents()
    assert not scene.wake.is_hearing
    scene.microphone.hear(SPEECH)
    _wait(lambda: scene.wake.is_hearing)
    assert scene.said == []
    scene.microphone.hear(SILENCE)
    _wait(lambda: not scene.wake.is_hearing)
    # La phrase est arrivée avant.
    assert scene.said == ["Stop."]
    scene.microphone.hear(SPEECH)
    _wait(lambda: scene.wake.is_hearing)
    scene.wake.stop()
    assert not scene.wake.is_hearing


@pytest.mark.usefixtures("quiet_threads")
def test_a_word_said_while_the_ear_writes_is_not_missed() -> None:
    """« Stop » attend derrière la phrase d'avant : entre les deux, personne ne s'est tu."""
    scene, is_queued = WakeScene("Il fait beau.", "Stop."), Event()
    write_down = scene.ear.write_down

    def slowly(sounds: list[bytes]) -> list[str]:
        assert not sounds or is_queued.wait(5)
        return write_down(sounds)

    scene.ear.write_down = slowly  # type: ignore[method-assign]
    heard = list[bool]()
    scene.wake._heard.connect(lambda _sound, is_hearing: heard.append(is_hearing))
    scene.wake.start()
    scene.microphone.hear(SILENCE, SPEECH, SILENCE, SPEECH, SILENCE)
    is_queued.set()
    # `heard` est prévenu après `is_hearing` : attendre celui-ci ne suffit pas.
    _wait(lambda: len(scene.said) == 2 and heard[-1:] == [False])
    assert heard == [True, False]
    scene.wake.stop()


@pytest.mark.usefixtures("quiet_threads")
def test_a_microphone_gone_quiet_is_taken_back() -> None:
    """Après une mise en veille, il n'envoie plus rien et ne signale aucune erreur."""
    scene = WakeScene()
    scene.wake.start()
    scene.go_until(WakeState.LISTENING)
    scene.microphone.hear(SILENCE)
    scene.wake._watch.timeout.emit()
    assert scene.wake.state is WakeState.LISTENING and scene.wake._watch.isActive()
    scene.wake._watch.timeout.emit()
    assert (scene.wake.state, scene.microphone.is_open) == (WakeState.NO_MICROPHONE, False)
    scene.wake._retry.timeout.emit()
    scene.go_until(WakeState.LISTENING)
    scene.wake.stop()
    assert not scene.wake._watch.isActive()


def _pieces(sound: bytes) -> list[bytes]:
    """Le son par dixièmes de seconde, comme le donne un micro."""
    step = BYTES_PER_S // 10
    return [sound[at : at + step] for at in range(0, len(sound), step)]


@pytest.mark.usefixtures("quiet_threads")
def test_nothing_is_said_once_the_microphone_is_closed() -> None:
    scene = WakeScene("Hi Iris.")
    scene.wake.start()
    scene.go_until(WakeState.LISTENING)
    scene.microphone.hear(SILENCE, SPEECH, SILENCE)
    scene.wake.stop()
    _wait(lambda: scene.ear.rested == 1)
    QCoreApplication.processEvents()
    assert scene.said == []


@pytest.mark.usefixtures("quiet_threads")
def test_a_lost_microphone_is_taken_back() -> None:
    scene = WakeScene()
    scene.microphone.is_missing = True
    scene.wake.start()
    assert scene.wake.state is WakeState.NO_MICROPHONE
    scene.microphone.is_missing = False
    scene.wake._retry.timeout.emit()
    scene.go_until(WakeState.LISTENING)
    # Débranché en route.
    scene.microphone.sinks[-1].end(failed=True)
    scene.go_until(WakeState.NO_MICROPHONE)
    assert scene.wake._retry.isActive()
    scene.wake.stop()
    assert not scene.wake._retry.isActive()


@pytest.mark.usefixtures("quiet_threads")
def test_a_broken_ear_closes_the_microphone() -> None:
    scene = WakeScene(EarError("MemoryError"))
    scene.wake.start()
    scene.microphone.hear(SILENCE, SPEECH, SILENCE)
    scene.go_until(WakeState.FAILED)
    assert not scene.microphone.is_open


def test_without_its_ear_iris_does_not_open_the_microphone() -> None:
    scene = WakeScene()
    scene.ear.is_installed = False
    scene.wake.start()
    assert (scene.wake.state, scene.microphone.sinks) == (WakeState.NO_EAR, [])


def test_an_ear_in_use_stays_in_memory(tmp_path: Path) -> None:
    ear = Ear(tmp_path)
    ear._model = object()  # type: ignore[assignment]
    ear.awake_for |= {"wake-word", "ai-call"}
    ear.rest()
    # L'un s'arrête, l'autre s'en sert encore.
    ear.awake_for.discard("wake-word")
    ear.rest()
    assert ear.is_awake
    ear.awake_for.clear()
    ear.rest()
    assert not ear.is_awake


# ─── De la phrase à l'appel ───────────────────────────────────────────────────


class FakeWake(QObject):
    """« Hi Iris » sans micro : le test dit lui-même les phrases."""

    changed = Signal()
    said = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.state, self.is_hearing = WakeState.OFF, False

    def start(self) -> None:
        self.state = WakeState.LISTENING

    def stop(self) -> None:
        self.state = WakeState.OFF


class FakePhone(QObject):
    """L'appli d'appels : le test dit quand elle répond."""

    finished = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self.stopped = 0

    def stop(self) -> None:
        self.stopped += 1


class Scene:
    """Le module, l'écoute et la carte. Rien ne s'affiche."""

    def __init__(
        self,
        folder: Path,
        *contacts: Contact,
        is_direct: bool = True,
        is_on: bool = True,
        keypad: FakeKeypad | None = None,
    ) -> None:
        """`keypad` : le vrai `PhoneLink`, relié comme dans l'app, devant ce clavier d'appel."""
        self.voice = FakeVoice()
        self.bench = ActionsBench(folder, contacts=contacts or PEOPLE, voice=self.voice)
        self.wake = FakeWake()
        self.hands_free = HandsFree(
            self.bench.actions,
            self.wake,  # type: ignore[arg-type]
            self.bench.consents,
            phone=self._phone(keypad) if is_direct else None,
        )
        self.hands_free.set_on(is_on)

    def _phone(self, keypad: FakeKeypad | None) -> FakePhone | PhoneLink:
        self.phone = FakePhone()
        if keypad is None:
            return self.phone
        link, open_link = PhoneLink(open_keypad=lambda: keypad), self.bench.desktop.open

        def open_and_call(address: str) -> bool:
            link.call(address.removeprefix("tel:"))
            return open_link(address)

        self.bench.desktop.open = open_and_call  # type: ignore[method-assign]
        return link

    def say(self, sentence: str) -> None:
        self.wake.said.emit(sentence)

    @property
    def card(self) -> str:
        """Ce que dit la carte, vide si elle est fermée."""
        card = self.hands_free._card
        if card is None or card.isHidden():
            return ""
        told = " | ".join(label.text() for label in card.findChildren(QLabel) if label.text())
        return _plain_spaces(told)

    @property
    def buttons(self) -> dict[str, QPushButton]:
        card = self.hands_free._card
        assert isinstance(card, CornerCard)
        body = card._body
        assert body is not None
        return {_plain_spaces(one.text()): one for one in body.findChildren(QPushButton)}

    def wait_before_call(self) -> None:
        """Laisse passer le temps d'annuler."""
        timer = self.hands_free._before_call
        if timer.isActive():
            timer.stop()
            timer.timeout.emit()

    @property
    def called(self) -> list[str]:
        return self.bench.desktop.opened


def _plain_spaces(text: str) -> str:
    """L'écran colle « ? » et les guillemets au mot voisin, par une espace insécable."""
    return text.replace("\u00a0", " ").replace("\u202f", " ")


@pytest.fixture(autouse=True)
def in_french() -> Iterator[None]:
    translator.set_language(DEFAULT_LANGUAGE)
    yield
    translator.set_language(DEFAULT_LANGUAGE)


def test_one_sentence_makes_the_call(tmp_path: Path) -> None:
    """Le cahier des charges de Gaston (2026-12-31) : une phrase, et l'appel part."""
    scene = Scene(tmp_path)
    scene.say("Airis, appel martial.")
    assert "J'appelle Martial Dupont" in scene.card
    assert scene.called == []
    assert scene.hands_free._before_call.interval() == hands_free_module.BEFORE_CALL_MS
    scene.wait_before_call()
    assert scene.called == [f"tel:{NUMBER}"]
    # L'appli s'ouvre : l'appel peut encore s'arrêter.
    assert "Annuler" in scene.buttons and scene.bench.actions.history == ()
    scene.phone.finished.emit(True)
    assert scene.card == ""
    assert [past.title for past in scene.bench.actions.history] == ["Appel à Martial Dupont"]
    # Rien d'autre à faire : pas de fiche, et rien n'est parti à l'IA.
    assert (scene.bench.shown, scene.bench.ai.asked) == ((), [])


def test_a_name_badly_heard_is_proposed_first(tmp_path: Path) -> None:
    """« Si Iris ne comprend pas le nom, il propose le plus probable. »"""
    scene = Scene(tmp_path)
    scene.say("Hi Iris, call Marshall.")
    assert "Appeler Martial Dupont ?" in scene.card
    scene.wait_before_call()
    assert scene.called == []
    scene.buttons["Martial Dupont"].click()
    scene.wait_before_call()
    assert scene.called == [f"tel:{NUMBER}"]


@pytest.mark.parametrize(
    ("answer", "called"),
    [("Oui.", True), ("Oui, vas-y", True), ("Non.", False), ("Hi Iris, annule", False)],
)
def test_the_proposal_is_answered_aloud(tmp_path: Path, answer: str, called: bool) -> None:
    scene = Scene(tmp_path)
    scene.say("Hi Iris, call Marshall.")
    scene.say(answer)
    scene.wait_before_call()
    assert bool(scene.called) is called
    assert bool(scene.card) is called


STOPS: dict[str, Callable[[Scene], None]] = {
    "stop": lambda scene: scene.say("Stop !"),
    "annule": lambda scene: scene.say("Hi Iris, annule"),
    "un clic": lambda scene: scene.buttons["Annuler"].click(),
    "le réglage": lambda scene: scene.hands_free.set_on(False),
    "le module": lambda scene: scene.bench.actions.set_enabled(False),
    "Iris se ferme": lambda scene: scene.hands_free.stop(),
}


@pytest.mark.parametrize("how", STOPS)
def test_the_call_still_stops_while_the_app_opens(tmp_path: Path, how: str) -> None:
    """La carte reste jusqu'à ce que l'appel parte vraiment, et l'arrêter l'arrête."""
    keypad = FakeKeypad(waits=10**6)
    scene = Scene(tmp_path, keypad=keypad)
    scene.say("Hi Iris, appelle Martial")
    scene.wait_before_call()
    _wait(lambda: keypad.waits < 10**6)
    assert "J'appelle Martial Dupont" in scene.card
    STOPS[how](scene)
    keypad.waits = 0
    _wait_thread("phone-link")
    QCoreApplication.processEvents()
    assert (keypad.called, scene.card, scene.bench.actions.history) == ([], "", ())


def test_the_whole_way_to_the_call(tmp_path: Path) -> None:
    keypad = FakeKeypad(waits=3)
    scene = Scene(tmp_path, keypad=keypad)
    scene.say("Hi Iris, appelle Martial")
    scene.wait_before_call()
    _wait(lambda: not scene.card)
    assert (keypad.called, len(scene.bench.actions.history)) == ([NUMBER], 1)


def test_changing_ones_mind_calls_only_the_second_person(tmp_path: Path) -> None:
    keypad = FakeKeypad(waits=10**6)
    scene = Scene(tmp_path, keypad=keypad)
    scene.say("Hi Iris, appelle Martial")
    scene.wait_before_call()
    _wait(lambda: keypad.waits < 10**6)
    scene.say("Hi Iris, appelle maman")
    keypad.waits = 0
    _wait_thread("phone-link")
    QCoreApplication.processEvents()
    assert keypad.called == [] and "J'appelle Maman" in scene.card
    keypad.shown = [NUMBER, NUMBER, MAMAN.phone]
    scene.wait_before_call()
    _wait(lambda: not scene.card)
    assert keypad.called == [MAMAN.phone]


def test_a_spoken_call_replaces_one_asked_by_a_click(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    before = scene.phone.stopped
    scene.say("Hi Iris, appelle Martial")
    assert scene.phone.stopped > before


def test_a_stop_while_the_app_is_being_opened(tmp_path: Path) -> None:
    """Ouvrir un lien peut laisser passer un clic."""
    scene = Scene(tmp_path)
    scene.say("Hi Iris, appelle Martial")
    scene.bench.desktop.while_opening = scene.buttons["Annuler"].click
    before = scene.phone.stopped
    scene.wait_before_call()
    # Une fois au clic, une fois après : l'appel n'était pas encore demandé au clic.
    assert (scene.phone.stopped - before, scene.card) == (2, "")


def test_iris_does_not_call_while_someone_speaks(tmp_path: Path) -> None:
    """« Stop » dit à la dernière seconde n'est pas encore écrit."""
    scene = Scene(tmp_path)
    scene.say("Hi Iris, appelle Martial")
    scene.wake.is_hearing = True
    scene.wait_before_call()
    assert scene.called == [] and scene.hands_free._before_call.isActive()
    scene.say("Stop")
    scene.wake.is_hearing = False
    scene.wait_before_call()
    assert scene.called == []
    # Une télévision ne se tait jamais : l'appel finit par partir.
    scene.say("Hi Iris, appelle Martial")
    scene.wake.is_hearing = True
    for _ in range(100):
        scene.wait_before_call()
    assert scene.called == [f"tel:{NUMBER}"]


def test_a_withdrawn_agreement_stops_everything(tmp_path: Path) -> None:
    """Retiré ailleurs que par le réglage : il est relu à chaque phrase, et avant d'appeler."""
    consent = ConsentFeature.HANDS_FREE_MICROPHONE
    scene = Scene(tmp_path)
    scene.say("Hi Iris, appelle Martial")
    scene.bench.consents.set_consent(consent, granted=False)
    scene.wait_before_call()
    assert (scene.called, scene.card, scene.wake.state) == ([], "", WakeState.OFF)
    scene.hands_free.set_on(True)
    scene.bench.consents.set_consent(consent, granted=False)
    scene.say("Hi Iris, appelle Martial")
    assert (scene.card, scene.wake.state) == ("", WakeState.OFF)


@pytest.mark.parametrize("words", ["Stop !", "Non", "Annule.", "Hi Iris, stop"])
def test_a_word_stops_the_call(tmp_path: Path, words: str) -> None:
    scene = Scene(tmp_path)
    scene.say("Hi Iris, appelle Martial")
    scene.say("Il fait beau.")
    assert scene.hands_free._before_call.isActive()
    scene.say(words)
    assert not scene.hands_free._before_call.isActive()
    assert (scene.card, scene.called) == ("", [])


def test_a_click_stops_the_call(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    scene.say("Hi Iris, appelle Martial")
    scene.buttons["Annuler"].click()
    scene.wait_before_call()
    assert (scene.card, scene.called) == ("", [])


def test_two_namesakes_are_told_apart(tmp_path: Path) -> None:
    others = [Contact("Thomas", f"+3361234567{n}", source=f"compte{n}") for n in (1, 2)]
    scene = Scene(tmp_path, *others)
    scene.say("Hi Iris, appelle Thomas")
    assert "Qui veux-tu appeler ?" in scene.card
    assert {"Thomas · +33612345671", "Thomas · +33612345672"} <= set(scene.buttons)
    scene.buttons["Thomas · +33612345672"].click()
    scene.wait_before_call()
    assert scene.called == ["tel:+33612345672"]


@pytest.mark.parametrize(
    ("answer", "called"),
    [
        ("Thomas Petit.", True),
        ("Oui, Thomas Petit.", True),
        ("Appelle Thomas Petit", True),
        ("Hi Iris, appelle Thomas Petit", True),
        ("Oui.", False),
        ("Thomas", False),
    ],
)
def test_one_of_several_is_chosen_by_its_name(tmp_path: Path, answer: str, called: bool) -> None:
    """« Oui » ne dit pas lequel."""
    petit, roy = Contact("Thomas Petit", "+33612345671"), Contact("Thomas Roy", "+33612345672")
    scene = Scene(tmp_path, petit, roy)
    scene.say("Hi Iris, appelle Thomas")
    scene.say(answer)
    scene.wait_before_call()
    assert scene.called == (["tel:+33612345671"] if called else [])


def test_iris_says_how_many_share_a_first_name(tmp_path: Path) -> None:
    names = ("Adam", "Bernard", "Colin", "Petit")
    maries = [Contact(f"Marie {name}", f"+3361234567{n}") for n, name in enumerate(names)]
    scene = Scene(tmp_path, *maries)
    scene.say("Hi Iris, appelle Marie")
    assert "4 contacts portent ce nom" in scene.card
    assert "Marie Petit" not in scene.buttons
    scene.say("Marie Petit")
    scene.wait_before_call()
    assert scene.called == ["tel:+33612345673"]


def test_a_new_request_is_searched_in_all_the_contacts(tmp_path: Path) -> None:
    """Marc Adam est proposé, mais « appelle Marc » peut aussi vouloir dire Marc Zola."""
    adam, zola = Contact("Marc Adam", "+33612345671"), Contact("Marc Zola", "+33612345672")
    scene = Scene(tmp_path, adam, zola)
    scene.say("Hi Iris, appelle Marc Adan")
    assert "Appeler Marc Adam ?" in scene.card
    scene.say("Hi Iris, appelle Marc")
    assert "Qui veux-tu appeler ?" in scene.card


def test_someone_known_without_a_number_is_not_said_unknown(tmp_path: Path) -> None:
    lea, leo = Contact("Léa Petit", email="lea@example.com"), Contact("Léo Petit", NUMBER)
    scene = Scene(tmp_path, lea, leo)
    scene.say("Hi Iris, appelle Léa Petit")
    assert "« Léa Petit » n'a pas de numéro" in scene.card
    # Le nom est sûr : personne d'autre n'est proposé.
    assert "Léo" not in scene.card and "Léo Petit" not in scene.buttons


@pytest.mark.parametrize(
    ("status", "is_told"), [("absent", True), ("connected", False), ("expired", False)]
)
def test_an_unknown_name_says_how_to_bring_the_contacts(
    tmp_path: Path, status: str, is_told: bool
) -> None:
    """Gaston ne veut pas écrire ses contacts lui-même : ils viennent de son compte."""
    scene = Scene(tmp_path)
    account = ContactAccount(ContactSource.GOOGLE, ContactAccountStatus(status))
    scene.bench.actions._accounts = Mock(accounts=lambda: (account,))
    scene.say("Hi Iris, appelle le plombier")
    assert ("Connecte ton compte Google ou iCloud" in scene.card) is is_told
    assert "ajoute son numéro" in scene.card.lower()


def test_a_long_shared_name_leaves_room_for_the_number(tmp_path: Path) -> None:
    name = "Jean-Christophe de la Rochefoucauld-Montbel"
    scene = Scene(tmp_path, *[Contact(name, f"+3361234567{n}") for n in (1, 2)])
    scene.say(f"Hi Iris, appelle {name}")
    first, second, *_ = scene.buttons
    assert first.endswith("… · +33612345671") and second.endswith("… · +33612345672")


def test_an_unknown_name_calls_nobody(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    scene.say("Hi Iris, appelle le plombier")
    assert "« le plombier » n'est pas dans tes contacts" in scene.card
    # Personne n'est proposé : un « oui » entendu ensuite n'appelle pas.
    scene.say("oui")
    scene.wait_before_call()
    assert scene.called == []


def test_iris_waits_for_the_name_after_its_own(tmp_path: Path) -> None:
    """« Hi Iris », une pause, puis « appelle Martial »."""
    scene = Scene(tmp_path)
    scene.say("Appelle Martial.")
    assert scene.card == ""
    scene.say("Hi Iris.")
    assert "Je t'écoute" in scene.card
    scene.say("Appelle Martial.")
    assert "J'appelle Martial Dupont" in scene.card


def test_a_sentence_that_is_not_a_call(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    scene.say("Iris est une jolie fleur.")
    assert scene.card == ""
    scene.say("Hi Iris")
    scene.say("Quel temps fait-il ?")
    assert "Je n'ai pas compris" in scene.card
    # Elle n'attend plus : la conversation qui suit ne la regarde pas.
    scene.say("Appelle Martial.")
    assert not scene.hands_free._before_call.isActive()


def test_iris_does_not_listen_to_a_dictated_request(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    scene.voice.state = VoiceState.LISTENING
    scene.say("Hi Iris, appelle Martial")
    assert scene.card == ""


def test_the_card_closes_by_itself(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    scene.say("Hi Iris")
    scene.hands_free._until_closed.timeout.emit()
    assert scene.card == ""
    scene.say("Appelle Martial.")
    assert not scene.hands_free._before_call.isActive()


def test_the_person_finishes_when_iris_cannot(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    scene.say("Hi Iris, appelle Martial")
    scene.wait_before_call()
    scene.phone.finished.emit(False)
    assert "À toi de lancer l'appel" in scene.card
    # Il n'est pas parti : l'historique ne dit pas le contraire.
    assert scene.bench.actions.history == ()
    # Un appel demandé d'un clic, sur une fiche qui a déjà son historique.
    scene.phone.finished.emit(True)
    assert (scene.card, scene.bench.actions.history) == ("", ())
    scene.phone.finished.emit(False)
    assert "À toi de lancer l'appel" in scene.card
    # Mac et Linux : l'appli du système demande toujours de valider.
    (tmp_path / "mac").mkdir()
    other = Scene(tmp_path / "mac", is_direct=False)
    other.say("Hi Iris, appelle Martial")
    other.wait_before_call()
    assert "À toi de lancer l'appel" in other.card
    assert len(other.bench.actions.history) == 1


def test_iris_says_when_no_app_can_call(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    scene.bench.desktop.can_open = False
    scene.say("Hi Iris, appelle Martial")
    scene.wait_before_call()
    assert "L'appel n'est pas parti" in scene.card
    assert scene.bench.actions.history == ()


def test_only_a_contact_can_be_called_this_way(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    assert not scene.bench.actions.call(Contact("Martial Dupont", "+33899000000"))
    # Retiré du carnet pendant les trois secondes.
    scene.say("Hi Iris, appelle Martial")
    scene.bench.notebook.contacts = ()
    scene.wait_before_call()
    assert scene.called == [] and "n'est pas dans tes contacts" in scene.card


def test_a_number_changed_meanwhile_is_announced_again(tmp_path: Path) -> None:
    scene = Scene(tmp_path)
    scene.say("Hi Iris, appelle Martial")
    scene.bench.notebook.contacts = (Contact(MARTIAL.name, "+33699999999"),)
    scene.wait_before_call()
    assert scene.called == [] and "J'appelle Martial Dupont" in scene.card
    scene.wait_before_call()
    assert scene.called == ["tel:+33699999999"]


def test_the_microphone_is_closed_until_the_person_asks(tmp_path: Path) -> None:
    scene = Scene(tmp_path, is_on=False)
    scene.hands_free.start()
    assert (scene.hands_free.is_on, scene.wake.state) == (False, WakeState.OFF)
    scene.hands_free.set_on(True)
    assert scene.hands_free.state is WakeState.LISTENING
    # Retenu au lancement suivant.
    assert Scene(tmp_path).hands_free.is_on
    # Module éteint, micro fermé, et rien ne part. Le réglage revient avec lui.
    scene.say("Hi Iris, appelle Martial")
    scene.bench.actions.set_enabled(False)
    assert (scene.wake.state, scene.card) == (WakeState.OFF, "")
    scene.wait_before_call()
    assert scene.called == []
    scene.bench.actions.set_enabled(True)
    assert scene.wake.state is WakeState.LISTENING
    scene.hands_free.stop()
    assert (scene.wake.state, scene.hands_free.is_on) == (WakeState.OFF, True)


def test_the_card_exists_in_english(tmp_path: Path) -> None:
    assert set(CARD_TEXTS) - set(_EN_TRANSLATIONS) == set()
    translator.set_language("en")
    scene = Scene(tmp_path)
    scene.say("Hi Iris, call Marshall.")
    assert "Call Martial Dupont?" in scene.card


def test_hi_iris_is_silent_while_iris_is_on_the_phone(tmp_path: Path) -> None:
    """Son micro est celui de l'appel, et l'appli d'appels ne sert qu'à un appel à la fois."""
    scene, talker = Scene(tmp_path), FakeTalker()
    actions = scene.bench.actions
    actions.attach_talker(talker)
    assert actions.set_booking_name("Ada")
    scene.say("Hi Iris.")
    assert scene.card and scene.wake.state is not WakeState.OFF
    message = Message("Martial", way=Way.PHONE, phone=NUMBER, to_say="Demander s'il vient")
    scene.bench.confirm(message)
    assert (scene.wake.state, scene.card, scene.phone.stopped) == (WakeState.OFF, "", 0)
    # L'appli répond : cela regarde l'appel d'Iris.
    scene.phone.finished.emit(False)
    assert scene.card == ""
    talker.end(CallEnd.DONE)
    assert scene.wake.state is not WakeState.OFF
