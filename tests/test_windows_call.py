"""Le son d'un appel sous Windows : le téléphone, qui s'y entend, la fin de l'appel."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from array import array
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from threading import Event, Lock, Thread
from types import SimpleNamespace

import pytest

from modules.autonomous_actions.adapters import phone_link, phone_sound, windows_call
from modules.autonomous_actions.adapters.phone_link import (
    AppNotReady,
    OngoingCall,
    _WindowsKeypad,
)
from modules.autonomous_actions.adapters.phone_sound import (
    PhoneSound,
    has_headset,
    has_phone,
    linked_phones,
)
from modules.autonomous_actions.adapters.windows_call import WindowsCall, create_windows_call
from shared.launcher.actions_controls import TalkNeed
from shared.voice.ear import BYTES_PER_S

PHONE = PhoneSound("vers lui", "de lui")
# Relié aussi, mais ce n'est pas lui qui appelle.
OTHER = PhoneSound("vers l'autre", "de l'autre")


class FakeSound:
    """`shared.voice.windows_sound`, sans Windows."""

    def __init__(self) -> None:
        # Le micro de la personne, coupé par elle ou non. `None` : aucun micro.
        self.is_muted: bool | None = False
        # Windows fait passer l'appel par ce PC, et le micro de la personne dans l'appel.
        self.is_here = self.is_person_heard = True
        # Windows refuse de faire taire ce micro dans l'appel.
        self.is_refused = False
        # Combien de regards avant qu'il se taise, et les sorties du dernier.
        self.looks = 0
        self.silenced: set[str] = set()
        self.sounds: list[bytes] = []
        self.played: list[tuple[str, bytes]] = []
        self.listened: list[str] = []
        # Combien de fois la liaison se coupe aussitôt.
        self.losses = 0
        # Combien de fois elle se coupe après le premier morceau d'une phrase.
        self.cuts = 0
        # Combien de fois l'écoute se fige après avoir donné ses sons.
        self.freezes = 0
        self.is_listening = False

    def is_microphone_muted(self) -> bool:
        if self.is_muted is None:
            raise OSError
        return self.is_muted

    def is_used(self, device: str) -> bool:
        assert device in (PHONE.from_other, OTHER.from_other)
        return self.is_here and device == PHONE.from_other

    def is_alone(self, device: str) -> bool:
        assert device == PHONE.to_other
        return not self.is_person_heard

    def silence_others(self, find: Callable[[], Iterable[str]], stopped: Event) -> None:
        if self.is_refused:
            raise OSError("refus")
        while not stopped.wait(0.001):
            self.silenced, self.looks = set(find()), self.looks - 1
            if PHONE.to_other in self.silenced and self.looks < 0:
                self.is_person_heard = False
        self.is_person_heard = True

    def listen_to(self, device: str, on_sound: Callable[[bytes], None], stopped: Event) -> None:
        self.listened.append(device)
        if self.losses:
            self.losses -= 1
            raise OSError
        for sound in self.sounds:
            on_sound(sound)
        if self.freezes:
            self.freezes -= 1
            raise OSError
        # Une fois tout envoyé : le test compte ce qui est arrivé.
        self.is_listening = True
        stopped.wait(5)
        self.is_listening = False

    def play(self, sound: Iterable[bytes], device: str, stopped: Event) -> None:
        assert not stopped.is_set() and not self.is_person_heard
        for piece in sound:
            self.played.append((device, piece))
            if self.cuts:
                self.cuts -= 1
                raise OSError


class FakeOngoing:
    """L'appel dans l'appli : ce que chaque regard y voit."""

    def __init__(self, *seen: bool | None) -> None:
        self.seen = list(seen)

    def _look(self) -> bool:
        seen = self.seen.pop(0) if len(self.seen) > 1 else self.seen[0]
        if seen is None:
            raise AppNotReady
        return seen

    is_on = hang_up = _look


@pytest.fixture
def sound(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeSound]:
    fake, line_of, lines = FakeSound(), windows_call._Line, []

    def opened(stopped: Event) -> object:
        lines.append(line_of(stopped))
        return lines[-1]

    monkeypatch.setattr(windows_call, "_Line", opened)
    monkeypatch.setitem(sys.modules, "shared.voice.windows_sound", fake)
    _link(monkeypatch, PHONE)
    monkeypatch.setattr(windows_call, "_WATCH_EVERY_S", 0.001)
    monkeypatch.setattr(windows_call, "_RETRY_S", 0.001)
    monkeypatch.setattr(windows_call, "_HANG_UP_S", 0.05)
    monkeypatch.setattr(windows_call, "_GONE_S", 0.3)
    monkeypatch.setattr(windows_call, "_SETTLES_S", 0.001)
    monkeypatch.setattr(windows_call, "_HEAR_S", 0.05)
    monkeypatch.setattr(windows_call, "_LINK_S", 0.05)
    _show(monkeypatch, True)
    yield fake
    # Un essai raté laisse sa ligne ouverte. Encore en route, un de ses fils chercherait le vrai
    # son de Windows, et ôterait le faux de l'essai suivant : vu sur le Mac de GitHub, plus lent.
    for line in lines:
        line.close()
    _wait(lambda: all(one.name != "call-line" for one in threading.enumerate()))


def _link(monkeypatch: pytest.MonkeyPatch, *seen: PhoneSound | None) -> None:
    """Le téléphone relié : ce que chaque regard y voit. Plusieurs fils regardent."""
    left, lock = list(seen), Lock()

    def linked() -> list[PhoneSound]:
        with lock:
            phone = left.pop(0) if len(left) > 1 else left[0]
        return [] if phone is None else [phone]

    monkeypatch.setattr(windows_call, "linked_phones", linked)


def _show(monkeypatch: pytest.MonkeyPatch, *seen: bool | None) -> None:
    monkeypatch.setattr(windows_call, "OngoingCall", lambda: FakeOngoing(*seen))


def _wait(condition: Callable[[], bool]) -> None:
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, "rien ne s'est passé"
        time.sleep(0.002)


# ─── Le téléphone ─────────────────────────────────────────────────────────────

_PIXEL = r"{1}.BTHENUM\{0000111F-0000-1000-8000-00805F9B34FB}_VID&000100E0\7&1"
_HEADSET = r"{1}.BTHENUM\{0000111E-0000-1000-8000-00805F9B34FB}_VID&0002054C\7&2"
_OLD_PHONE = _PIXEL.replace("7&1", "7&3")
# Windows ajoute parfois d'autres signes à l'état.
_THERE, _GONE = 0x10000001, 0x10000004


class FakeRegistry:
    """`winreg` : les appareils de son que Windows connaît."""

    HKEY_LOCAL_MACHINE = object()

    def __init__(self, outputs: dict[str, tuple[str, int]], inputs: dict[str, tuple[str, int]]):
        self._sides = {"Render": outputs, "Capture": inputs}

    @contextmanager
    def OpenKey(self, root: object, path: str) -> Iterator[tuple[str, ...]]:  # noqa: N802
        assert root is self.HKEY_LOCAL_MACHINE
        yield tuple(path.partition("Audio\\")[2].split("\\"))

    def QueryInfoKey(self, key: tuple[str, ...]) -> tuple[int, int, int]:  # noqa: N802
        return len(self._sides[key[0]]), 0, 0

    def EnumKey(self, key: tuple[str, ...], at: int) -> str:  # noqa: N802
        return list(self._sides[key[0]])[at]

    def QueryValueEx(self, key: tuple[str, ...], name: str) -> tuple[object, int]:  # noqa: N802
        origin, state = self._sides[key[0]][key[1]]
        if name == "DeviceState":
            return state, 4
        if not origin:
            raise FileNotFoundError
        return origin, 1


@pytest.mark.parametrize(
    ("outputs", "inputs", "phones", "is_known"),
    [
        (
            {"{haut}": ("", _THERE), "{a}": (_HEADSET, _THERE), "{b}": (_PIXEL, _THERE)},
            {"{c}": (_HEADSET, _THERE), "{d}": (_PIXEL, _THERE)},
            [PhoneSound("{0.0.0.00000000}.{b}", "{0.0.1.00000000}.{d}")],
            True,
        ),
        # Sa liaison dort : il est connu, et reviendra pour l'appel.
        ({"{b}": (_PIXEL, _GONE)}, {"{d}": (_PIXEL, _GONE)}, [], True),
        # Les deux bouts du même téléphone, jamais ceux de deux.
        ({"{b}": (_PIXEL, _THERE)}, {"{d}": (_OLD_PHONE, _THERE)}, [], True),
        (
            {"{b}": (_PIXEL, _THERE), "{e}": (_OLD_PHONE, _THERE)},
            {"{f}": (_OLD_PHONE, _THERE), "{d}": (_PIXEL, _THERE)},
            [
                PhoneSound("{0.0.0.00000000}.{e}", "{0.0.1.00000000}.{f}"),
                PhoneSound("{0.0.0.00000000}.{b}", "{0.0.1.00000000}.{d}"),
            ],
            True,
        ),
        ({"{a}": (_HEADSET, _THERE)}, {"{c}": (_HEADSET, _THERE)}, [], False),
        ({}, {}, [], False),
    ],
    ids=["relié", "en veille", "un bout de chacun", "deux téléphones", "casque", "rien"],
)
def test_the_linked_phones_are_found(
    sound: FakeSound,
    monkeypatch: pytest.MonkeyPatch,
    outputs: dict[str, tuple[str, int]],
    inputs: dict[str, tuple[str, int]],
    phones: list[PhoneSound],
    is_known: bool,
) -> None:
    del sound
    monkeypatch.setattr(phone_sound.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winreg", FakeRegistry(outputs, inputs))
    assert (linked_phones(), has_phone()) == (phones, is_known)
    is_headset_there = any(_HEADSET in values for values in inputs.values())
    assert has_headset() is is_headset_there
    need = TalkNeed.HEADSET if is_headset_there else None
    assert WindowsCall().need is (need if is_known else TalkNeed.PHONE)


@pytest.mark.parametrize(("state", "need"), [(_THERE, TalkNeed.HEADSET), (_GONE, None)])
def test_a_headset_only_matters_while_it_is_connected(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch, state: int, need: TalkNeed | None
) -> None:
    """« Mobile connecté » dit lui-même qu'il n'appelle pas avec un casque Bluetooth."""
    del sound
    monkeypatch.setattr(phone_sound.sys, "platform", "win32")
    inputs = {"{c}": (_HEADSET, state), "{d}": (_PIXEL, _GONE)}
    monkeypatch.setitem(sys.modules, "winreg", FakeRegistry({"{b}": (_PIXEL, _GONE)}, inputs))
    assert WindowsCall().need is need


# ─── Qui s'entend dans l'appel ────────────────────────────────────────────────


@pytest.mark.parametrize("is_muted", [True, False, None])
def test_a_muted_microphone_is_said_before_the_call(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch, is_muted: bool | None
) -> None:
    """Relevé dans un vrai appel : micro coupé, Windows ne laisse plus rien entendre de l'autre."""
    monkeypatch.setattr(windows_call, "has_phone", lambda: True)
    monkeypatch.setattr(windows_call, "has_headset", lambda: False)
    sound.is_muted = is_muted
    assert WindowsCall().need is (TalkNeed.MICROPHONE if is_muted else None)


