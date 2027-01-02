"""Une conversation au téléphone : qui parle quand, et comment elle se termine."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from threading import Event

import numpy
import pytest

from modules.autonomous_actions.use_cases.call_talk import Errand, Reply, Turn, hello, sorry, wait
from modules.autonomous_actions.use_cases.hold_call import (
    CallEnd,
    CallResult,
    CallTools,
    hold_call,
)
from shared.ask_ai import AiError, AiProblem
from shared.voice.ear import BYTES_PER_S, SAMPLE_RATE
from shared.voice.phone_tone import is_tone

ERRAND = Errand("demande s'il est libre vendredi", "Ada", "Thomas")
ASK, BYE = Reply("Êtes-vous libre vendredi ?"), Reply("Merci, au revoir.", True, "Libre.")


def _sound(seconds: float, loudness: float) -> bytes:
    points = numpy.random.default_rng(1).normal(0, loudness, int(seconds * SAMPLE_RATE))
    return bytes(points.astype(numpy.float32).tobytes())


SPEECH, SILENCE = _sound(1.0, 0.2), _sound(1.0, 0.0005)
_LONG_SILENCE = _sound(5.0, 0.0005)


class FakeCall:
    """L'autre bout de la ligne : ce qu'il dit avant Iris, puis après chacune de ses phrases."""

    def __init__(self, *sounds: Sequence[bytes], words: Sequence[str] = ()) -> None:
        self._sounds = [list(sound) for sound in sounds]
        self._words = list(words)
        self.stopped = Event()
        # Ce que l'IA rend, ou lève.
        self.replies: list[Reply | AiError] = [ASK, BYE]
        self.on_think: Callable[[], None] = lambda: None
        # Après combien de phrases d'Iris il raccroche.
        self.hangs_up_after = 99
        self.said: list[str] = []
        self.turns: list[Turn] = []
        self.asked: list[int] = []
        self.heard_s = 0.0
        self.is_deaf = False

    # ─── CallLine ─────────────────────────────────────────────────────────────

    def hear(self) -> bytes:
        stage = min(len(self.said), len(self._sounds) - 1)
        sound = self._sounds[stage].pop(0) if self._sounds[stage] else _LONG_SILENCE
        self.heard_s += len(sound) / BYTES_PER_S
        return sound

    def forget(self, keep_s: float) -> None:
        assert keep_s > 0

    def play(self, sound: Iterable[bytes]) -> None:
        self.said.append(b"".join(sound).decode())

    def is_over(self) -> bool:
        return len(self.said) >= self.hangs_up_after

    def has_sound(self) -> bool:
        return not self.is_deaf

    # ─── Le reste ─────────────────────────────────────────────────────────────

    def _write_down(self, _piece: bytes) -> str:
        return self._words.pop(0) if self._words else ""

    def _speak(self, text: str) -> Iterable[bytes]:
        yield text.encode()

    def _think(self, turns: Sequence[Turn]) -> Reply:
        self.asked.append(len(turns))
        self.on_think()
        reply = self.replies.pop(0)
        if isinstance(reply, AiError):
            raise reply
        return reply

    def hold(self) -> CallResult:
        tools = CallTools(self, self._write_down, self._speak, self._think, self.turns.append)
        return hold_call(tools, ERRAND, "fr", self.stopped)


_TALK = [SILENCE, SPEECH, SILENCE]


def test_iris_waits_introduces_herself_asks_and_says_goodbye() -> None:
    call = FakeCall(_TALK, [], _TALK, words=["Allô ?", "Oui, je suis libre."])
    assert call.hold() == CallResult(CallEnd.DONE, "Libre.")
    # Elle ne parle qu'une fois qu'on a répondu, dit qui elle est, puis pourquoi elle appelle.
    assert call.said == [hello("Ada", "fr"), ASK.say, BYE.say]
    assert [(turn.is_iris, turn.text) for turn in call.turns] == [
        (False, "Allô ?"),
        (True, hello("Ada", "fr")),
        (True, ASK.say),
        (False, "Oui, je suis libre."),
        (True, BYE.say),
    ]


def _tone(seconds: float, *notes_hz: float) -> bytes:
    moments = numpy.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    waves = [0.1 * numpy.sin(2 * numpy.pi * note * moments) for note in notes_hz]
    noise = numpy.frombuffer(_sound(seconds, 0.002), numpy.float32)
    return bytes((sum(waves) + noise).astype(numpy.float32).tobytes())


@pytest.mark.parametrize(
    ("seconds", "notes_hz"),
    # Trois sonneries, occupé, puis le bip d'une messagerie.
    [(1.5, (440,)), (2, (440, 480)), (0.4, (400, 450)), (0.5, (440,)), (0.4, (1000,))],
)
def test_a_tone_is_recognised(seconds: float, notes_hz: tuple[float, ...]) -> None:
    around, tone = _sound(0.7, 0.002), _tone(seconds, *notes_hz)
    assert is_tone(around + tone + around)
    # Quelqu'un répond juste après la sonnerie : il faut l'écouter.
    assert not is_tone(around + tone + SPEECH + around)


@pytest.mark.parametrize("sound", [bytes(4000), SPEECH, SILENCE], ids=["zéro", "voix", "souffle"])
def test_a_voice_or_a_silence_is_not_a_tone(sound: bytes) -> None:
    assert not is_tone(sound)


@pytest.mark.parametrize(
    ("sounds", "words"),
    [
        ([SILENCE], []),
        # Un bruit s'entend, mais ne donne aucun mot.
        ([SILENCE, SPEECH, SILENCE] * 5, []),
        # Essayé avec la vraie oreille : dans une sonnerie, elle entend « Yeah ».
        ([SILENCE, _tone(1.5, 440), SILENCE] * 5, ["Yeah"] * 5),
    ],
    ids=["silence", "bruit", "sonnerie"],
)
def test_a_ringing_phone_is_not_someone(sounds: list[bytes], words: list[str]) -> None:
    call = FakeCall(list(sounds), words=words)
    assert call.hold() == CallResult(CallEnd.NO_ANSWER)
    assert call.said == [] and call.asked == []
    # Le temps d'une dizaine de sonneries, pas plus.
    assert 60 < call.heard_s < 90


def test_a_silent_phone_is_not_someone_who_does_not_answer() -> None:
    """Essai du 2027-01-02 : il avait dit « Hallo », le son n'est jamais arrivé jusqu'au PC."""
    call = FakeCall([])
    call.is_deaf = True
    assert call.hold() == CallResult(CallEnd.NOTHING_HEARD)
    # Il a pu décrocher, ne rien entendre et raccrocher : « personne » serait peut-être faux.
    call = FakeCall([])
    call.is_deaf, call.hangs_up_after = True, 0
    assert call.hold() == CallResult(CallEnd.NOTHING_HEARD)


def test_someone_who_goes_on_is_not_interrupted() -> None:
    """Ce qui arrive pendant que l'IA réfléchit : sa réponse n'y répondait pas."""
    call = FakeCall(_TALK, [SPEECH + SILENCE], _TALK, words=["Allô ?", "Qui ça ?", "Oui."])
    call.replies = [Reply("Trop tôt."), ASK, BYE]
    assert call.hold().end is CallEnd.DONE
    assert "Trop tôt." not in call.said and call.said[1:] == [ASK.say, BYE.say]


def test_whoever_takes_the_call_is_told_it_is_an_ai() -> None:
    """Une annonce d'attente parlait d'abord : la personne qui décroche n'a rien entendu."""
    waiting, hello_ = "Veuillez patienter.", hello("Ada", "fr")
    call = FakeCall(_TALK, [], _TALK, [], _TALK, words=[waiting, "Allô ?", "Oui."])
    call.replies = [ASK, ASK, BYE]
    assert call.hold().end is CallEnd.DONE
    assert call.said == [hello_, ASK.say, hello_, ASK.say, BYE.say]
    # Décroché pendant que l'IA réfléchissait.
    call = FakeCall(_TALK, [SPEECH + SILENCE], [], _TALK, words=[waiting, "Oui, allô ?", "Oui."])
    call.replies = [Reply("Trop tôt."), ASK, BYE]
    assert call.hold().end is CallEnd.DONE
    assert call.said == [hello_, hello_, ASK.say, BYE.say]


