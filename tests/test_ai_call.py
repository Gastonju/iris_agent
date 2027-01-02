"""Un appel où Iris parle : le micro coupé puis rendu, la carte, et qui raccroche."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from threading import Event

import pytest
from PySide6.QtCore import QCoreApplication, QObject, Signal
from PySide6.QtWidgets import QLabel, QPushButton

from modules.autonomous_actions import ai_call as ai_call_module
from modules.autonomous_actions.ai_call import CARD_TEXTS, AiCall
from modules.autonomous_actions.use_cases.call_talk import Errand, Reply, Turn
from modules.autonomous_actions.use_cases.hold_call import CallEnd, CallResult
from shared.i18n import translator
from shared.i18n.translator import _EN_TRANSLATIONS, DEFAULT_LANGUAGE
from shared.launcher.actions_controls import TalkNeed
from shared.voice.voice import VoiceError
from tests.test_hold_call import SILENCE, SPEECH

pytestmark = pytest.mark.usefixtures("qt_app")

ERRAND = Errand("demande s'il est {libre}", "Ada", "Thomas")
ASK, BYE = Reply("Êtes-vous {libre} ?"), Reply("Merci, au revoir.", True, "Libre {samedi}.")


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Sans les pauses, en français, et sans laisser un fil derrière."""
    monkeypatch.setattr(ai_call_module, "_GOODBYE_S", 0.0)
    monkeypatch.setattr(ai_call_module, "_MICROPHONE_BACK_MS", 0)
    translator.set_language(DEFAULT_LANGUAGE)
    yield
    translator.set_language(DEFAULT_LANGUAGE)
    _wait(lambda: not _calls())


def _calls() -> list[threading.Thread]:
    return [one for one in threading.enumerate() if one.name in ("ai-call", "hang-up")]


def _wait(condition: Callable[[], bool]) -> None:
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, "rien ne s'est passé"
        QCoreApplication.processEvents()
        time.sleep(0.002)


class FakeLine:
    """L'autre dit « Allô ? », puis « Oui. » après chaque phrase d'Iris."""

    def __init__(self) -> None:
        self.sounds = [SILENCE, SPEECH, SILENCE]
        self.is_closed = self.has_hung_up = self.is_broken = self.is_deaf = False
        self.said = 0

    def hear(self) -> bytes:
        if self.is_broken:
            raise OSError("Thomas")
        time.sleep(0.001)
        return self.sounds.pop(0) if self.sounds else SILENCE

    def forget(self, keep_s: float) -> None:
        del keep_s

    def play(self, sound: Iterator[bytes]) -> None:
        assert list(sound)
        self.said += 1
        self.sounds = [SILENCE, SPEECH, SILENCE]

    def is_over(self) -> bool:
        return self.has_hung_up

    def has_sound(self) -> bool:
        return not self.is_deaf

    def close(self) -> None:
        self.is_closed = True


class FakeDevices:
    """Le micro, la ligne et le bouton pour raccrocher : chaque geste se note."""

    def __init__(self) -> None:
        self.need: TalkNeed | None = None
        self.can_mute, self.has_button, self.is_busy = True, True, False
        self.is_muted = False
        # Le micro pas encore remis est débranché : Windows se sert d'un autre.
        self.is_unplugged = False
        # Combien d'essais pour rendre le micro échouent.
        self.refusals = 0
        self.line = FakeLine()
        self.done: list[str] = []

    def mute_microphone(self) -> None:
        if not self.can_mute:
            raise OSError
        if not self.is_muted:
            self.is_muted = True
            self.done.append("coupé")

    def give_microphone_back(self) -> bool:
        if not self.is_muted:
            return True
        if self.refusals:
            self.refusals -= 1
            return False
        self.is_muted = False
        self.done.append("rendu")
        return True

    def is_left_muted(self) -> bool:
        return self.is_muted and not self.is_unplugged

    def is_on_call(self) -> bool:
        return self.is_busy

    def open_line(self, stopped: Event) -> FakeLine:
        del stopped
        return self.line

    def hang_up(self) -> bool:
        self.done.append("raccroché")
        return self.has_button


