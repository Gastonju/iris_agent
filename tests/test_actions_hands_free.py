"""« Hi Iris, appelle Martial ». Aucun micro, aucune appli et aucun appel : tout est imité."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from threading import Event, Thread

import numpy
import pytest
from PySide6.QtCore import QCoreApplication, QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLabel, QPushButton

from modules.autonomous_actions import hands_free as hands_free_module
from modules.autonomous_actions.adapters.desktop import QtDesktop
from modules.autonomous_actions.adapters.phone_link import AppNotReady, PhoneLink, place_call
from modules.autonomous_actions.hands_free import CARD_TEXTS, HandsFree
from modules.autonomous_actions.use_cases.recipient import MAX_CHOICES, closest, to_call
from modules.autonomous_actions.use_cases.spoken_call import after_wake_word, who_to_call
from modules.autonomous_actions.wake_word import WakeWord
from shared.actions import MAX_CONTACTS, Contact
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher.actions_controls import VoiceState, WakeState
from shared.page_corner.corner_card import CornerCard
from shared.voice.ear import SAMPLE_RATE, Ear, EarError
from shared.voice.microphone import SoundSink
from tests._actions import ActionsBench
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
    "words", ["est une jolie fleur.", "réserve une table", "rappelle-moi le pain", "appelle", ""]
)
def test_another_request_calls_nobody(words: str) -> None:
    assert who_to_call(words) == ""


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
    ],
)
def test_the_most_likely_contact_comes_first(heard: str, meant: Contact) -> None:
    found = closest(heard, PEOPLE)
    assert found == (meant,)


def test_several_likely_contacts_are_all_proposed() -> None:
    """Aucun ne se détache : trois au plus, et la personne choisit."""
    crowd = [Contact(f"Mari{letter}", f"+3366666666{n}") for n, letter in enumerate("abklo")]
    assert len(closest("Marin", crowd)) == MAX_CHOICES


@pytest.mark.parametrize("heard", ["Kevin", "le plombier", "Joséphine", "", "…"])
def test_nobody_is_proposed_when_nothing_is_close(heard: str) -> None:
    assert closest(heard, PEOPLE) == ()


def test_a_whole_phone_book_is_searched_quickly() -> None:
    crowd = tuple(
        Contact(f"{PEOPLE[n % 4].name} {n}", f"+3361{n:07d}") for n in range(MAX_CONTACTS)
    )
    start = time.perf_counter()
    assert closest("Marshall", crowd)
    # Mesuré : 0,15 s. Large, pour un PC chargé.
    assert time.perf_counter() - start < 3


# ─── « Mobile connecté » ──────────────────────────────────────────────────────


class FakeKeypad:
    """Le clavier d'appel, tel que l'appli le montre."""

    def __init__(self, shown: str = "", *, waits: int = 0) -> None:
        self.shown, self.waits = shown, waits
        self.is_lit = True
        self.called: list[str] = []
        self.written: list[str] = []
        self.on_write: Callable[[str], str] = lambda number: number

    def number(self) -> str:
        if self.waits:
            self.waits -= 1
            raise AppNotReady
        return self.shown

    def write(self, number: str) -> None:
        self.written.append(number)
        self.shown = self.on_write(number)

    def press_call(self) -> bool:
        if self.is_lit:
            self.called.append(self.shown)
        return self.is_lit


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("modules.autonomous_actions.adapters.phone_link._RETRY_S", 0.001)


def test_iris_writes_the_number_and_calls() -> None:
    keypad = FakeKeypad(waits=3)
    assert place_call(keypad, NUMBER, Event(), timeout_s=5)
    assert (keypad.written, keypad.called) == ([NUMBER], [NUMBER])


@pytest.mark.parametrize("shown", ["+33 6 12 34 56 78", "06 12 34 56 78", NUMBER])
def test_a_number_already_there_is_kept(shown: str) -> None:
    """Le lien l'a peut-être déjà écrit, à la façon de l'appli."""
    keypad = FakeKeypad(shown)
    assert place_call(keypad, NUMBER, Event(), timeout_s=5)
    assert (keypad.written, keypad.called) == ([], [shown])


@pytest.mark.parametrize("shown", ["+33 6 99 99 99 99", "0612345", "12345678", "36"])
def test_another_number_is_replaced_first(shown: str) -> None:
    keypad = FakeKeypad(shown)
    assert place_call(keypad, NUMBER, Event(), timeout_s=5)
    assert keypad.called == [NUMBER]


def test_iris_never_calls_another_number() -> None:
    """L'appli garde le numéro d'avant, quoi qu'on y écrive."""
    keypad = FakeKeypad("+33699999999")
    keypad.on_write = lambda _number: "+33699999999"
    assert not place_call(keypad, NUMBER, Event(), timeout_s=0.1)
    assert keypad.called == []


def test_a_short_number_must_be_the_same() -> None:
    keypad = FakeKeypad("0800003631")
    assert place_call(keypad, "3631", Event(), timeout_s=5)
    assert keypad.called == ["3631"]


