"""Tests de la demande à la voix. Aucun micro ni haut-parleur n'est ouvert."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from threading import Event
from typing import Any

import pytest
from PySide6.QtCore import QEventLoop, QObject, QTimer, Signal

from modules.autonomous_actions import voice_request
from modules.autonomous_actions.voice_request import VoiceRequest
from shared.app_settings import SettingsStore
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.launcher.actions_controls import VoiceControls, VoiceState
from shared.voice.ear import EarError
from shared.voice.sound_queue import SoundQueue
from tests._tutor_sound import FakeEar, sound_of, wait_for_threads

pytestmark = pytest.mark.usefixtures("qt_app")

_WAIT_MS = 5000
_WORDS = "Réserve une table pour Camille"


class FakeMicrophone:
    """Un micro où la personne a déjà parlé."""

    duration_s = 0.0

    def __init__(self) -> None:
        self.is_missing = False
        self.is_lost = False
        self.is_open = False
        self.opened = 0
        self._queue: SoundQueue | None = None

    def start(self, queue: SoundQueue) -> None:
        self.opened += 1
        if self.is_missing:
            queue.end(failed=True)
            return
        self.is_open, self._queue = True, queue
        queue.add(sound_of(2))
        if self.is_lost:
            self.stop()

    def stop(self) -> None:
        self.is_open = False
        if self._queue is not None:
            self._queue.end()

    def lose(self) -> None:
        """Débranché, sans que rien d'autre ne le dise."""
        assert self._queue is not None
        self._queue.end(failed=True)


class FakeVoice:
    """La voix d'Iris, installée en français seulement."""

    def speaks(self, language: str, *, with_second: bool = False) -> bool:
        del with_second
        return language == "fr"


class FakeListening(QObject):
    """Une lecture à voix haute qui ne fait pas de bruit."""

    changed = Signal()

    def __init__(self, words: str, language: str) -> None:
        super().__init__()
        self.words, self.language = words, language
        self.is_playing = False

    def toggle(self) -> None:
        self.is_playing = not self.is_playing

    def stop(self) -> None:
        self.is_playing = False


class Scene:
    """Le module de voix, et ce qu'il a entendu."""

    def __init__(self, folder: Path, *said: str | Exception) -> None:
        self.ear = FakeEar(*said, folder=folder)
        self.microphone = FakeMicrophone()
        self.spoken: list[FakeListening] = []
        self.settings = SettingsStore(folder / "settings.json")
        self.voice = VoiceRequest(
            self.settings,
            ear=self.ear,  # type: ignore[arg-type]
            voice=FakeVoice(),  # type: ignore[arg-type]
            microphone=self.microphone,
            listening_to=self._listening_to,  # type: ignore[arg-type]
        )
        self.heard: list[str] = []
        self.voice.heard.connect(self.heard.append)
        self.seen: list[VoiceState] = []
        self.voice.changed.connect(lambda: self.seen.append(self.voice.state))

    def _listening_to(self, words: str, language: str, _voice: object) -> FakeListening:
        self.spoken.append(FakeListening(words, language))
        return self.spoken[-1]

    def wait(self, state: VoiceState) -> None:
        """Laisse tourner Qt jusqu'à cet état."""
        loop, timer = QEventLoop(), QTimer()
        timer.timeout.connect(lambda: loop.quit() if self.voice.state is state else None)
        timer.start(5)
        QTimer.singleShot(_WAIT_MS, loop.quit)
        loop.exec()
        timer.stop()
        assert self.voice.state is state


@pytest.fixture
def make(tmp_path: Path) -> Any:
    scenes: list[Scene] = []

    def _make(*said: str | Exception) -> Scene:
        scenes.append(Scene(tmp_path, *said))
        return scenes[-1]

    yield _make
    for scene in scenes:
        scene.voice.cancel()
    wait_for_threads("note-taker")
    translator.set_language(DEFAULT_LANGUAGE)


Make = Callable[..., Scene]


def _let_time_pass() -> None:
    loop = QEventLoop()
    QTimer.singleShot(50, loop.quit)
    loop.exec()


