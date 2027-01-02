"""Le son d'un appel sous Windows : le téléphone, le micro coupé puis rendu, la fin de l'appel."""

from __future__ import annotations

import logging
import sys
import time
from array import array
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from threading import Event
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
    linked_phone,
)
from modules.autonomous_actions.adapters.windows_call import WindowsCall, create_windows_call
from shared.app_settings import SettingsStore
from shared.launcher.actions_controls import TalkNeed
from shared.voice.ear import BYTES_PER_S

PHONE = PhoneSound("vers lui", "de lui")


class FakeSound:
    """`shared.voice.windows_sound`, sans Windows."""

    def __init__(self) -> None:
        # Coupé ou non.
        self.microphones = {"micro": False, "casque": False}
        self.unplugged = ""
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

    def default_microphones(self) -> set[str]:
        return set(self.microphones)

    def is_muted(self, microphone: str) -> bool:
        return self.microphones[microphone]

    def set_muted(self, microphone: str, is_off: bool) -> None:
        if microphone == self.unplugged:
            raise OSError
        self.microphones[microphone] = is_off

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
        assert not stopped.is_set()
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
def sound(monkeypatch: pytest.MonkeyPatch) -> FakeSound:
    fake = FakeSound()
    monkeypatch.setitem(sys.modules, "shared.voice.windows_sound", fake)
    _link(monkeypatch, PHONE)
    monkeypatch.setattr(windows_call, "_WATCH_EVERY_S", 0.001)
    monkeypatch.setattr(windows_call, "_RETRY_S", 0.001)
    monkeypatch.setattr(windows_call, "_HANG_UP_S", 0.05)
    monkeypatch.setattr(windows_call, "_HEAR_S", 0.05)
    monkeypatch.setattr(windows_call, "_LINK_S", 0.05)
    _show(monkeypatch, True)
    return fake


def _link(monkeypatch: pytest.MonkeyPatch, *seen: PhoneSound | None) -> None:
    """Le téléphone relié : ce que chaque regard y voit."""
    left = list(seen)
    monkeypatch.setattr(
        windows_call, "linked_phone", lambda: left.pop(0) if len(left) > 1 else left[0]
    )


def _show(monkeypatch: pytest.MonkeyPatch, *seen: bool | None) -> None:
    monkeypatch.setattr(windows_call, "OngoingCall", lambda: FakeOngoing(*seen))


def _wait(condition: Callable[[], bool]) -> None:
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, "rien ne s'est passé"
        time.sleep(0.002)