@pytest.mark.parametrize(("seen", "is_lost"), [((True,), True), ((True, True, False), False)])
def test_a_microphone_muted_during_the_call_ends_it(
    sound: FakeSound,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    seen: tuple[bool, ...],
    is_lost: bool,
) -> None:
    """Sinon Iris croirait que personne ne parle, et raccrocherait au nez de quelqu'un."""
    del sound
    caplog.set_level(logging.INFO)
    left = list(seen)
    look = lambda: left.pop(0) if len(left) > 1 else left[0]  # noqa: E731
    monkeypatch.setattr(windows_call, "_is_microphone_muted", look)
    line = WindowsCall().open_line(Event())
    time.sleep(0.03)
    # Avant l'appel, la fiche le dit déjà : il sera peut-être rouvert d'ici là.
    assert not line._has_failed and len(left) == len(seen)
    line.hear()
    if is_lost:
        _wait(lambda: line._has_failed)
        with pytest.raises(OSError, match="perdue"):
            line.hear()
    else:
        # Un appui de trop sur une touche, aussitôt repris.
        _wait(lambda: len(left) == 1)
        time.sleep(0.03)
        assert line.hear() and not line._has_failed
    line.close()
    assert ("le micro de ce PC est coupé" in caplog.text) is is_lost


def test_the_other_only_hears_iris_until_the_line_closes(sound: FakeSound) -> None:
    line = WindowsCall().open_line(Event())
    time.sleep(0.02)
    # L'appel n'est pas parti : en ce moment, ce serait celui de la personne.
    assert sound.is_person_heard and sound.silenced == set()
    line.hear()
    _wait(lambda: not sound.is_person_heard)
    line.close()
    # Tout de suite : la personne a repris la main, et parle déjà.
    assert sound.is_person_heard
    line.close()
    assert sound.is_person_heard