def test_what_is_said_becomes_a_request(make: Make) -> None:
    scene = make(f"  {_WORDS} \n")
    controls: VoiceControls = scene.voice
    assert controls.state is VoiceState.READY and controls.text == ""
    assert scene.microphone.opened == 0
    controls.listen()
    assert controls.state is VoiceState.LISTENING and scene.microphone.is_open
    # Une demi-minute. Le temps restant ne le dit pas : Qt l'arrondit, jusqu'à 5 % de plus.
    assert scene.voice._limit.isActive() and scene.voice._limit.interval() == 30_000
    controls.listen()
    assert scene.microphone.opened == 1
    controls.finish()
    assert controls.state is VoiceState.WRITING and not scene.microphone.is_open
    scene.wait(VoiceState.READY)
    assert scene.heard == [_WORDS]
    assert controls.text == ""


def test_what_is_cancelled_is_forgotten(make: Make) -> None:
    scene = make(_WORDS)
    scene.ear.gate = Event()
    scene.voice.listen()
    scene.voice.finish()
    notes = scene.voice._notes
    scene.voice.cancel()
    assert scene.voice.state is VoiceState.READY and not scene.microphone.is_open
    scene.ear.gate.set()
    wait_for_threads("note-taker")
    QTimer.singleShot(0, lambda: None)
    scene.wait(VoiceState.READY)
    assert scene.heard == []
    # Ni même écrit.
    assert notes is not None and notes.text == ""
    # On peut reparler tout de suite.
    scene.voice.listen()
    assert scene.voice.state is VoiceState.LISTENING