@pytest.fixture
def settings(tmp_path: Path) -> SettingsStore:
    return SettingsStore(tmp_path / "settings.json")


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
    ("outputs", "inputs", "phone", "is_known"),
    [
        (
            {"{haut}": ("", _THERE), "{a}": (_HEADSET, _THERE), "{b}": (_PIXEL, _THERE)},
            {"{c}": (_HEADSET, _THERE), "{d}": (_PIXEL, _THERE)},
            PhoneSound("{0.0.0.00000000}.{b}", "{0.0.1.00000000}.{d}"),
            True,
        ),
        # Sa liaison dort : il est connu, et reviendra pour l'appel.
        ({"{b}": (_PIXEL, _GONE)}, {"{d}": (_PIXEL, _GONE)}, None, True),
        # Les deux bouts du même téléphone, jamais ceux de deux.
        ({"{b}": (_PIXEL, _THERE)}, {"{d}": (_OLD_PHONE, _THERE)}, None, True),
        ({"{a}": (_HEADSET, _THERE)}, {"{c}": (_HEADSET, _THERE)}, None, False),
        ({}, {}, None, False),
    ],
    ids=["relié", "en veille", "deux téléphones", "casque", "rien"],
)
def test_the_linked_phone_is_found(
    monkeypatch: pytest.MonkeyPatch,
    settings: SettingsStore,
    outputs: dict[str, tuple[str, int]],
    inputs: dict[str, tuple[str, int]],
    phone: PhoneSound | None,
    is_known: bool,
) -> None:
    monkeypatch.setattr(phone_sound.sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winreg", FakeRegistry(outputs, inputs))
    assert (linked_phone(), has_phone()) == (phone, is_known)
    is_headset_there = any(_HEADSET in values for values in inputs.values())
    assert has_headset() is is_headset_there
    need = TalkNeed.HEADSET if is_headset_there else None
    assert WindowsCall(settings).need is (need if is_known else TalkNeed.PHONE)


@pytest.mark.parametrize(("state", "need"), [(_THERE, TalkNeed.HEADSET), (_GONE, None)])
def test_a_headset_only_matters_while_it_is_connected(
    monkeypatch: pytest.MonkeyPatch, settings: SettingsStore, state: int, need: TalkNeed | None
) -> None:
    """« Mobile connecté » n'appelle pas avec un casque Bluetooth : le PC n'entend rien."""
    monkeypatch.setattr(phone_sound.sys, "platform", "win32")
    inputs = {"{c}": (_HEADSET, state), "{d}": (_PIXEL, _GONE)}
    monkeypatch.setitem(sys.modules, "winreg", FakeRegistry({"{b}": (_PIXEL, _GONE)}, inputs))
    assert WindowsCall(settings).need is need


# ─── Le micro de la personne ──────────────────────────────────────────────────


def test_the_microphone_is_muted_then_given_back(sound: FakeSound, settings: SettingsStore) -> None:
    devices = WindowsCall(settings)
    devices.mute_microphone()
    assert sound.microphones == {"micro": True, "casque": True}
    assert devices.give_microphone_back()
    assert sound.microphones == {"micro": False, "casque": False}
    # Une fois rendu, la personne fait ce qu'elle veut.
    sound.microphones["micro"] = True
    assert devices.give_microphone_back()
    assert sound.microphones["micro"]


def test_a_microphone_already_muted_stays_so(sound: FakeSound, settings: SettingsStore) -> None:
    sound.microphones["casque"] = True
    devices = WindowsCall(settings)
    devices.mute_microphone()
    assert devices.give_microphone_back()
    assert sound.microphones == {"micro": False, "casque": True}


def test_iris_gives_it_back_after_a_crash(sound: FakeSound, settings: SettingsStore) -> None:
    devices = WindowsCall(settings)
    devices.mute_microphone()
    # Coupé deux fois de suite : il revient quand même.
    devices.mute_microphone()
    assert WindowsCall(settings).give_microphone_back()
    assert sound.microphones == {"micro": False, "casque": False}


@pytest.mark.parametrize("kept", ["texte", {"a": "b"}, [5, "", None], 3])
def test_a_damaged_setting_is_ignored(
    sound: FakeSound, settings: SettingsStore, kept: object
) -> None:
    settings.set("actions_muted_microphones", kept)
    assert WindowsCall(settings).give_microphone_back()
    assert sound.microphones == {"micro": False, "casque": False}


def test_an_unplugged_microphone_does_not_keep_the_others(
    sound: FakeSound, settings: SettingsStore
) -> None:
    """Ne lève rien, et n'oublie rien : le prochain essai, ou le prochain démarrage, le rendra."""
    devices = WindowsCall(settings)
    devices.mute_microphone()
    sound.unplugged = "casque"
    assert not devices.give_microphone_back()
    assert sound.microphones == {"micro": False, "casque": True}
    sound.unplugged = ""
    assert WindowsCall(settings).give_microphone_back()
    assert not sound.microphones["casque"]


def test_only_the_microphone_in_use_is_worth_a_word(
    sound: FakeSound, settings: SettingsStore
) -> None:
    devices = WindowsCall(settings)
    assert not devices.is_left_muted()
    devices.mute_microphone()
    sound.unplugged = "casque"
    assert not devices.give_microphone_back() and devices.is_left_muted()
    del sound.microphones["casque"]
    assert not devices.give_microphone_back() and not devices.is_left_muted()


def test_a_microphone_that_stays_open_stops_the_call(
    sound: FakeSound, settings: SettingsStore
) -> None:
    """L'autre entendrait la pièce. Celui qui est déjà coupé reste noté, pour revenir."""
    devices = WindowsCall(settings)
    sound.unplugged = "micro"
    with pytest.raises(OSError):  # noqa: PT011 - le message vient de Windows
        devices.mute_microphone()
    sound.unplugged = ""
    assert devices.give_microphone_back()
    assert sound.microphones == {"micro": False, "casque": False}


# ─── L'appel ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("seen", "is_on"), [((None, True), True), ((False,), False)])
def test_a_call_already_there_is_seen(
    settings: SettingsStore,
    monkeypatch: pytest.MonkeyPatch,
    seen: tuple[bool | None, ...],
    is_on: bool,
) -> None:
    monkeypatch.setattr(windows_call, "_RETRY_S", 0.001)
    _show(monkeypatch, *seen)
    assert WindowsCall(settings).is_on_call() is is_on


def test_an_app_that_does_not_answer_is_not_taken_for_free(
    settings: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(windows_call, "_RETRY_S", 0.001)
    monkeypatch.setattr(windows_call, "_HANG_UP_S", 0.02)
    ongoing = FakeOngoing(None)
    monkeypatch.setattr(windows_call, "OngoingCall", lambda: ongoing)
    with pytest.raises(OSError, match="muette"):
        WindowsCall(settings).is_on_call()


@pytest.mark.skipif(sys.platform != "win32", reason="son de Windows")
@pytest.mark.parametrize(("code", "is_none"), [(0x80070490, True), (0x88890010, False)])
def test_no_microphone_is_not_an_unreadable_one(code: int, is_none: bool) -> None:
    """Illisible, il resterait ouvert pendant l'appel : Iris n'appelle pas."""
    import comtypes

    from shared.voice import windows_sound

    def refuse(*_asked: int) -> None:
        raise comtypes.COMError(code - 2**32, "", (None,) * 5)

    devices = SimpleNamespace(GetDefaultAudioEndpoint=refuse)
    if is_none:
        assert windows_sound._microphones(devices) == set()
    else:
        with pytest.raises(comtypes.COMError):
            windows_sound._microphones(devices)


@pytest.mark.skipif(sys.platform != "win32", reason="son de Windows")
def test_a_frozen_output_does_not_hold_the_call(monkeypatch: pytest.MonkeyPatch) -> None:
    from shared.voice import windows_sound

    monkeypatch.setattr(windows_sound, "_STUCK_S", 0.05)
    full = SimpleNamespace(GetBufferSize=lambda: 100, GetCurrentPadding=lambda: 100)
    with pytest.raises(OSError, match="figée"):
        windows_sound._pour(full, None, bytes(8), Event())


def test_the_line_hears_forgets_and_plays(sound: FakeSound, settings: SettingsStore) -> None:
    second = bytes(BYTES_PER_S)
    sound.sounds = [b"abcd", second, b"efgh"]
    line = WindowsCall(settings).open_line(Event())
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
    settings: SettingsStore,
    caplog: pytest.LogCaptureFixture,
    loudness: float,
    has_sound: bool,
) -> None:
    """Relevé dans un vrai appel : du vide, puis une voix à 0,08."""
    caplog.set_level(logging.INFO)
    empty = bytes(BYTES_PER_S)
    sound.sounds = [empty, array("f", [0.0, -loudness] * 8_000).tobytes(), empty]
    line = WindowsCall(settings).open_line(Event())
    assert not line.has_sound()
    line.hear()
    _wait(lambda: sound.is_listening and line._heard_s == 3)
    assert line.has_sound() is has_sound
    line.close()
    # De quoi comprendre un essai raté, sans rien de ce qui s'est dit.
    _wait(lambda: f"3 s reçues, force {loudness:.3f} au plus" in caplog.text)


def test_a_link_cut_for_a_moment_is_taken_back(
    sound: FakeSound, settings: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(windows_call, "_LINK_S", 5)
    _link(monkeypatch, None, PHONE)
    sound.losses, sound.sounds = 2, [b"abcd"]
    line = WindowsCall(settings).open_line(Event())
    _wait(lambda: line.hear() == b"abcd")
    assert len(sound.listened) == 3
    line.close()


def test_a_frozen_line_is_opened_again(
    sound: FakeSound, settings: SettingsStore, caplog: pytest.LogCaptureFixture
) -> None:
    """Essai du 2027-01-02 : cinq secondes de vide, puis plus rien. « Hallo » n'est pas arrivé."""
    caplog.set_level(logging.INFO)
    sound.sounds, sound.freezes = [bytes(BYTES_PER_S)], 3
    line = WindowsCall(settings).open_line(Event())
    line.hear()
    _wait(lambda: sound.is_listening)
    assert len(sound.listened) == 4 and line._heard_s == 4
    line.close()
    # Le journal dit quand, pour comprendre le prochain essai.
    assert caplog.text.count("le son arrive") == 4
    assert caplog.text.count("le son ne vient plus") == 3


def test_iris_keeps_listening_while_nobody_has_answered(
    sound: FakeSound, settings: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le son n'arrive parfois qu'une fois l'appel décroché, bien après la sonnerie."""
    _link(monkeypatch, None)
    line = WindowsCall(settings).open_line(Event())
    line.hear()
    # Bien plus que le temps laissé à une liaison perdue.
    time.sleep(0.15)
    assert not any(line.hear())
    sound.sounds = [b"abcd"]
    _link(monkeypatch, PHONE)
    _wait(lambda: line.hear() == b"abcd")
    line.close()


def test_a_call_is_not_over_while_its_sound_arrives(
    sound: FakeSound, settings: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le bouton pour raccrocher disparaît parfois : hors d'un appel, le téléphone se tait."""
    _show(monkeypatch, True, False)
    sound.sounds = [bytes(BYTES_PER_S)]
    line = WindowsCall(settings).open_line(Event())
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
    sound: FakeSound, settings: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La liaison revient souvent d'elle-même : quelqu'un attend la suite au bout du fil."""
    monkeypatch.setattr(windows_call, "_LINK_S", 5)
    _link(monkeypatch, None, None, PHONE)
    sound.cuts = 1
    line = WindowsCall(settings).open_line(Event())
    line.play([b"son", b"suite"])
    assert [piece for _, piece in sound.played] == [b"son", b"suite"]
    line.close()


def test_a_sentence_is_not_said_to_nobody(
    sound: FakeSound, settings: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _link(monkeypatch, None)
    stopped = Event()
    line = WindowsCall(settings).open_line(stopped)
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
    sound: FakeSound, settings: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    del sound
    _link(monkeypatch, None)
    line = WindowsCall(settings).open_line(Event())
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
    settings: SettingsStore,
    monkeypatch: pytest.MonkeyPatch,
    seen: tuple[bool | None, ...],
    is_over: bool,
) -> None:
    del sound
    _show(monkeypatch, *seen)
    line = WindowsCall(settings).open_line(Event())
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
    settings: SettingsStore,
    monkeypatch: pytest.MonkeyPatch,
    seen: tuple[bool | None, ...],
    is_done: bool,
) -> None:
    del sound
    _show(monkeypatch, *seen)
    assert WindowsCall(settings).hang_up() is is_done


def test_an_app_that_cannot_be_read_does_not_break_the_end(
    sound: FakeSound, settings: SettingsStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    del sound

    def broken() -> None:
        raise RuntimeError

    monkeypatch.setattr(windows_call, "OngoingCall", broken)
    assert not WindowsCall(settings).hang_up()


@pytest.mark.parametrize("system", ["Darwin", "Linux"])
def test_elsewhere_the_person_talks(
    settings: SettingsStore, monkeypatch: pytest.MonkeyPatch, system: str
) -> None:
    monkeypatch.setattr(windows_call.platform, "system", lambda: system)
    assert create_windows_call(settings) is None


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
