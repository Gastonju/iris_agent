"""Le son d'un appel sous Windows : le câble, le micro prêté puis rendu, la fin de l'appel."""

from __future__ import annotations

import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from modules.autonomous_actions.adapters import phone_link, windows_call
from modules.autonomous_actions.adapters.phone_link import AppNotReady, OngoingCall
from modules.autonomous_actions.adapters.windows_call import WindowsCall, create_windows_call
from shared.app_settings import SettingsStore
from shared.launcher.actions_controls import TalkNeed
from shared.voice.ear import BYTES_PER_S

ENTRY, EXIT = "CABLE Input (VB-Audio Virtual Cable)", "CABLE Output (VB-Audio Virtual Cable)"
OWN = {0: "micro", 1: "micro", 2: "casque"}


class FakeSound:
    """`shared.voice.windows_sound`, sans Windows."""

    ROLES = (0, 1, 2)

    def __init__(self) -> None:
        self.microphones = dict(OWN)
        self.is_broken = False
        # Débranché, ou un usage dont Windows ne dit rien.
        self.unplugged = self.unknown_role = None
        self.sounds: list[bytes] = []
        self.played: list[tuple[str, bytes]] = []
        self.is_listening = False

    def default_microphones(self) -> dict[int, str]:
        if self.is_broken:
            raise OSError
        return {role: name for role, name in self.microphones.items() if role != self.unknown_role}

    def set_default_microphone(self, role: int, device: str) -> None:
        if device == self.unplugged:
            raise OSError
        self.microphones[role] = device

    def listen(
        self, on_sound: Callable[[bytes], None], stopped: Event, *, is_for_calls: bool
    ) -> None:
        assert is_for_calls
        self.is_listening = True
        for sound in self.sounds:
            on_sound(sound)
        if self.is_broken:
            raise OSError
        stopped.wait(5)
        self.is_listening = False

    def play(self, sound: Iterable[bytes], device: str, stopped: Event) -> None:
        assert not stopped.is_set()
        self.played.append((device, b"".join(sound)))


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


def _device(name: str) -> SimpleNamespace:
    return SimpleNamespace(
        description=lambda: name, id=lambda: SimpleNamespace(data=lambda: name.encode())
    )


@pytest.fixture
def sound(monkeypatch: pytest.MonkeyPatch) -> FakeSound:
    fake = FakeSound()
    monkeypatch.setitem(sys.modules, "shared.voice.windows_sound", fake)
    _plug(monkeypatch, ["Haut-parleurs", ENTRY], ["Micro", EXIT])
    monkeypatch.setattr(windows_call, "_WATCH_EVERY_S", 0.001)
    monkeypatch.setattr(windows_call, "_RETRY_S", 0.001)
    monkeypatch.setattr(windows_call, "_HANG_UP_S", 0.05)
    monkeypatch.setattr(windows_call, "_HEAR_S", 0.05)
    _show(monkeypatch, True)
    return fake


def _plug(monkeypatch: pytest.MonkeyPatch, outputs: list[str], inputs: list[str]) -> None:
    devices = SimpleNamespace(
        audioOutputs=lambda: [_device(name) for name in outputs],
        audioInputs=lambda: [_device(name) for name in inputs],
        # Windows met en premier celui dont il se sert.
        defaultAudioOutput=lambda: _device(outputs[0]),
        defaultAudioInput=lambda: _device(inputs[0]),
    )
    # Le vrai ne se charge pas sur le Linux de GitHub : une bibliothèque vidéo y manque.
    fake = SimpleNamespace(QMediaDevices=devices)
    monkeypatch.setitem(sys.modules, "PySide6.QtMultimedia", fake)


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


@pytest.mark.parametrize(
    ("outputs", "inputs", "need"),
    [
        (["Casque", ENTRY], ["Micro", EXIT], None),
        # Un bout désactivé, ou un autre câble du même éditeur.
        ([ENTRY], ["Micro"], TalkNeed.CABLE),
        ([], [EXIT], TalkNeed.CABLE),
        (
            ["CABLE-A Input (VB-Audio Cable A)"],
            ["CABLE-A Output (VB-Audio Cable A)"],
            TalkNeed.CABLE,
        ),
        # Son installation l'a mis à la place des haut-parleurs, ou du micro.
        ([ENTRY, "Casque"], ["Micro", EXIT], TalkNeed.SOUND),
        (["Casque", ENTRY], [EXIT, "Micro"], TalkNeed.SOUND),
    ],
)
def test_the_cable_needs_both_ends(
    sound: FakeSound,
    settings: SettingsStore,
    monkeypatch: pytest.MonkeyPatch,
    outputs: list[str],
    inputs: list[str],
    need: TalkNeed | None,
) -> None:
    _plug(monkeypatch, outputs, inputs)
    devices = WindowsCall(settings)
    assert devices.need is need
    if need is TalkNeed.CABLE:
        with pytest.raises(OSError, match="câble"):
            devices.lend_microphone()
    assert sound.microphones == OWN