def test_iris_gives_up_when_the_button_stays_off() -> None:
    keypad = FakeKeypad()
    keypad.is_lit = False
    assert not place_call(keypad, NUMBER, Event(), timeout_s=0.1)
    assert keypad.called == []


def test_a_cancelled_call_does_not_start() -> None:
    keypad, cancelled = FakeKeypad(), Event()
    cancelled.set()
    assert not place_call(keypad, NUMBER, cancelled, timeout_s=5)
    assert (keypad.written, keypad.called) == ([], [])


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
        self.is_installed, self.stays_awake = True, False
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

    def __init__(self, *said: str | Exception) -> None:
        self.ear, self.microphone = FakeEar(*said), FakeMicrophone()
        self.wake = WakeWord(self.ear, microphone=self.microphone)  # type: ignore[arg-type]
        self.said: list[str] = []
        self.wake.said.connect(self.said.append)

    def go_until(self, state: WakeState) -> None:
        _wait(lambda: self.wake.state is state)


@pytest.fixture
def quiet_threads() -> Iterator[None]:
    yield
    end = time.monotonic() + 5
    while any(one.name in ("wake-word", "ear-rest") for one in _threads()):
        assert time.monotonic() < end, "l'écoute ne s'arrête pas"
        time.sleep(0.005)


def _threads() -> list[Thread]:
    import threading

    return threading.enumerate()


@pytest.mark.usefixtures("quiet_threads")
def test_each_short_sentence_is_written_down(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    scene = WakeScene("Hi Iris, appelle Martial.", "Il fait beau.")
    scene.wake.start()
    scene.go_until(WakeState.LISTENING)
    assert scene.ear.stays_awake
    scene.microphone.hear(SILENCE, SPEECH, SILENCE, SPEECH, SILENCE)
    _wait(lambda: len(scene.said) == 2)
    assert scene.said == ["Hi Iris, appelle Martial.", "Il fait beau."]
    scene.wake.stop()
    assert (scene.wake.state, scene.microphone.is_open) == (WakeState.OFF, False)
    assert not scene.ear.stays_awake
    _wait(lambda: scene.ear.rested == 1)
    # Ce qui se dit dans la pièce n'est noté nulle part.
    assert "Martial" not in caplog.text
    assert "beau" not in caplog.text


@pytest.mark.usefixtures("quiet_threads")
def test_a_long_speech_is_never_written_down() -> None:
    """Une vidéo, un cours : ni son début, ni sa fin."""
    scene = WakeScene("Hi Iris.")
    scene.wake.start()
    scene.microphone.hear(SILENCE, *[SPEECH] * 9, SILENCE, SPEECH, SILENCE)
    _wait(lambda: bool(scene.said))
    assert (scene.said, len(scene.ear.written)) == (["Hi Iris."], 1)
    scene.wake.stop()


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
    ear.stays_awake = True
    ear.rest()
    assert ear.is_awake
    ear.stays_awake = False
    ear.rest()
    assert not ear.is_awake


# ─── De la phrase à l'appel ───────────────────────────────────────────────────


class FakeWake(QObject):
    """« Hi Iris » sans micro : le test dit lui-même les phrases."""

    changed = Signal()
    said = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.state = WakeState.OFF

    def start(self) -> None:
        self.state = WakeState.LISTENING

    def stop(self) -> None:
        self.state = WakeState.OFF


class Scene:
    """Le module, l'écoute et la carte. Rien ne s'affiche."""

    def __init__(
        self, folder: Path, *contacts: Contact, is_direct: bool = True, is_on: bool = True
    ) -> None:
        self.voice = FakeVoice()
        self.bench = ActionsBench(folder, contacts=contacts or PEOPLE, voice=self.voice)
        self.wake = FakeWake()
        self.hands_free = HandsFree(
            self.bench.actions,
            self.wake,  # type: ignore[arg-type]
            self.bench.consents,
            is_direct=is_direct,
        )
        self.hands_free.set_on(is_on)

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
    assert scene.card == ""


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
    [("Thomas Petit.", True), ("Appelle Thomas Petit", True), ("Oui.", False), ("Thomas", False)],
)
def test_one_of_several_is_chosen_by_its_name(tmp_path: Path, answer: str, called: bool) -> None:
    """« Oui » ne dit pas lequel."""
    petit, roy = Contact("Thomas Petit", "+33612345671"), Contact("Thomas Roy", "+33612345672")
    scene = Scene(tmp_path, petit, roy)
    scene.say("Hi Iris, appelle Thomas")
    scene.say(answer)
    scene.wait_before_call()
    assert scene.called == (["tel:+33612345671"] if called else [])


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
    scene.hands_free.on_call_finished(True)
    assert scene.card == ""
    scene.hands_free.on_call_finished(False)
    assert "À toi de lancer l'appel" in scene.card
    # Mac et Linux : l'appli du système demande toujours de valider.
    (tmp_path / "mac").mkdir()
    other = Scene(tmp_path / "mac", is_direct=False)
    other.say("Hi Iris, appelle Martial")
    other.wait_before_call()
    assert "À toi de lancer l'appel" in other.card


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
    assert scene.called == []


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
