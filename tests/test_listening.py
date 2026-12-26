"""Tests de l'écoute : programme de la voix, lecteur et barre. Aucun son n'est joué."""

from __future__ import annotations

import logging
import subprocess
import sys
import wave
from collections.abc import Callable
from concurrent.futures import Executor, Future
from pathlib import Path
from threading import Event, Timer
from typing import Any

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from modules.article_reader import read_aloud
from modules.article_reader.read_aloud import listening_to
from modules.article_reader.reading import Reading
from shared.i18n.translator import translator
from shared.voice import voice as voice_module
from shared.voice.audio_bar import AudioBar
from shared.voice.listening import Listening
from shared.voice.voice import (
    CONFIG_FILE,
    MODEL_FILE,
    PROGRAM_NAME,
    SAMPLE_BYTES,
    SAMPLE_RATE,
    SECOND_SPEAKER_FILE,
    SPEAKER_FILE,
    TOKENIZER_FILE,
    Line,
    Voice,
    VoiceError,
    save_sound,
)

pytestmark = pytest.mark.usefixtures("qt_app")

PRIVATE_TEXT = "- Une phrase confidentielle."
ONE_SECOND = bytes(SAMPLE_RATE * SAMPLE_BYTES)

# ─── Programme de la voix ───

FAKE_PROGRAM = """
import sys, time, wave
behaviour, *arguments = sys.argv[1:]
text = next(a for a in arguments if a.startswith("--text=")).removeprefix("--text=")
if behaviour == "hang":
    time.sleep(60)
if behaviour == "fail":
    sys.exit(3)
if behaviour != "silent":
    with wave.open(arguments[arguments.index("--output-path") + 1], "wb") as file:
        file.setparams((1, 2, 8000 if behaviour == "wrong" else 24000, 0, "NONE", ""))
        file.writeframes(text.encode("utf-16-le"))
"""


def _install(directory: Path, *languages: str) -> Path:
    names = [PROGRAM_NAME]
    for language in languages:
        files = (MODEL_FILE, TOKENIZER_FILE, CONFIG_FILE, SPEAKER_FILE)
        names += [f"{language}/{name}" for name in files]
    for name in names:
        (directory / name).parent.mkdir(parents=True, exist_ok=True)
        (directory / name).touch()
    return directory


@pytest.fixture
def make_voice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], Voice]:
    """Remplace le programme par un script Python : un vrai processus, sur les trois systèmes."""
    script = tmp_path / "fake.py"
    script.write_text(FAKE_PROGRAM, encoding="utf-8")
    start = subprocess.Popen

    def _make(behaviour: str) -> Voice:
        def _start(command: list[str], **options: Any) -> subprocess.Popen[bytes]:
            return start([sys.executable, str(script), behaviour, *command[1:]], **options)

        monkeypatch.setattr(voice_module.subprocess, "Popen", _start)
        return Voice(_install(tmp_path / "voice", "fr"))

    return _make


def test_a_sentence_becomes_a_sound(make_voice: Callable[[str], Voice]) -> None:
    """Une phrase qui commence par un tiret n'est pas prise pour une option."""
    assert (
        make_voice("speak").say(Line(PRIVATE_TEXT), "fr", Event()).decode("utf-16-le")
        == PRIVATE_TEXT
    )


def test_a_language_is_spoken_only_when_all_its_files_are_there(tmp_path: Path) -> None:
    voice = Voice(_install(tmp_path, "fr"))
    assert voice.speaks("fr")
    assert not voice.speaks("en")
    (tmp_path / "fr" / SPEAKER_FILE).unlink()
    assert not voice.speaks("fr")


def test_two_voices_need_the_file_of_the_second_one(tmp_path: Path) -> None:
    voice = Voice(_install(tmp_path, "fr"))
    assert not voice.speaks("fr", with_second=True)
    (tmp_path / "fr" / SECOND_SPEAKER_FILE).touch()
    assert voice.speaks("fr", with_second=True)