def test_iris_does_not_listen_for_ever(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    """Et rien ne part sans un clic : la personne relit d'abord ce qui a été entendu."""
    monkeypatch.setattr(voice_request, "_MAX_LISTENING_MS", 1)
    scene = make(_WORDS)
    scene.voice.listen()
    scene.wait(VoiceState.HEARD)
    assert scene.heard == [] and not scene.microphone.is_open
    assert VoiceState.WRITING in scene.seen
    # Gardé tant que l'écran ne l'a pas pris, puis oublié.
    assert scene.voice.text == _WORDS
    assert scene.voice.take() == _WORDS
    assert scene.voice.state is VoiceState.READY and scene.seen[-1] is VoiceState.READY
    assert scene.voice.text == "" and scene.voice.take() == ""
    assert scene.heard == []


def test_the_time_running_out_on_silence_leaves_nothing_to_read(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(voice_request, "_MAX_LISTENING_MS", 1)
    scene = make("")
    scene.voice.listen()
    scene.wait(VoiceState.FAILED)
    assert scene.voice.take() == "" and scene.heard == []
    assert scene.voice.state is VoiceState.FAILED


@pytest.mark.parametrize("cause", ["time", "microphone"])
def test_a_click_made_before_iris_stops_by_itself_still_counts(
    make: Make, monkeypatch: pytest.MonkeyPatch, cause: str
) -> None:
    if cause == "time":
        monkeypatch.setattr(voice_request, "_MAX_LISTENING_MS", 1)
    scene = make(_WORDS)
    scene.ear.gate = Event()
    scene.voice.listen()
    scene.voice.finish()
    if cause == "microphone":
        scene.microphone.lose()
    _let_time_pass()
    scene.ear.gate.set()
    scene.wait(VoiceState.READY)
    assert scene.heard == [_WORDS]
    assert scene.voice.take() == "" and VoiceState.HEARD not in scene.seen


def test_a_click_too_late_does_not_send_what_iris_kept(make: Make) -> None:
    """L'écoute précédente finie d'un clic ne décide pas de la suivante."""
    scene = make(_WORDS, "Rien de plus")
    scene.voice.listen()
    scene.voice.finish()
    scene.wait(VoiceState.READY)
    scene.voice._limit.setInterval(1)
    scene.voice.listen()
    scene.wait(VoiceState.HEARD)
    scene.voice.finish()
    assert scene.heard == [_WORDS] and scene.voice.text == "Rien de plus"


def test_a_click_while_iris_writes_does_not_send_what_is_to_read(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Elle a arrêté d'écouter toute seule, et finit d'écrire : ce clic-là vient trop tard."""
    monkeypatch.setattr(voice_request, "_MAX_LISTENING_MS", 1)
    scene = make(_WORDS)
    scene.ear.gate = Event()
    scene.voice.listen()
    scene.wait(VoiceState.WRITING)
    scene.voice.finish()
    scene.ear.gate.set()
    scene.wait(VoiceState.HEARD)
    assert scene.heard == [] and scene.voice.text == _WORDS


@pytest.mark.parametrize("then", ["listen", "cancel"])
def test_what_nobody_read_is_forgotten(make: Make, then: str) -> None:
    scene = make(_WORDS)
    scene.microphone.is_lost = True
    scene.voice.listen()
    scene.wait(VoiceState.HEARD)
    scene.microphone.is_lost = False
    getattr(scene.voice, then)()
    assert scene.voice.text == "" and scene.voice.take() == ""
    assert scene.voice.state is (VoiceState.LISTENING if then == "listen" else VoiceState.READY)
    assert scene.heard == []


def test_silence_asks_nothing(make: Make) -> None:
    scene = make("")
    scene.voice.listen()
    scene.voice.finish()
    scene.wait(VoiceState.FAILED)
    assert scene.heard == []
    scene.voice.listen()
    assert scene.voice.state is VoiceState.LISTENING


def test_a_broken_ear_is_said(make: Make, caplog: pytest.LogCaptureFixture) -> None:
    scene = make(EarError("MemoryError"))
    scene.voice.listen()
    scene.voice.finish()
    scene.wait(VoiceState.FAILED)
    assert scene.heard == []
    assert "MemoryError" in caplog.text


def test_no_microphone_is_said(make: Make) -> None:
    scene = make(_WORDS)
    scene.microphone.is_missing = True
    scene.voice.listen()
    assert scene.voice.state is VoiceState.NO_MICROPHONE
    # Le modèle d'un gigaoctet n'est pas chargé pour rien.
    wait_for_threads("note-taker")
    assert not scene.ear.is_awake
    # Branché entre-temps.
    scene.microphone.is_missing = False
    scene.voice.listen()
    assert scene.voice.state is VoiceState.LISTENING


def test_a_microphone_lost_on_the_way_keeps_what_was_said(make: Make) -> None:
    scene = make(_WORDS)
    scene.microphone.is_lost = True
    scene.voice.listen()
    scene.wait(VoiceState.HEARD)
    assert scene.heard == []
    assert scene.voice.take() == _WORDS and scene.voice.state is VoiceState.READY


def test_what_is_said_never_reaches_a_log(make: Make, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    scene = make(_WORDS)
    scene.voice.listen()
    scene.voice.finish()
    scene.wait(VoiceState.READY)
    assert "Camille" not in caplog.text
    assert "Camille" not in repr(scene.voice)


def test_the_ear_is_downloaded_only_on_a_click(make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
    scene = make()
    scene.ear.is_installed = False
    started: list[bool] = []
    download = scene.voice._download

    def _start() -> None:
        started.append(True)
        download.share, download.has_failed = 0.25, False
        download.changed.emit()

    monkeypatch.setattr(download, "start", _start)
    assert scene.voice.state is VoiceState.NOT_INSTALLED
    assert scene.voice.download_mb > 100
    scene.voice.listen()
    assert scene.voice.state is VoiceState.NOT_INSTALLED
    assert not started and scene.microphone.opened == 0
    scene.voice.download()
    assert started and scene.voice.state is VoiceState.DOWNLOADING
    assert scene.voice.download_share == 0.25
    scene.voice.listen()
    assert scene.microphone.opened == 0
    scene.voice.cancel()
    assert scene.voice.state is VoiceState.NOT_INSTALLED
    # Une coupure se dit, puis un clic repropose de télécharger.
    scene.voice.download()
    download.share, download.has_failed = None, True
    download.changed.emit()
    assert scene.voice.state is VoiceState.FAILED
    scene.voice.listen()
    assert scene.voice.state is VoiceState.NOT_INSTALLED
    scene.voice.download()
    download.share, scene.ear.is_installed = None, True
    download.changed.emit()
    assert scene.voice.state is VoiceState.READY


def test_an_ear_that_the_tutor_downloaded_meanwhile_is_ready_at_once(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Page ouverte, elle propose encore de télécharger : le clic montre « Parler »."""
    scene = make()
    scene.ear.is_installed = False
    monkeypatch.setattr(scene.voice._download, "start", lambda: pytest.fail("déjà là"))
    assert scene.voice.state is VoiceState.NOT_INSTALLED
    scene.ear.is_installed = True
    scene.voice.download()
    assert scene.seen == [VoiceState.READY]


def test_a_download_that_works_the_second_time_leaves_no_failure(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Après une coupure, « Réessayer » télécharge sans repasser par « Parler »."""
    scene = make()
    scene.ear.is_installed = False
    download = scene.voice._download
    monkeypatch.setattr(download, "start", lambda: None)
    scene.voice.download()
    download.has_failed = True
    download.changed.emit()
    assert scene.voice.state is VoiceState.FAILED
    scene.voice.download()
    download.has_failed, scene.ear.is_installed = False, True
    download.changed.emit()
    assert scene.voice.state is VoiceState.READY


def test_iris_speaks_only_when_asked_to(make: Make) -> None:
    scene = make(_WORDS)
    question = "Il me manque l'heure (vendredi 8 janvier)."
    assert scene.voice.can_speak and not scene.voice.speaks
    scene.voice.say(question)
    assert scene.spoken == []
    scene.voice.set_speaks(True)
    assert SettingsStore(scene.settings._path).get("actions_speaks") is True
    scene.voice.say(question)
    first = scene.spoken[0]
    assert first.is_playing and first.language == "fr"
    assert "(" not in first.words and "huit janvier" in first.words
    scene.voice.say("Autre chose.")
    assert not first.is_playing and scene.spoken[1].is_playing
    scene.voice.set_speaks(False)
    assert not scene.spoken[1].is_playing


def test_iris_never_speaks_into_an_open_microphone(make: Make) -> None:
    scene = make(_WORDS)
    scene.voice.set_speaks(True)
    scene.voice.say("Il me manque l'heure.")
    scene.voice.listen()
    assert not scene.spoken[0].is_playing
    scene.voice.say("Il me manque l'heure.")
    assert len(scene.spoken) == 1


def test_a_language_without_a_voice_stays_silent(make: Make) -> None:
    scene = make()
    scene.voice.set_speaks(True)
    translator.set_language("en")
    assert not scene.voice.can_speak
    scene.voice.say("I still need the time.")
    assert scene.spoken == []


def test_the_ear_leaves_the_memory_after_a_while(
    make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(voice_request, "_REST_AFTER_MS", 1)
    scene = make(_WORDS)
    scene.voice.listen()
    scene.voice.finish()
    scene.wait(VoiceState.READY)
    loop = QEventLoop()
    QTimer.singleShot(100, loop.quit)
    loop.exec()
    wait_for_threads("ear-rest")
    assert not scene.ear.is_awake


def test_the_ear_does_not_leave_while_iris_listens_again(make: Make) -> None:
    """Il lui faut quelques secondes pour revenir."""
    scene = make(_WORDS)
    scene.voice.listen()
    scene.voice.finish()
    scene.wait(VoiceState.READY)
    assert scene.voice._rest_soon.isActive()
    scene.voice.listen()
    assert not scene.voice._rest_soon.isActive()


def test_turning_the_module_off_closes_the_microphone_and_the_voice(make: Make) -> None:
    scene = make(_WORDS)
    scene.voice.set_speaks(True)
    scene.voice.say("Il me manque l'heure.")
    scene.voice.cancel()
    assert not scene.spoken[0].is_playing
    scene.voice.listen()
    scene.voice.cancel()
    assert not scene.microphone.is_open