def test_a_line_never_listened_to_closes(sound: FakeSound) -> None:
    WindowsCall().open_line(Event()).close()
    assert sound.is_person_heard and sound.listened == []


def test_iris_waits_until_the_person_is_no_longer_heard(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sinon l'autre entendrait deux voix, et la pièce."""
    monkeypatch.setattr(windows_call, "_LINK_S", 5)
    sound.looks = 20
    line = WindowsCall().open_line(Event())
    line.hear()
    line.play([b"son"])
    assert sound.played == [(PHONE.to_other, b"son")] and sound.looks < 0
    line.close()


def test_iris_never_talks_over_the_person(
    sound: FakeSound, caplog: pytest.LogCaptureFixture
) -> None:
    """Windows dit oui, et on l'entend quand même."""
    caplog.set_level(logging.INFO)
    sound.looks = 1_000_000
    line = WindowsCall().open_line(Event())
    line.hear()
    with pytest.raises(OSError, match="perdu"):
        line.play([b"son"])
    line.close()
    assert sound.played == [] and "Iris n'y parle plus" in caplog.text


def test_a_person_who_cannot_be_silenced_gets_the_call(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """La carte dit le contraire : ne pas attendre de devoir parler pour s'arrêter."""
    monkeypatch.setattr(windows_call, "_LINK_S", 60)
    sound.is_refused = True
    line = WindowsCall().open_line(Event())
    with pytest.raises(OSError, match="perdue"):
        for _ in range(100):
            line.hear()
    with pytest.raises(OSError, match="appel perdu"):
        line.play([b"son"])
    line.close()
    assert sound.played == [] and "La personne s'entend peut-être dans l'appel" in caplog.text


def test_only_the_phone_on_the_call_is_used(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deux téléphones reliés au PC : le micro ne doit partir par aucun des deux."""
    monkeypatch.setattr(windows_call, "linked_phones", lambda: [OTHER, PHONE])
    monkeypatch.setattr(windows_call, "_LINK_S", 5)
    sound.sounds = [b"abcd"]
    line = WindowsCall().open_line(Event())
    _wait(lambda: line.hear() == b"abcd")
    line.play([b"son"])
    assert sound.listened == [PHONE.from_other] and sound.played == [(PHONE.to_other, b"son")]
    assert sound.silenced == {PHONE.to_other, OTHER.to_other}
    line.close()


def test_iris_only_listens_once_the_call_is_on_this_pc(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Relevé dans de vrais appels : ouverte avant, l'écoute renvoie l'appel au téléphone."""
    monkeypatch.setattr(windows_call, "_SETTLES_S", 0.1)
    sound.is_here = False
    line = WindowsCall().open_line(Event())
    line.hear()
    time.sleep(0.03)
    assert sound.listened == []
    arrived = time.monotonic()
    sound.is_here = True
    _wait(lambda: sound.is_listening)
    # La moitié suffit : sous Python 3.11, l'horloge de Windows avance par pas de 16 ms.
    assert time.monotonic() - arrived > 0.05
    line.close()


@pytest.mark.skipif(sys.platform != "win32", reason="son de Windows")
@pytest.mark.parametrize("is_muted", [True, False])
def test_the_microphone_looked_at_is_the_one_for_calls(
    monkeypatch: pytest.MonkeyPatch, is_muted: bool
) -> None:
    """Un PC a souvent deux micros, et Windows en retient un pour les appels."""
    from shared.voice import windows_sound

    asked: list[tuple[int, int]] = []

    def default(side: int, use: int) -> str:
        asked.append((side, use))
        return "micro"

    def opened(device: str, kind: object) -> SimpleNamespace:
        assert (device, kind) == ("micro", windows_sound._Volume)
        return SimpleNamespace(GetMute=lambda: is_muted)

    devices = SimpleNamespace(GetDefaultAudioEndpoint=default)
    monkeypatch.setattr(windows_sound, "_with_devices", lambda work: work(devices))
    monkeypatch.setattr(windows_sound, "_opened", opened)
    assert windows_sound.is_microphone_muted() is is_muted
    # Une entrée, et pour les appels : les numéros de Windows.
    assert asked == [(1, 2)]


def _refused() -> Exception:
    import comtypes

    return comtypes.COMError(-2147024891, "", (None,) * 5)


class FakeSession:
    """Un programme qui se sert d'un appareil, vu par Windows."""

    def __init__(self, program: int, state: int = 1, *, is_muted: bool = False) -> None:
        self.program, self.state, self.is_muted = program, state, is_muted
        # Combien de fois Windows refuse de le faire taire, ou de lui rendre la parole.
        self.refusals = 0

    def QueryInterface(self, _kind: object) -> FakeSession:  # noqa: N802
        return self

    def GetProcessId(self) -> int:  # noqa: N802
        return self.program

    def GetState(self) -> int:  # noqa: N802
        return self.state

    def GetMute(self) -> bool:  # noqa: N802
        return self.is_muted

    def SetMute(self, is_muted: bool, _context: None) -> None:  # noqa: N802
        if self.refusals:
            self.refusals -= 1
            raise _refused()
        self.is_muted = is_muted


Sessions = dict[str, list[FakeSession]]


@pytest.fixture
def sessions(monkeypatch: pytest.MonkeyPatch) -> Sessions:
    """Qui se sert de chaque appareil présent, pour le vrai code du son de Windows."""
    from shared.voice import windows_sound

    found: Sessions = {"téléphone": []}

    def opened(device: str, _kind: object) -> SimpleNamespace:
        if device not in found:
            raise _refused()
        return SimpleNamespace(GetSessionEnumerator=lambda: listed(list(found[device])))

    def listed(there: list[FakeSession]) -> SimpleNamespace:
        return SimpleNamespace(GetCount=lambda: len(there), GetSession=there.__getitem__)

    monkeypatch.setattr(windows_sound, "_opened", opened)
    monkeypatch.setattr(windows_sound, "_SILENCE_EVERY_S", 0.001)
    devices = SimpleNamespace(GetDevice=lambda name: name)
    monkeypatch.setattr(windows_sound, "_with_devices", lambda work: work(devices))
    return found


@contextmanager
def _silencing(find: Callable[[], Iterable[str]]) -> Iterator[None]:
    """Fait taire les autres le temps du bloc, avec le vrai code."""
    from shared.voice import windows_sound

    stopped = Event()
    work = Thread(target=windows_sound.silence_others, args=(find, stopped))
    work.start()
    try:
        yield
    finally:
        stopped.set()
        work.join(5)
    assert not work.is_alive()


@pytest.mark.skipif(sys.platform != "win32", reason="son de Windows")
def test_only_another_program_at_work_counts(sessions: Sessions) -> None:
    from shared.voice import windows_sound

    there = sessions["téléphone"]
    # Iris elle-même, les sons de Windows, et un programme arrêté.
    there += [FakeSession(os.getpid()), FakeSession(0), FakeSession(7, state=0)]
    assert not windows_sound.is_used("téléphone") and windows_sound.is_alone("téléphone")
    there.append(FakeSession(8, is_muted=True))
    assert windows_sound.is_used("téléphone") and windows_sound.is_alone("téléphone")
    there.append(FakeSession(9))
    assert not windows_sound.is_alone("téléphone")


@pytest.mark.skipif(sys.platform != "win32", reason="son de Windows")
def test_what_iris_silences_is_given_back(
    sessions: Sessions, caplog: pytest.LogCaptureFixture
) -> None:
    """Windows retient qu'un programme était muet : le prochain appel de la personne le serait."""
    caplog.set_level(logging.INFO)
    iris, person = FakeSession(os.getpid()), FakeSession(7)
    # Il revient déjà muet, après une liaison coupée : il resterait muet pour toujours.
    back = FakeSession(8, is_muted=True)
    sessions["téléphone"] += [iris, person, back]
    with _silencing(lambda: ["téléphone"]):
        _wait(lambda: person.is_muted)
        # Il repart sans le dire, et un autre arrive.
        person.is_muted = False
        newcomer = FakeSession(9)
        sessions["téléphone"].append(newcomer)
        _wait(lambda: person.is_muted and newcomer.is_muted)
    assert not (iris.is_muted or person.is_muted or back.is_muted or newcomer.is_muted)
    # De quoi savoir, après un vrai appel, si la personne s'entendait.
    assert caplog.text.count("ne s'entend plus") == 3
    assert caplog.text.count("s'entend de nouveau") == 3


@pytest.mark.skipif(sys.platform != "win32", reason="son de Windows")
def test_a_program_that_stops_is_given_back_at_once(sessions: Sessions) -> None:
    """Relevé dans six appels : Windows s'arrête avant la fin, et la liaison peut se couper."""
    person = FakeSession(7)
    sessions["téléphone"].append(person)
    with _silencing(lambda: ["téléphone"]):
        _wait(lambda: person.is_muted)
        person.state = 0
        _wait(lambda: not person.is_muted)
        # Il reprend : on le fait taire encore.
        person.state = 1
        _wait(lambda: person.is_muted)
    assert not person.is_muted


@pytest.mark.skipif(sys.platform != "win32", reason="son de Windows")
def test_every_phone_is_silenced_even_one_that_comes_back(sessions: Sessions) -> None:
    first, second = FakeSession(7), FakeSession(7)
    sessions["téléphone"].append(first)
    sessions["autre téléphone"] = [second]
    # Parti entre le moment où on l'a trouvé et le regard.
    there = ["disparu", "téléphone", "autre téléphone"]
    with _silencing(lambda: list(there)):
        _wait(lambda: first.is_muted and second.is_muted)
        there.remove("disparu")
        there.remove("téléphone")
        del sessions["téléphone"]
        back = FakeSession(7)
        time.sleep(0.01)
        assert not back.is_muted and second.is_muted
        sessions["téléphone"] = [back]
        there.append("téléphone")
        _wait(lambda: back.is_muted)
    assert not (back.is_muted or second.is_muted)


@pytest.mark.skipif(sys.platform != "win32", reason="son de Windows")
@pytest.mark.parametrize("refusals", [1, 1_000_000])
def test_a_refusal_that_lasts_is_said(
    sessions: Sessions, monkeypatch: pytest.MonkeyPatch, refusals: int
) -> None:
    """Un essai raté ne compte pas. S'il dure, la personne s'entend, et il faut le dire."""
    from shared.voice import windows_sound

    monkeypatch.setattr(windows_sound, "_REFUSED_S", 0.1)
    stubborn, other = FakeSession(7), FakeSession(8)
    stubborn.refusals = refusals
    sessions["téléphone"] += [stubborn, other]
    if refusals == 1:
        with _silencing(lambda: ["téléphone"]):
            _wait(lambda: stubborn.is_muted)
            time.sleep(0.15)
            assert stubborn.is_muted
    else:
        looks: list[bool] = []

        def find() -> list[str]:
            looks.append(other.is_muted)
            return ["téléphone"]

        with pytest.raises(OSError, match="refusé"):
            windows_sound.silence_others(find, Event())
        # Un seul refuse : l'autre s'est tu quand même.
        assert all(looks[1:])
    assert not (stubborn.is_muted or other.is_muted)


@pytest.mark.skipif(sys.platform != "win32", reason="son de Windows")
def test_a_person_left_silent_is_noted(
    sessions: Sessions, caplog: pytest.LogCaptureFixture
) -> None:
    person, other = FakeSession(7), FakeSession(8)
    sessions["téléphone"] += [person, other]
    with _silencing(lambda: ["téléphone"]):
        _wait(lambda: person.is_muted and other.is_muted)
        sessions.clear()
        person.refusals = 1_000_000
    # L'autre retrouve la parole malgré tout.
    assert person.is_muted and not other.is_muted
    assert "resté muet (0x80070005)" in caplog.text


# ─── L'appel ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("seen", "is_on"), [((None, True), True), ((False,), False)])
def test_a_call_already_there_is_seen(
    monkeypatch: pytest.MonkeyPatch,
    seen: tuple[bool | None, ...],
    is_on: bool,
) -> None:
    monkeypatch.setattr(windows_call, "_RETRY_S", 0.001)
    _show(monkeypatch, *seen)
    assert WindowsCall().is_on_call() is is_on


def test_an_app_that_does_not_answer_is_not_taken_for_free(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(windows_call, "_RETRY_S", 0.001)
    monkeypatch.setattr(windows_call, "_HANG_UP_S", 0.02)
    ongoing = FakeOngoing(None)
    monkeypatch.setattr(windows_call, "OngoingCall", lambda: ongoing)
    with pytest.raises(OSError, match="muette"):
        WindowsCall().is_on_call()


@pytest.mark.skipif(sys.platform != "win32", reason="son de Windows")
def test_a_frozen_output_does_not_hold_the_call(monkeypatch: pytest.MonkeyPatch) -> None:
    from shared.voice import windows_sound

    monkeypatch.setattr(windows_sound, "_STUCK_S", 0.05)
    full = SimpleNamespace(GetBufferSize=lambda: 100, GetCurrentPadding=lambda: 100)
    with pytest.raises(OSError, match="figée"):
        windows_sound._pour(full, None, bytes(8), Event())


def test_the_line_hears_forgets_and_plays(sound: FakeSound) -> None:
    second = bytes(BYTES_PER_S)
    sound.sounds = [b"abcd", second, b"efgh"]
    line = WindowsCall().open_line(Event())
    # Rien n'est ouvert avant que l'appel soit parti.
    time.sleep(0.02)
    assert not sound.listened
    line.hear()
    _wait(lambda: sound.is_listening)
    sound_after = [b"abcd", second, b"efgh"]
    for one in sound_after:
        line._on_sound(one)
    line.forget(0.5)
    heard = line.hear()
    assert len(heard) == BYTES_PER_S // 2 and heard.endswith(b"efgh")
    # Rien n'arrive : le temps passe quand même.
    assert line.hear() and not any(line.hear())
    line.play([b"son", b"suite"])
    said = [(PHONE.to_other, b"son"), (PHONE.to_other, b"suite")]
    assert (sound.listened, sound.played) == ([PHONE.from_other], said)
    line.close()
    _wait(lambda: not sound.is_listening)


@pytest.mark.parametrize(("loudness", "has_sound"), [(0.0, False), (0.001, False), (0.08, True)])
def test_the_line_knows_if_the_phone_lets_anything_through(
    sound: FakeSound,
    caplog: pytest.LogCaptureFixture,
    loudness: float,
    has_sound: bool,
) -> None:
    """Relevé dans un vrai appel : du vide, puis une voix à 0,08."""
    caplog.set_level(logging.INFO)
    empty = bytes(BYTES_PER_S)
    sound.sounds = [empty, array("f", [0.0, -loudness] * 8_000).tobytes(), empty]
    line = WindowsCall().open_line(Event())
    assert not line.has_sound()
    line.hear()
    _wait(lambda: sound.is_listening and line._heard_s == 3)
    assert line.has_sound() is has_sound
    line.close()
    # De quoi comprendre un essai raté, sans rien de ce qui s'est dit.
    _wait(lambda: f"3 s reçues, force {loudness:.3f} au plus" in caplog.text)


def test_a_link_cut_for_a_moment_is_taken_back(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(windows_call, "_LINK_S", 5)
    _link(monkeypatch, None, PHONE)
    sound.losses, sound.sounds = 2, [b"abcd"]
    line = WindowsCall().open_line(Event())
    _wait(lambda: line.hear() == b"abcd")
    assert len(sound.listened) == 3
    line.close()


def test_a_frozen_line_is_opened_again(sound: FakeSound, caplog: pytest.LogCaptureFixture) -> None:
    """Essai du 2027-01-02 : cinq secondes de vide, puis plus rien. « Hallo » n'est pas arrivé."""
    caplog.set_level(logging.INFO)
    sound.sounds, sound.freezes = [bytes(BYTES_PER_S)], 3
    line = WindowsCall().open_line(Event())
    line.hear()
    _wait(lambda: sound.is_listening)
    assert len(sound.listened) == 4 and line._heard_s == 4
    line.close()
    # Le journal dit quand, pour comprendre le prochain essai.
    assert caplog.text.count("le son arrive") == 4
    assert caplog.text.count("le son ne vient plus") == 3


def test_iris_keeps_listening_while_nobody_has_answered(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le son n'arrive parfois qu'une fois l'appel décroché, bien après la sonnerie."""
    _link(monkeypatch, None)
    line = WindowsCall().open_line(Event())
    line.hear()
    # Bien plus que le temps laissé à une liaison perdue.
    time.sleep(0.15)
    assert not any(line.hear())
    sound.sounds = [b"abcd"]
    _link(monkeypatch, PHONE)
    _wait(lambda: line.hear() == b"abcd")
    line.close()


def test_a_call_is_not_over_while_its_sound_arrives(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le bouton pour raccrocher disparaît parfois : hors d'un appel, le téléphone se tait."""
    _show(monkeypatch, True, False)
    sound.sounds = [bytes(BYTES_PER_S)]
    line = WindowsCall().open_line(Event())
    line.hear()
    _wait(lambda: sound.is_listening)
    time.sleep(0.1)
    assert not line.is_over()
    line._is_flowing = False
    _wait(line.is_over)
    line.close()


@pytest.mark.skipif(sys.platform != "win32", reason="son de Windows")
@pytest.mark.parametrize("is_frozen", [True, False])
def test_an_input_that_gives_nothing_is_frozen(
    monkeypatch: pytest.MonkeyPatch, is_frozen: bool
) -> None:
    """Relevé hors appel : aucune erreur, et pas un octet en vingt-deux secondes."""
    from shared.voice import windows_sound

    def captured(*_: object) -> Iterator[bytes]:
        for _round in range(20):
            time.sleep(0.01)
            # Une pause plus courte ne compte pas.
            yield b"" if is_frozen or _round % 4 else b"abcd"

    monkeypatch.setattr(windows_sound, "_MUTE_S", 0.1)
    monkeypatch.setattr(windows_sound, "_captured", captured)
    heard: list[bytes] = []
    devices = SimpleNamespace(GetDevice=lambda name: name)
    if is_frozen:
        with pytest.raises(OSError, match="figée"):
            windows_sound._listen_to(devices, "entrée", heard.append, Event())
    else:
        windows_sound._listen_to(devices, "entrée", heard.append, Event())
    assert len(heard) == (0 if is_frozen else 5)


def test_a_sentence_goes_on_after_a_short_cut(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La liaison revient souvent d'elle-même : quelqu'un attend la suite au bout du fil."""
    monkeypatch.setattr(windows_call, "_LINK_S", 5)
    _link(monkeypatch, None, None, PHONE)
    sound.cuts = 1
    line = WindowsCall().open_line(Event())
    line.hear()
    line.play([b"son", b"suite"])
    assert [piece for _, piece in sound.played] == [b"son", b"suite"]
    line.close()


def test_a_sentence_is_not_said_to_nobody(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch
) -> None:
    _link(monkeypatch, None)
    stopped = Event()
    line = WindowsCall().open_line(stopped)
    with pytest.raises(OSError, match="perdu"):
        line.play([b"son"])
    # Arrêtée, ou l'autre a raccroché : ce n'est pas une panne.
    monkeypatch.setattr(windows_call, "_LINK_S", 60)
    line._is_over = True
    line.play([b"son"])
    line._is_over = False
    stopped.set()
    line.play([b"son"])
    assert sound.played == []
    line.close()


def test_a_lost_phone_is_said_once_everything_is_heard(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch
) -> None:
    del sound
    _link(monkeypatch, None)
    line = WindowsCall().open_line(Event())
    line.hear()
    voice = array("f", [0.1]).tobytes()
    line._on_sound(voice)
    _wait(lambda: line._has_failed)
    assert line.hear() == voice
    with pytest.raises(OSError, match="écoute"):
        line.hear()
    line.close()


@pytest.mark.parametrize(
    ("seen", "is_over"),
    [
        ((True, True, False), True),
        # Un clignotement de l'appli n'est pas un appel fini.
        ((True, False, True), False),
        ((True, None), False),
        # Jamais vu : Iris n'en sait rien.
        ((False,), False),
    ],
)
def test_the_line_knows_when_the_other_hangs_up(
    sound: FakeSound,
    monkeypatch: pytest.MonkeyPatch,
    seen: tuple[bool | None, ...],
    is_over: bool,
) -> None:
    del sound
    _show(monkeypatch, *seen)
    line = WindowsCall().open_line(Event())
    if is_over:
        _wait(line.is_over)
    else:
        time.sleep(0.05)
        assert not line.is_over()
    line.close()


@pytest.mark.parametrize(
    ("seen", "is_done"),
    [
        ((None, False, True, None, True, False), True),
        ((False,), False),
        ((None,), False),
        # Appuyé, mais un appel dure encore.
        ((True,), False),
    ],
)
def test_hanging_up_waits_for_the_button(
    sound: FakeSound,
    monkeypatch: pytest.MonkeyPatch,
    seen: tuple[bool | None, ...],
    is_done: bool,
) -> None:
    del sound
    if is_done:
        # Assez pour une machine lente.
        monkeypatch.setattr(windows_call, "_HANG_UP_S", 5)
    _show(monkeypatch, *seen)
    assert WindowsCall().hang_up() is is_done


def test_hanging_up_takes_longer_than_pressing(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Relevé dans six appels : le bouton ne part que quatre à six secondes après l'appui."""
    del sound
    monkeypatch.setattr(windows_call, "_GONE_S", 5)
    pressed: list[float] = []

    class Slow:
        def hang_up(self) -> bool:
            pressed.append(time.monotonic())
            return True

        def is_on(self) -> bool:
            # Plus que `_HANG_UP_S`.
            return time.monotonic() < pressed[0] + 0.15

    monkeypatch.setattr(windows_call, "OngoingCall", Slow)
    assert WindowsCall().hang_up() and len(pressed) == 1


def test_an_app_that_cannot_be_read_does_not_break_the_end(
    sound: FakeSound, monkeypatch: pytest.MonkeyPatch
) -> None:
    del sound

    def broken() -> None:
        raise RuntimeError

    monkeypatch.setattr(windows_call, "OngoingCall", broken)
    assert not WindowsCall().hang_up()


@pytest.mark.parametrize("system", ["Darwin", "Linux"])
def test_elsewhere_the_person_talks(monkeypatch: pytest.MonkeyPatch, system: str) -> None:
    monkeypatch.setattr(windows_call.platform, "system", lambda: system)
    assert create_windows_call() is None


@pytest.mark.parametrize("name", [*phone_link._END_BUTTONS, None])
def test_only_the_hang_up_button_is_pressed(name: str | None) -> None:
    pressed: list[str] = []

    class Page(OngoingCall):
        def __init__(self) -> None:
            pass

        def _ask(self, question):  # type: ignore[no-untyped-def]
            return question()

        def _windows(self, class_name: str = ""):  # type: ignore[no-untyped-def]
            assert not class_name
            yield from ("fenêtre", "bandeau")

        def _find(self, window: object, automation_id: str) -> object | None:
            return automation_id if (window, automation_id) == ("bandeau", name) else None

        def _pattern(self, element: str, kind: str) -> SimpleNamespace:
            assert kind == "Invoke"
            return SimpleNamespace(Invoke=lambda: pressed.append(element))

    call = Page()
    assert call.is_on() is call.hang_up() is (name is not None)
    assert pressed == ([] if name is None else [name])


_CARD = {"DialConfirmationDisplayName": "+33 6 39 98 00 18", "DialConfirmationDialButton": ""}
_CONTACT = _CARD | {
    "DialConfirmationDisplayName": "Martial",
    "DialConfirmationPhoneNumber": "+33 6 39 98 00 19",
}
_DIALER = {"AccumulatorTextBlock": "+33 6 39 98 00 17", "ButtonCall": "", "TextBox": "Martial"}
_TAB = {"CallingNodeAutomationId": "", "TextBox": "+33 6 39 98 00 18"}


@pytest.mark.skipif(sys.platform != "win32", reason="fenêtres de Windows")
@pytest.mark.parametrize(
    ("windows", "number", "touched"),
    [
        # Relevé dans l'appli le 2027-01-02 : le lien ouvre une petite fenêtre, devant ou derrière.
        ([_CARD, _DIALER], "+33 6 39 98 00 18", ["DialConfirmationDialButton"]),
        ([_DIALER, _CARD], "+33 6 39 98 00 18", ["DialConfirmationDialButton"]),
        ([_DIALER, _CONTACT], "+33 6 39 98 00 19", ["DialConfirmationDialButton"]),
        # La liaison dormait : le numéro est au grand clavier.
        ([_DIALER | _TAB], "+33 6 39 98 00 17", ["ButtonCall"]),
        # Une autre page. La recherche de contacts n'est pas le numéro appelé.
        ([_TAB], None, ["CallingNodeAutomationId"]),
        ([], None, []),
    ],
)
def test_the_number_read_is_the_one_its_button_calls(
    windows: list[dict[str, str]], number: str | None, touched: list[str]
) -> None:
    seen: list[str] = []

    class Page(_WindowsKeypad):
        def __init__(self) -> None:
            self._button = None

        def _ask(self, question):  # type: ignore[no-untyped-def]
            return question()

        def _windows(self, class_name: str = ""):  # type: ignore[no-untyped-def]
            yield from windows

        def _find(self, window: dict[str, str], automation_id: str) -> SimpleNamespace | None:
            if automation_id not in window:
                return None
            name = window[automation_id]
            return SimpleNamespace(id=automation_id, CurrentName=name, CurrentIsEnabled=True)

        def _pattern(self, element: SimpleNamespace, kind: str) -> SimpleNamespace:
            def touch() -> None:
                seen.append(element.id)

            return SimpleNamespace(Invoke=touch, Select=touch)

    keypad = Page()
    if number is None:
        with pytest.raises(AppNotReady):
            keypad.number()
        assert not keypad.press_call()
    else:
        assert keypad.number() == number
        assert keypad.press_call()
    assert seen == touched