class FakePhone(QObject):
    finished = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self.stopped, self.has_called = 0, False
        self.finished.connect(self._note)

    def _note(self, is_called: bool) -> None:
        self.has_called = is_called

    def stop(self) -> None:
        self.stopped += 1


class FakeEar:
    def __init__(self) -> None:
        self.is_installed, self.rested = True, 0
        self.awake_for: set[str] = set()
        self.words = ["Allô ?", "Oui."]

    def write_down(self, sounds: Sequence[bytes]) -> list[str]:
        assert self.awake_for == {"ai-call"}
        return [self.words.pop(0) for _ in sounds]

    def rest(self) -> None:
        self.rested += 1


class FakeVoice:
    """La voix ouverte pour un appel, et celle qui dit quelles langues sont là."""

    def __init__(self) -> None:
        self.languages = {"fr"}
        self.is_missing = self.is_open = False
        self.opened = 0
        self.said: list[str] = []

    def speaks(self, language: str) -> bool:
        return language in self.languages

    def open(self) -> None:
        if self.is_missing:
            raise VoiceError("Thomas")
        self.is_open = True
        self.opened += 1

    def say(self, text: str) -> Iterator[bytes]:
        self.said.append(text)
        yield b"son"

    def close(self) -> None:
        self.is_open = False


class Scene:
    """Un appel, sans son ni appli."""

    def __init__(self) -> None:
        self.devices, self.phone = FakeDevices(), FakePhone()
        self.ear, self.voice = FakeEar(), FakeVoice()
        # L'IA attend ici quand le test veut regarder l'appel.
        self.may_think = Event()
        self.may_think.set()
        self.replies = [ASK, BYE]
        self.is_app_there = True
        self.dialed = 0
        self.ends: list[CallResult] = []
        # La langue de l'IA, puis celle de la voix.
        self.languages: list[str] = []
        self.call = AiCall(
            self.devices,
            self.phone,
            self.ear,  # type: ignore[arg-type]
            self._create_think,
            voice=self.voice,  # type: ignore[arg-type]
            create_voice=self._create_voice,  # type: ignore[arg-type]
        )

    def _create_think(self, _errand: Errand, language: str) -> Callable[[Sequence[Turn]], Reply]:
        self.languages.append(language)
        return self._think

    def _create_voice(self, language: str) -> FakeVoice:
        self.languages.append(language)
        return self.voice

    def _think(self, _turns: Sequence[Turn]) -> Reply:
        assert self.may_think.wait(5)
        return self.replies.pop(0)

    def _dial(self) -> bool:
        # Le micro d'abord : l'autre ne doit jamais entendre la pièce.
        assert self.devices.done == ["coupé"]
        self.dialed += 1
        return self.is_app_there

    def start(self) -> None:
        self.call.start(ERRAND, self._dial, self.ends.append)

    def ring(self) -> None:
        """L'appel est lancé dans l'appli."""
        self.start()
        _wait(lambda: self.dialed == 1)
        self.phone.finished.emit(True)

    def talk(self) -> None:
        """Iris s'est présentée, et attend l'IA."""
        self.may_think.clear()
        self.ring()
        _wait(lambda: "Iris : Bonjour" in self.card)

    def end(self) -> CallResult:
        _wait(lambda: bool(self.ends))
        assert len(self.ends) == 1 and not self.call.is_busy
        _wait(lambda: self.ear.rested == 1)
        assert self.devices.line.is_closed and not self.voice.is_open
        assert not self.ear.awake_for
        return self.ends[0]

    @property
    def card(self) -> str:
        card = self.call._card
        if card is None or card.isHidden():
            return ""
        told = " | ".join(label.text() for label in card.findChildren(QLabel) if label.text())
        return told.replace("\u00a0", " ").replace("\u202f", " ")

    def click(self, name: str) -> None:
        card = self.call._card
        assert card is not None and card._body is not None
        buttons = {one.text(): one for one in card._body.findChildren(QPushButton)}
        buttons[name].click()