def test_the_microphone_is_lent_then_given_back(sound: FakeSound, settings: SettingsStore) -> None:
    devices = WindowsCall(settings)
    assert devices.need is None
    devices.lend_microphone()
    assert sound.microphones == dict.fromkeys(OWN, EXIT)
    devices.give_microphone_back()
    assert sound.microphones == OWN
    # Une fois rendu, un choix fait plus tard n'est plus touché.
    sound.microphones[0] = "nouveau"
    devices.give_microphone_back()
    assert sound.microphones[0] == "nouveau"


def test_iris_gives_it_back_after_a_crash(sound: FakeSound, settings: SettingsStore) -> None:
    devices = WindowsCall(settings)
    assert devices.need is None
    devices.lend_microphone()
    # Prêté deux fois de suite : les vrais micros restent ceux d'avant.
    devices.lend_microphone()
    assert WindowsCall(settings).give_microphone_back()
    assert sound.microphones == OWN


def test_a_microphone_chosen_during_the_call_is_kept(
    sound: FakeSound, settings: SettingsStore
) -> None:
    devices = WindowsCall(settings)
    assert devices.need is None
    devices.lend_microphone()
    sound.microphones[2] = "nouveau"
    devices.give_microphone_back()
    assert sound.microphones == {**OWN, 2: "nouveau"}


@pytest.mark.parametrize("kept", ["texte", {"a": "b"}, {"0": 5}, [1], {"0": ""}])
def test_a_damaged_setting_is_ignored(
    sound: FakeSound, settings: SettingsStore, kept: object
) -> None:
    settings.set("actions_own_microphones", kept)
    assert WindowsCall(settings).give_microphone_back()
    assert sound.microphones == OWN


def test_windows_may_refuse(sound: FakeSound, settings: SettingsStore) -> None:
    """Ne lève rien, et n'oublie rien : le prochain essai, ou le prochain démarrage, le rendra."""
    devices = WindowsCall(settings)
    assert devices.need is None
    devices.lend_microphone()
    sound.is_broken = True
    sound.unplugged = "micro"
    assert not devices.give_microphone_back()
    sound.is_broken, sound.unplugged = False, None
    assert WindowsCall(settings).give_microphone_back()
    assert sound.microphones == OWN


def test_an_unplugged_microphone_does_not_keep_the_others(
    sound: FakeSound, settings: SettingsStore
) -> None:
    devices = WindowsCall(settings)
    assert devices.need is None
    devices.lend_microphone()
    sound.unplugged = "micro"
    assert not devices.give_microphone_back()
    assert sound.microphones == {0: EXIT, 1: EXIT, 2: "casque"}
    # La personne en choisit un autre dans Windows pour l'un ; l'autre est rebranché.
    sound.microphones[0] = "nouveau"
    sound.unplugged = None
    assert devices.give_microphone_back()
    assert sound.microphones == {**OWN, 0: "nouveau"}


def test_a_microphone_that_cannot_be_read_is_not_replaced(
    sound: FakeSound, settings: SettingsStore
) -> None:
    devices = WindowsCall(settings)
    assert devices.need is None
    sound.unknown_role = 1
    with pytest.raises(OSError, match="illisible"):
        devices.lend_microphone()
    assert sound.microphones == OWN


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


def test_the_line_hears_forgets_and_plays(sound: FakeSound, settings: SettingsStore) -> None:
    second = bytes(BYTES_PER_S)
    sound.sounds = [b"abcd", second, b"efgh"]
    devices, stopped = WindowsCall(settings), Event()
    assert devices.need is None
    line = devices.open_line(stopped)
    _wait(lambda: sound.is_listening and line._sounds.qsize() == 3)
    line.forget(0.5)
    heard = line.hear()
    assert len(heard) == BYTES_PER_S // 2 and heard.endswith(b"efgh")
    # Rien ne joue sur ce PC : le temps passe quand même.
    assert not any(line.hear())
    line.play([b"son", b"suite"])
    assert sound.played == [(ENTRY, b"sonsuite")]
    line.close()
    _wait(lambda: not sound.is_listening)


def test_a_lost_line_is_said_once_everything_is_heard(
    sound: FakeSound, settings: SettingsStore
) -> None:
    sound.sounds = [b"abcd"]
    devices = WindowsCall(settings)
    assert devices.need is None
    sound.is_broken = True
    line = devices.open_line(Event())
    _wait(lambda: line._has_failed)
    assert line.hear() == b"abcd"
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
    devices = WindowsCall(settings)
    assert devices.need is None
    line = devices.open_line(Event())
    if is_over:
        _wait(line.is_over)
    else:
        time.sleep(0.05)
        assert not line.is_over()
    line.close()


@pytest.mark.parametrize(
    ("seen", "is_done"), [((None, False, True), True), ((False,), False), ((None,), False)]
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
