"""Quand quelqu'un a fini de parler."""

from __future__ import annotations

import numpy

from shared.voice.ear import BYTES_PER_S, PIECE_S, SAMPLE_RATE
from shared.voice.speech_end import END_SILENCE_S, SpeechEnd

_RANDOM = numpy.random.default_rng(1)


def _sound(seconds: float, loudness: float) -> bytes:
    points = _RANDOM.normal(0, loudness, int(seconds * SAMPLE_RATE)).astype(numpy.float32)
    return bytes(points.tobytes())


def _voice(seconds: float) -> bytes:
    return _sound(seconds, 0.1)


def _talk(seconds: float) -> bytes:
    """Une voix, avec ses creux d'un dixième de seconde entre les mots."""
    return b"".join(_voice(0.4) + _quiet(0.1) for _ in range(round(seconds * 2)))


def _quiet(seconds: float) -> bytes:
    return _sound(seconds, 0.002)


def test_a_sentence_ends_after_a_silence() -> None:
    end = SpeechEnd()
    assert end.add(_quiet(1) + _voice(1.5) + _quiet(END_SILENCE_S - 0.2)) == []
    assert end.is_speaking
    (sentence,) = end.add(_quiet(0.4))
    # La phrase, un peu de ce qui la précède, et le silence qui la termine.
    assert 1.5 < len(sentence) / BYTES_PER_S < 2.8
    assert not end.is_speaking and end.add(_quiet(5)) == []


def test_a_pause_does_not_cut_someone_off() -> None:
    end = SpeechEnd()
    sounds = _voice(1) + _quiet(0.4) + _voice(1) + _quiet(1)
    assert len(end.add(sounds)) == 1


def test_silence_and_clicks_are_not_speech() -> None:
    assert SpeechEnd().add(_quiet(3) + _voice(0.05) + _quiet(2)) == []
    # Une ligne bruyante non plus.
    end = SpeechEnd()
    end.add(_sound(20, 0.01))
    assert end.add(_sound(3, 0.01)) == []


def test_a_long_speech_comes_in_pieces_the_ear_can_read() -> None:
    pieces = SpeechEnd().add(_talk(PIECE_S * 2.5) + _quiet(1))
    assert len(pieces) == 3
    assert all(len(piece) <= PIECE_S * BYTES_PER_S for piece in pieces)


def test_the_size_of_what_arrives_does_not_matter() -> None:
    sound = _quiet(0.5) + _voice(1) + _quiet(1)
    small = SpeechEnd()
    pieces = [one for at in range(0, len(sound), 1000) for one in small.add(sound[at : at + 1000])]
    assert pieces == SpeechEnd().add(sound)


def test_what_was_said_meanwhile_is_forgotten() -> None:
    end = SpeechEnd()
    end.add(_voice(1))
    end.forget()
    assert not end.is_speaking and end.add(_quiet(1)) == []