def test_each_line_is_said_by_its_own_voice(
    make_voice: Callable[[str], Voice], monkeypatch: pytest.MonkeyPatch
) -> None:
    voice = make_voice("speak")
    start, voices = voice_module.subprocess.Popen, []

    def _start(command: list[str], **options: Any) -> subprocess.Popen[bytes]:
        voices.append(command[command.index("--voice") + 1])
        return start(command, **options)

    monkeypatch.setattr(voice_module.subprocess, "Popen", _start)
    for is_second in (False, True):
        voice.say(Line("Bonjour.", is_second), "fr", Event())
    assert voices == [f"fr/{SPEAKER_FILE}", f"fr/{SECOND_SPEAKER_FILE}"]


def test_a_saved_sound_is_the_one_that_was_heard(tmp_path: Path) -> None:
    save_sound(tmp_path / "Épisode.wav", ONE_SECOND)
    with wave.open(str(tmp_path / "Épisode.wav"), "rb") as file:
        assert (file.getnframes(), file.getframerate()) == (SAMPLE_RATE, SAMPLE_RATE)


@pytest.mark.parametrize("behaviour", ["fail", "silent", "wrong"])
def test_a_failure_never_reveals_the_text(
    make_voice: Callable[[str], Voice], behaviour: str
) -> None:
    with pytest.raises(VoiceError) as failure:
        make_voice(behaviour).say(Line(PRIVATE_TEXT), "fr", Event())
    assert "confidentielle" not in str(failure.value)
    # L'erreur d'origine contient la ligne de commande : elle ne doit pas s'afficher avec.
    assert failure.value.__suppress_context__


def test_a_missing_program_is_a_clear_failure(tmp_path: Path) -> None:
    with pytest.raises(VoiceError):
        Voice(_install(tmp_path, "fr")).say(Line(PRIVATE_TEXT), "fr", Event())


