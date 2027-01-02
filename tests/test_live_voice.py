"""La voix qui reste prête, contre un faux programme : aucun son, aucun vrai modèle."""

from __future__ import annotations

import subprocess
import threading
import wave
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest

from shared.voice import live_voice
from shared.voice.live_voice import LiveVoice
from shared.voice.voice import SAMPLE_RATE, VoiceError

_SOUND = bytes(range(256)) * 40


def _wav(sound: bytes) -> bytes:
    target = BytesIO()
    with wave.open(target, "wb") as file:
        file.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
        file.writeframes(sound)
    return target.getvalue()


class _Program:
    """Le programme lancé : ici, un petit serveur dans ce test."""

    def __init__(self, command: list[str], **options: Any) -> None:
        self.command, self.options, self.received = command, options, b""
        self.answer, self.status, self.is_killed = _wav(_SOUND), 200, False
        port = int(next(part for part in command if "--port" in part).partition("=")[2])
        program = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                program.received = self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(program.status)
                self.end_headers()
                self.wfile.write(program.answer)

            def log_message(self, *_: Any) -> None:
                pass

        self._server = HTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()

    def poll(self) -> None:
        return None

    def kill(self) -> None:
        if not self.is_killed:
            self.is_killed = True
            self._server.shutdown()
            self._server.server_close()

    def wait(self) -> None:
        pass


@pytest.fixture
def programs(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[_Program]]:
    started: list[_Program] = []

    def start(command: list[str], **options: Any) -> _Program:
        started.append(_Program(command, **options))
        return started[-1]

    monkeypatch.setattr(live_voice.subprocess, "Popen", start)
    yield started
    for program in started:
        program.kill()


def test_the_sound_comes_without_its_header(programs: list[_Program], tmp_path: Path) -> None:
    voice = LiveVoice("fr", tmp_path)
    voice.open()
    assert b"".join(voice.say("Bonjour à toi.")) == _SOUND
    (program,) = programs
    assert "Bonjour à toi.".encode() in program.received
    # Ce PC seulement, et rien à télécharger.
    assert "--host=127.0.0.1" in program.command
    assert program.options["env"]["HF_HUB_OFFLINE"] == "1"
    assert "shell" not in program.options
    voice.close()
    assert program.is_killed


def test_opening_again_stops_the_first(programs: list[_Program], tmp_path: Path) -> None:
    voice = LiveVoice("fr", tmp_path)
    voice.open()
    voice.open()
    assert [program.is_killed for program in programs] == [True, False]
    voice.close()


@pytest.mark.parametrize(("status", "answer"), [(500, b"secret"), (200, b""), (200, b"x" * 9000)])
def test_a_bad_answer_never_repeats_the_text(
    programs: list[_Program], tmp_path: Path, status: int, answer: bytes
) -> None:
    voice = LiveVoice("fr", tmp_path)
    voice.open()
    programs[0].status, programs[0].answer = status, answer
    with pytest.raises(VoiceError) as caught:
        list(voice.say("un secret"))
    assert "secret" not in str(caught.value)


def test_a_missing_program_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(VoiceError):
        LiveVoice("fr", tmp_path).open()


def test_a_program_that_stops_at_once_is_an_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    class Stopped:
        def __init__(self, *_: Any, **__: Any) -> None:
            self.is_waited = False

        def poll(self) -> int:
            return 1

        def kill(self) -> None:
            pass

        def wait(self) -> None:
            self.is_waited = True

    monkeypatch.setattr(subprocess, "Popen", Stopped)
    with pytest.raises(VoiceError):
        LiveVoice("fr", tmp_path).open()


def test_speaking_while_closed_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(VoiceError):
        list(LiveVoice("fr", tmp_path).say("Bonjour."))
