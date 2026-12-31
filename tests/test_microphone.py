"""Tests du micro. Aucun micro n'est ouvert : le son et l'appareil sont faux."""

from __future__ import annotations

import struct
from threading import Event

import pytest
from PySide6.QtCore import QByteArray, QObject, Signal

from shared.voice import microphone
from shared.voice.ear import SAMPLE_RATE
from shared.voice.microphone import Microphone
from shared.voice.sound_queue import SoundQueue

# Sous Linux, il demande des bibliothèques du système qui ne sont pas toujours là.
QtMultimedia = pytest.importorskip("PySide6.QtMultimedia", exc_type=ImportError)
QAudioFormat, QtAudio = QtMultimedia.QAudioFormat, QtMultimedia.QtAudio

pytestmark = pytest.mark.usefixtures("qt_app")

_HALF = struct.pack("<f", 0.5)


class FakeSound(QObject):
    """Ce que donne un micro ouvert."""

    readyRead = Signal()  # noqa: N815 - nom de Qt

    def __init__(self) -> None:
        super().__init__()
        self.waiting = b""

    def readAll(self) -> QByteArray:  # noqa: N802 - nom de Qt
        sound, self.waiting = self.waiting, b""
        return QByteArray(sound)

    def give(self, sound: bytes) -> None:
        self.waiting += sound
        self.readyRead.emit()


class FakeSource(QObject):
    """Un micro ouvert, qu'on peut débrancher."""

    stateChanged = Signal(object)  # noqa: N815 - nom de Qt
    opened: list[FakeSource] = []
    problem = QtAudio.Error.NoError

    def __init__(self, _device: object, sound_format: QAudioFormat, parent: QObject) -> None:
        super().__init__(parent)
        self.format, self.sound = sound_format, FakeSound()
        self.is_stopped = False
        self.failure = FakeSource.problem
        FakeSource.opened.append(self)

    def start(self) -> FakeSound:
        return self.sound

    def error(self) -> QtAudio.Error:
        return self.failure

    def stop(self) -> None:
        self.is_stopped = True

    def unplug(self) -> None:
        self.failure = QtAudio.Error.IOError
        self.stateChanged.emit(QtAudio.State.StoppedState)


class FakeDevice:
    """Un micro du système."""

    def __init__(self, channels: int = 1, *, is_supported: bool = True) -> None:
        self._channels, self._is_supported = channels, is_supported

    def minimumChannelCount(self) -> int:  # noqa: N802 - nom de Qt
        return self._channels

    def isFormatSupported(self, _format: QAudioFormat) -> bool:  # noqa: N802 - nom de Qt
        return self._is_supported


@pytest.fixture
def plug(monkeypatch: pytest.MonkeyPatch) -> type[FakeSource]:
    monkeypatch.setattr(FakeSource, "opened", [])
    monkeypatch.setattr(FakeSource, "problem", QtAudio.Error.NoError)
    monkeypatch.setattr(QtMultimedia, "QAudioSource", FakeSource)
    monkeypatch.setattr(microphone, "_default_microphone", FakeDevice)
    return FakeSource


def _all(queue: SoundQueue) -> bytes:
    return b"".join(piece for pieces in iter(lambda: queue.take(Event()), []) for piece in pieces)


def test_what_is_said_reaches_the_ear(plug: type[FakeSource]) -> None:
    mic, queue = Microphone(), SoundQueue()
    mic.start(queue)
    source = plug.opened[0]
    assert (source.format.sampleRate(), source.format.channelCount()) == (SAMPLE_RATE, 1)
    # L'oreille lit des nombres à virgule : dans un autre format, elle n'entendrait que du bruit.
    assert source.format.sampleFormat() is QAudioFormat.SampleFormat.Float
    source.sound.give(_HALF * 800)
    # Arrivé juste avant la fin : rien ne se perd.
    source.sound.waiting = _HALF * 100
    mic.stop()
    assert source.is_stopped and not mic.is_missing and not queue.has_failed
    assert _all(queue) == _HALF * 900


def test_a_microphone_serves_again(plug: type[FakeSource]) -> None:
    mic = Microphone()
    for _ in range(2):
        queue = SoundQueue()
        mic.start(queue)
        plug.opened[-1].sound.give(_HALF * 800)
        mic.stop()
        mic.stop()
        assert _all(queue) == _HALF * 800
    assert len(plug.opened) == 2


def test_two_channels_become_one(plug: type[FakeSource], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(microphone, "_default_microphone", lambda: FakeDevice(2))
    mic, queue = Microphone(), SoundQueue()
    mic.start(queue)
    assert plug.opened[0].format.channelCount() == 2
    plug.opened[0].sound.give(struct.pack("<ff", 1.0, 0.0) * 800)
    mic.stop()
    assert _all(queue) == _HALF * 800


def test_a_refused_microphone_is_said(plug: type[FakeSource]) -> None:
    plug.problem = QtAudio.Error.OpenError
    mic, queue = Microphone(), SoundQueue()
    mic.start(queue)
    assert mic.is_missing and queue.has_failed
    assert plug.opened[0].is_stopped


@pytest.mark.parametrize("device", [None, FakeDevice(is_supported=False)])
def test_no_usable_microphone_is_said(
    plug: type[FakeSource], monkeypatch: pytest.MonkeyPatch, device: FakeDevice | None
) -> None:
    monkeypatch.setattr(microphone, "_default_microphone", lambda: device)
    mic, queue = Microphone(), SoundQueue()
    mic.start(queue)
    assert mic.is_missing and queue.has_failed and not plug.opened


def test_a_microphone_unplugged_keeps_what_was_said(plug: type[FakeSource]) -> None:
    mic, queue = Microphone(), SoundQueue()
    mic.start(queue)
    plug.opened[0].sound.give(_HALF * 800)
    plug.opened[0].unplug()
    assert not queue.has_failed
    assert _all(queue) == _HALF * 800
    # Rien n'avait encore été dit : c'est un échec.
    queue = SoundQueue()
    mic.start(queue)
    plug.opened[1].unplug()
    assert queue.has_failed