def test_an_announcement_that_loops_does_not_empty_the_quota() -> None:
    call = FakeCall(_TALK, [SPEECH + SILENCE] * 500, words=["Restez en ligne."] * 500)
    call.replies = [ASK] * 14 + [BYE] + [ASK] * 500
    call.hold()
    assert len(call.asked) <= 20


@pytest.mark.parametrize("after", [0, 1, 2])
def test_the_other_can_hang_up_at_any_time(after: int) -> None:
    call = FakeCall(_TALK, [], _TALK, words=["Allô ?", "Oui."])
    call.hangs_up_after = after
    assert call.hold().end is (CallEnd.CUT if after else CallEnd.NO_ANSWER)
    # Iris ne parle pas dans le vide.
    assert len(call.said) == after


def test_iris_does_not_wait_for_ever() -> None:
    call = FakeCall(_TALK, [], words=["Allô ?"])
    assert call.hold() == CallResult(CallEnd.CUT)
    assert call.said[-1] == ASK.say


def test_without_the_ai_iris_apologises(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    call = FakeCall(_TALK, [], words=["Allô, mon code est 1234."])
    call.replies = [AiError(AiProblem.FAILED)]
    assert call.hold() == CallResult(CallEnd.AI_FAILED)
    assert call.said[-1] == sorry("Ada", "fr")
    # Rien de ce qui se dit n'est noté.
    assert "1234" not in caplog.text and "Allô" not in caplog.text


@pytest.mark.parametrize(
    ("pauses", "end"),
    [([0.01], CallEnd.DONE), ([0.01, 0.01], CallEnd.AI_FAILED), ([900.0], CallEnd.AI_FAILED)],
)
def test_a_short_limit_is_waited_for_once(pauses: list[float], end: CallEnd) -> None:
    """Celle d'une minute passe ; celle du jour, non."""
    call = FakeCall(_TALK, [], [], _TALK, words=["Allô ?", "Oui."])
    limits = [AiError(AiProblem.LIMIT_REACHED, pause) for pause in pauses]
    call.replies = [*limits, ASK, BYE]
    assert call.hold().end is end
    assert (wait("fr") in call.said) is (pauses[0] < 1)


def test_iris_stops_at_once() -> None:
    call = FakeCall(_TALK, [], words=["Allô ?"])
    call.on_think = call.stopped.set
    assert call.hold() == CallResult(CallEnd.STOPPED)
    assert call.said == [hello("Ada", "fr")]


def test_nothing_more_is_asked_once_stopped() -> None:
    """« Reprendre la main » pendant que la limite d'une minute passe."""
    call = FakeCall(_TALK, [], words=["Allô ?"])
    call.replies = [AiError(AiProblem.LIMIT_REACHED, 0.01), BYE]
    call.on_think = call.stopped.set
    assert call.hold() == CallResult(CallEnd.STOPPED)
    assert len(call.asked) == 1


def test_what_was_said_stays_out_of_repr() -> None:
    assert "Libre" not in repr(CallResult(CallEnd.DONE, "Libre."))