def test_iris_calls_talks_and_hangs_up(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    scene = Scene()
    scene.start()
    assert scene.call.is_busy and "Iris se prépare à appeler Thomas" in scene.card
    _wait(lambda: scene.dialed == 1)
    scene.phone.finished.emit(True)
    assert "Iris appelle Thomas" in scene.card
    assert scene.end() == CallResult(CallEnd.DONE, "Libre {samedi}.")
    # Le micro revient une fois l'appel fini, jamais avant.
    assert scene.devices.done == ["coupé", "raccroché", "rendu"]
    # Des accolades dites au téléphone ne font pas tomber la carte.
    assert "Appel à Thomas terminé" in scene.card and "Libre {samedi}." in scene.card
    assert "Thomas" not in caplog.text and "ibre" not in caplog.text


def test_the_card_follows_the_conversation() -> None:
    scene = Scene()
    scene.talk()
    assert "Iris parle à Thomas" in scene.card
    assert "Thomas : Allô ?" in scene.card and "Iris : Bonjour, j'appelle pour Ada." in scene.card
    scene.may_think.set()
    assert scene.end().end is CallEnd.DONE


def test_the_person_can_take_over() -> None:
    scene = Scene()
    scene.talk()
    scene.click("Reprendre la main")
    # Tout de suite, sans attendre l'IA.
    assert scene.devices.done == ["coupé", "rendu"] and "À toi de parler à Thomas" in scene.card
    assert scene.devices.line.is_closed
    said = len(scene.voice.said)
    scene.may_think.set()
    assert scene.end().end is CallEnd.TAKEN_OVER
    assert "raccroché" not in scene.devices.done and len(scene.voice.said) == said


def test_the_person_can_hang_up() -> None:
    scene = Scene()
    scene.talk()
    scene.click("Raccrocher")
    # L'IA n'a pas encore répondu : l'appel se termine quand même.
    _wait(lambda: "raccroché" in scene.devices.done)
    scene.may_think.set()
    assert scene.end().end is CallEnd.STOPPED
    assert scene.devices.done == ["coupé", "raccroché", "rendu"] and scene.card == ""


def test_nothing_leaves_once_cancelled() -> None:
    scene = Scene()
    scene.start()
    scene.click("Annuler")
    assert scene.end().end is CallEnd.STOPPED
    assert (scene.dialed, scene.phone.stopped) == (0, 1)
    assert "raccroché" not in scene.devices.done
    # Arrêtée avant d'avoir une voix : elle n'en ouvre pas.
    assert scene.voice.opened <= 1


def test_a_call_that_may_have_left_is_hung_up() -> None:
    """« Annuler », juste quand l'appli appuie sur « Appeler »."""
    scene = Scene()
    scene.start()
    _wait(lambda: scene.dialed == 1)
    scene.click("Annuler")
    # Trop tard : Iris n'écoute plus l'appli.
    scene.phone.finished.emit(True)
    assert scene.end().end is CallEnd.STOPPED
    assert "raccroché" in scene.devices.done and scene.voice.said == []


@pytest.mark.parametrize("has_called", [True, False])
def test_a_cancelled_call_that_goes_on_is_said(has_called: bool) -> None:
    """« Annuler » trop tard, et aucun bouton pour raccrocher : quelqu'un va peut-être décrocher."""
    scene = Scene()
    scene.devices.has_button = False
    scene.start()
    _wait(lambda: scene.dialed == 1)
    scene.phone.has_called = has_called
    scene.click("Annuler")
    assert scene.end().end is CallEnd.STOPPED
    assert ("Raccroche toi-même" in scene.card) is has_called


@pytest.mark.parametrize("is_pressed", [True, False])
def test_iris_never_hangs_up_a_call_she_did_not_start(is_pressed: bool) -> None:
    """Le bouton est resté introuvable, et la personne a appelé quelqu'un d'autre."""
    scene = Scene()
    scene.start()
    _wait(lambda: scene.dialed == 1)
    scene.phone.finished.disconnect(scene.phone._note)
    scene.phone.has_called = is_pressed
    scene.phone.finished.emit(False)
    assert scene.end().end is CallEnd.NOT_CALLED
    assert ("raccroché" in scene.devices.done) is is_pressed
    assert scene.devices.done[-1] == "rendu"


def test_an_app_that_never_answers_does_not_call_later(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_call_module, "_DIAL_TIMEOUT_S", 0.05)
    scene = Scene()
    scene.start()
    assert scene.end().end is CallEnd.NOT_CALLED
    assert scene.phone.stopped == 1
    # Sa réponse arrive après : l'appel n'est plus celui d'Iris.
    scene.phone.finished.emit(True)
    assert "L'appel n'est pas parti" in scene.card


def test_a_call_of_the_person_is_left_alone() -> None:
    scene = Scene()
    scene.devices.is_busy = True
    # Refusé avant d'ouvrir la ligne.
    scene.devices.line.is_closed = True
    scene.start()
    assert scene.end().end is CallEnd.ALREADY_ON_CALL
    assert scene.devices.done == [] and scene.dialed == 0
    assert "Un appel est déjà en cours" in scene.card


@pytest.mark.parametrize("cause", ["voix", "micro", "appli", "bouton"])
def test_a_call_that_does_not_leave(cause: str) -> None:
    scene = Scene()
    scene.voice.is_missing = cause == "voix"
    scene.devices.can_mute = cause != "micro"
    scene.is_app_there = cause != "appli"
    # Sans voix, la ligne ne s'ouvre pas.
    scene.devices.line.is_closed = cause == "voix"
    scene.start()
    if cause == "bouton":
        _wait(lambda: scene.dialed == 1)
        scene.phone.finished.emit(False)
    is_ready = cause in ("appli", "bouton")
    assert scene.end() == CallResult(CallEnd.NOT_CALLED if is_ready else CallEnd.NOT_READY)
    assert ("coupé" in scene.devices.done) is is_ready
    assert scene.devices.done[-1:] == (["rendu"] if is_ready else [])
    said = "L'appel n'est pas parti" if is_ready else "Personne n'a été appelé"
    assert said in scene.card and scene.voice.said == []


def test_when_iris_goes_deaf_the_person_carries_on(caplog: pytest.LogCaptureFixture) -> None:
    scene = Scene()
    scene.talk()
    scene.devices.line.is_broken = True
    scene.may_think.set()
    assert scene.end().end is CallEnd.BROKEN
    # L'appel dure encore : quelqu'un attend au bout du fil.
    assert scene.devices.done == ["coupé", "rendu"] and "continue toi-même" in scene.card
    assert "Thomas" not in caplog.text


@pytest.mark.parametrize("has_hung_up", [True, False])
def test_iris_says_when_she_cannot_hang_up(has_hung_up: bool) -> None:
    scene = Scene()
    scene.devices.has_button = False
    hang_up = scene.devices.hang_up

    def other_hangs_up() -> bool:
        # Après « au revoir », l'autre a souvent raccroché avant elle.
        scene.devices.line.has_hung_up = has_hung_up
        return hang_up()

    scene.devices.hang_up = other_hangs_up  # type: ignore[method-assign]
    scene.ring()
    assert scene.end().end is CallEnd.DONE
    assert ("Raccroche toi-même" in scene.card) is not has_hung_up


def test_closing_iris_hangs_up_first() -> None:
    scene = Scene()
    scene.talk()
    scene.call.stop()
    assert scene.devices.done == ["coupé", "raccroché", "rendu"]
    # Sa voix est un programme à part : il ne doit pas rester après elle.
    assert not scene.voice.is_open
    scene.may_think.set()
    assert scene.end().end is CallEnd.STOPPED
    # Plus d'appel : rien à arrêter.
    scene.call.stop()


def test_hanging_up_does_not_wait_for_the_ai() -> None:
    """Elle met parfois une demi-minute : la personne serait muette tout ce temps."""
    scene = Scene()
    scene.talk()
    scene.click("Raccrocher")
    _wait(lambda: scene.devices.done == ["coupé", "raccroché", "rendu"])
    assert scene.ends == []
    scene.may_think.set()
    assert scene.end().end is CallEnd.STOPPED


def test_the_microphone_comes_back_in_the_end(monkeypatch: pytest.MonkeyPatch) -> None:
    """Débranché pendant l'appel : Iris réessaie, et le dit."""
    monkeypatch.setattr(ai_call_module, "_TRY_AGAIN_MS", 1)
    scene = Scene()
    scene.devices.refusals = 5
    scene.ring()
    _wait(lambda: "Vérifie ton micro" in scene.card)
    _wait(lambda: scene.devices.done[-1] == "rendu")
    assert scene.end().end is CallEnd.DONE
    assert not scene.call._until_given_back.isActive()


def test_an_unplugged_headset_is_not_a_worry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Jamais rebranché, il reste à remettre ; le micro du moment marche."""
    monkeypatch.setattr(ai_call_module, "_TRY_AGAIN_MS", 1)
    scene = Scene()
    scene.devices.refusals, scene.devices.is_unplugged = 20, True
    scene.ring()
    assert scene.end().end is CallEnd.DONE
    _wait(lambda: scene.devices.done[-1] == "rendu")
    assert "Vérifie ton micro" not in scene.card


def test_a_microphone_still_off_is_not_said_to_be_back() -> None:
    scene = Scene()
    scene.devices.refusals = 1
    scene.talk()
    scene.click("Reprendre la main")
    assert "Vérifie ton micro" in scene.card
    scene.may_think.set()
    assert scene.end().end is CallEnd.TAKEN_OVER


def test_a_microphone_plugged_in_during_the_call_is_muted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ai_call_module, "_MUTE_AGAIN_MS", 1)
    scene = Scene()
    scene.talk()
    # Windows passe à un casque, ouvert.
    scene.devices.is_muted = False
    _wait(lambda: scene.devices.done == ["coupé", "coupé"])
    scene.click("Reprendre la main")
    scene.may_think.set()
    assert scene.end().end is CallEnd.TAKEN_OVER
    # Une fois rendu, plus rien ne le coupe.
    time.sleep(0.01)
    QCoreApplication.processEvents()
    assert scene.devices.done == ["coupé", "coupé", "rendu"]


def test_what_is_missing_on_this_pc() -> None:
    scene = Scene()
    assert scene.call.need_in("") is scene.call.need_in("fr") is None
    assert scene.call.need_in("en") is TalkNeed.VOICE
    translator.set_language("en")
    assert scene.call.need_in("") is TalkNeed.VOICE
    # Iris en anglais, l'appel en français.
    assert scene.call.need_in("fr") is None
    scene.ear.is_installed = False
    assert scene.call.need_in("fr") is TalkNeed.EAR
    scene.devices.need = TalkNeed.PHONE
    assert scene.call.need_in("fr") is TalkNeed.PHONE


def test_another_call_does_not_concern_iris() -> None:
    scene = Scene()
    scene.phone.finished.emit(True)
    assert scene.card == "" and not scene.call.is_busy


def test_every_text_of_the_card_exists_in_english() -> None:
    assert set(CARD_TEXTS) - set(_EN_TRANSLATIONS) == set()