def test_a_program_that_hangs_is_stopped(
    make_voice: Callable[[str], Voice], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(voice_module, "_TIMEOUT_S", 0.3)
    with pytest.raises(VoiceError):
        make_voice("hang").say(Line(PRIVATE_TEXT), "fr", Event())


def test_a_cancelled_sentence_stops_the_program(make_voice: Callable[[str], Voice]) -> None:
    cancelled = Event()
    Timer(0.3, cancelled.set).start()
    assert make_voice("hang").say(Line(PRIVATE_TEXT), "fr", cancelled) == b""


@pytest.mark.skipif(not Voice().speaks("fr"), reason="voix absente (scripts/build_voice.py)")
def test_the_real_voice_says_a_sentence() -> None:
    sound = Voice().say(Line("Bonjour."), "fr", Event())
    assert 0.3 < len(sound) / len(ONE_SECOND) < 5


# ─── Lecteur ───


class FakeSpeaker:
    """Une seconde de son par phrase."""

    def __init__(self) -> None:
        self.said: list[tuple[str, str]] = []
        self.failures = 0
        self.on_say: Callable[[], None] = lambda: None

    def say(self, line: Line, language: str, cancelled: Event) -> bytes:
        del cancelled
        self.on_say()
        if self.failures:
            self.failures -= 1
            raise VoiceError("OSError")
        self.said.append((line.text, language))
        return ONE_SECOND


class FakeOutput:
    """Haut-parleurs dont le test décide ce qu'ils ont joué."""

    room = 2 * len(ONE_SECOND)

    def __init__(self) -> None:
        self.is_plugged = True
        self.is_open = False
        self.waiting = 0
        self.received = b""

    @property
    def is_working(self) -> bool:
        return self.is_open and self.is_plugged

    def open(self) -> bool:
        self.is_open, self.waiting = self.is_plugged, 0
        return self.is_open

    def write(self, sound: bytes) -> int:
        taken = sound[: self.room - self.waiting] if self.is_open else b""
        self.received += taken
        self.waiting += len(taken)
        return len(taken)

    def play(self, seconds: float) -> None:
        self.waiting = max(0, self.waiting - int(seconds * len(ONE_SECOND)))

    def close(self) -> None:
        self.is_open, self.waiting = False, 0


class LaterExecutor(Executor):
    def __init__(self) -> None:
        self.jobs: list[Callable[[], object]] = []

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Future[Any]:
        self.jobs.append(lambda: fn(*args, **kwargs))
        return Future()

    def run_all(self) -> None:
        while self.jobs:
            self.jobs.pop(0)()


class Player:
    def __init__(self, *lines: str | Line) -> None:
        self.speaker, self.output, self.executor = FakeSpeaker(), FakeOutput(), LaterExecutor()
        self.listening = Listening(
            [Line(one) if isinstance(one, str) else one for one in lines or ("Un.", "Deux.")],
            "fr",
            self.speaker,
            output=self.output,  # type: ignore[arg-type]
            executor=self.executor,
        )

    def hear(self, seconds: float) -> None:
        """Avance d'autant, comme si le temps passait."""
        for _ in range(round(seconds * 10)):
            self.listening._feed()
            self.output.play(0.1)
        self.listening._feed()


def test_nothing_is_made_before_the_first_click() -> None:
    player = Player()
    assert player.executor.jobs == []
    assert not player.output.is_open
    assert player.listening.duration_s > 0


def test_every_sentence_is_heard_in_order_then_the_player_is_ready_again() -> None:
    player = Player()
    player.listening.toggle()
    assert player.listening.is_waiting
    player.executor.run_all()
    assert player.speaker.said == [("Un.", "fr"), ("Deux.", "fr")]
    assert not player.listening.is_waiting
    player.hear(1)
    assert player.listening.position_s == pytest.approx(1, abs=0.01)
    player.hear(2)
    assert player.output.received == bytes(player.listening._sound)
    assert not player.listening.is_playing
    assert player.listening.position_s == 0
    player.listening.toggle()
    assert player.listening.is_playing
    assert player.executor.jobs == []


def test_a_pause_resumes_exactly_where_the_sound_stopped() -> None:
    player = Player()
    player.listening.toggle()
    player.executor.run_all()
    player.hear(0.5)
    player.listening.toggle()
    assert not player.output.is_open
    assert player.listening.position_s == pytest.approx(0.5, abs=0.01)
    player.output.received = b""
    player.listening.toggle()
    player.hear(3)
    ready = len(player.listening._sound)
    assert len(player.output.received) == pytest.approx(ready - 0.5 * len(ONE_SECOND), abs=500)


def test_the_voice_keeps_being_made_during_a_pause() -> None:
    player = Player()
    player.listening.toggle()
    player.listening.toggle()
    player.listening.toggle()
    assert len(player.executor.jobs) == 1
    player.executor.run_all()
    assert len(player.speaker.said) == 2


def test_a_click_on_the_line_moves_the_reading() -> None:
    player = Player()
    player.listening.toggle()
    player.executor.run_all()
    player.listening.seek(0.5)
    assert player.listening.is_playing
    assert player.listening.position_s == pytest.approx(player.listening.duration_s / 2, abs=0.01)
    # Le son est fait d'échantillons de 2 octets : jamais coupé au milieu de l'un d'eux.
    player.listening.seek(0.33333)
    assert player.listening._sent % SAMPLE_BYTES == 0
    player.listening.seek(-4)
    assert player.listening.position_s == 0


def test_a_move_never_goes_past_what_is_ready() -> None:
    player = Player()
    player.listening.seek(0.9)
    assert player.listening.position_s == 0
    assert not player.listening.is_playing


def test_a_closed_panel_abandons_the_remaining_sentences() -> None:
    player = Player("Un.", "Deux.", "Trois.")
    player.listening.toggle()
    player.speaker.on_say = player.listening.stop
    player.executor.run_all()
    assert len(player.speaker.said) == 1
    assert not player.output.is_open
    assert not player.listening.has_failed


def test_a_failure_is_shown_and_a_new_click_starts_from_there(
    caplog: pytest.LogCaptureFixture,
) -> None:
    player = Player()
    player.speaker.failures = 1
    player.listening.toggle()
    with caplog.at_level(logging.DEBUG):
        player.executor.run_all()
    assert player.listening.has_failed
    assert not player.listening.is_playing
    assert "Un." not in caplog.text
    player.listening.toggle()
    player.executor.run_all()
    assert not player.listening.has_failed
    assert [sentence for sentence, _ in player.speaker.said] == ["Un.", "Deux."]


def test_the_player_says_which_line_is_heard() -> None:
    player = Player(Line("Et toi ?", pause_s=3), "La réponse.")
    assert player.listening.current is None
    player.listening.toggle()
    player.executor.run_all()
    heard = []
    # Une seconde de voix, trois de silence, puis la suite.
    for _ in range(5):
        heard.append(player.listening.current)
        player.hear(1)
    assert heard == [0, 0, 0, 0, 1]
    player.hear(2)
    assert player.listening.current is None


def test_everything_can_be_made_without_being_played() -> None:
    player = Player()
    player.listening.prepare()
    player.listening.prepare()
    assert len(player.executor.jobs) == 1
    player.executor.run_all()
    assert player.listening.is_complete and not player.output.is_open
    assert player.listening.sound.startswith(ONE_SECOND)


def test_without_speakers_nothing_is_made() -> None:
    player = Player()
    player.output.is_plugged = False
    player.listening.toggle()
    assert player.listening.has_failed
    assert player.executor.jobs == []


def test_unplugged_headphones_pause_the_reading() -> None:
    player = Player()
    player.listening.toggle()
    player.executor.run_all()
    player.hear(0.5)
    player.output.is_plugged = False
    player.listening._feed()
    assert not player.listening.is_playing
    assert player.listening.position_s == pytest.approx(0.5, abs=0.01)


def test_iris_starts_without_loading_the_sound_of_the_system() -> None:
    """Sous Linux, ce composant manque de bibliothèques : Iris ne démarrerait plus."""
    code = "import main, sys; sys.exit('PySide6.QtMultimedia' in sys.modules)"
    root = Path(__file__).resolve().parent.parent
    assert subprocess.run([sys.executable, "-c", code], cwd=root, timeout=60).returncode == 0


def test_a_reading_is_heard_only_when_its_voice_is_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    voice = Voice(_install(tmp_path, "fr"))
    monkeypatch.setattr(read_aloud, "Voice", lambda: voice)
    assert listening_to(Reading("Les ventes baissent.", (), language="en")) is None
    assert listening_to(Reading("", ())) is None
    ready = listening_to(Reading("Les ventes baissent.", ()))
    assert ready is not None
    ready.stop()


# ─── Barre ───


def test_the_bar_shows_and_drives_the_reading() -> None:
    player = Player()
    bar = AudioBar(player.listening)
    assert bar.time.text() == "0:00 / 0:01"
    assert bar.button.toolTip() == "Écouter"
    bar.button.click()
    assert bar.time.text() == "Préparation…"
    assert bar.button.toolTip() == "Pause"
    player.executor.run_all()
    player.hear(1)
    assert bar.time.text() == "0:01 / 0:03"
    assert 0.3 < bar.track.fraction < 0.5
    bar.button.click()
    assert not player.listening.is_playing


def test_a_click_on_the_line_of_the_bar_moves_the_reading() -> None:
    player = Player()
    bar = AudioBar(player.listening)
    bar.resize(400, bar.height())
    bar.show()
    bar.button.click()
    player.executor.run_all()
    middle = QPoint(bar.track.width() // 2, bar.track.height() // 2)
    QTest.mouseClick(bar.track, Qt.MouseButton.LeftButton, pos=middle)
    assert bar.track.fraction == pytest.approx(0.5, abs=0.02)


def test_the_bar_says_when_the_reading_is_impossible() -> None:
    player = Player()
    player.output.is_plugged = False
    bar = AudioBar(player.listening)
    bar.button.click()
    assert bar.time.text() == "Lecture audio impossible"


def test_the_bar_follows_the_language() -> None:
    player = Player()
    bar = AudioBar(player.listening)
    translator.set_language("en")
    try:
        assert bar.button.toolTip() == "Listen"
    finally:
        translator.set_language("fr")
