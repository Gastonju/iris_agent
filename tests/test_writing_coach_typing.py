"""Tests de la saisie : les refus, sans jamais taper une vraie touche."""

from __future__ import annotations

import sys

import pytest

from modules.writing_coach import windows_typing

if sys.platform != "win32":
    pytest.skip("Saisie Windows seulement.", allow_module_level=True)


class FakeUser32:
    """Clavier de Windows, qui note au lieu de taper."""

    def __init__(self, *, front: int = 7, held: int = 0, leaves_after: int = 1000) -> None:
        self.held = held
        self.sent: list[tuple[int, int]] = []
        self.calls = 0

        def foreground() -> int:
            return front if self.calls < leaves_after else front + 1

        self.GetForegroundWindow = foreground

    def GetAsyncKeyState(self, key: int) -> int:  # noqa: N802
        return -0x8000 if key == self.held else 0

    def SendInput(self, count: int, events: object, _size: int) -> int:  # noqa: N802
        assert hasattr(events, "__getitem__")
        self.calls += 1
        self.sent += [(events[i].keyboard.wScan, events[i].keyboard.dwFlags) for i in range(count)]
        return count


def _use(monkeypatch: pytest.MonkeyPatch, user32: FakeUser32) -> FakeUser32:
    monkeypatch.setattr(windows_typing.ctypes, "windll", type("Dll", (), {"user32": user32}))
    return user32


def test_each_letter_is_pressed_then_released(monkeypatch: pytest.MonkeyPatch) -> None:
    keyboard = _use(monkeypatch, FakeUser32())
    assert windows_typing.type_text("à😂", 7)
    assert keyboard.sent[:2] == [(0xE0, 4), (0xE0, 6)]
    assert len(keyboard.sent) == 6


def test_a_long_sentence_is_typed_whole_and_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    keyboard = _use(monkeypatch, FakeUser32())
    text = "Je vous envoie le compte rendu de la réunion. " * 5
    assert windows_typing.type_text(text, 7)
    assert "".join(chr(code) for code, flags in keyboard.sent if flags == 4) == text


def test_typing_stops_when_the_user_changes_window(monkeypatch: pytest.MonkeyPatch) -> None:
    keyboard = _use(monkeypatch, FakeUser32(leaves_after=1))
    assert not windows_typing.type_text("a" * 200, 7)
    assert keyboard.calls == 1
    assert len(keyboard.sent) < 200


@pytest.mark.parametrize("text", ["", "un\ndeux", "un\r"])
def test_enter_is_never_pressed(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    keyboard = _use(monkeypatch, FakeUser32())
    assert not windows_typing.type_text(text, 7)
    assert keyboard.sent == []


def test_nothing_is_typed_in_another_window(monkeypatch: pytest.MonkeyPatch) -> None:
    keyboard = _use(monkeypatch, FakeUser32(front=8))
    assert not windows_typing.type_text("à", 7)
    assert keyboard.sent == []


@pytest.mark.parametrize("key", [0x10, 0x11, 0x12, 0x5B, 0x5C])
def test_nothing_is_typed_while_a_shortcut_key_is_held(
    monkeypatch: pytest.MonkeyPatch, key: int
) -> None:
    keyboard = _use(monkeypatch, FakeUser32(held=key))
    assert not windows_typing.type_text("à", 7)
    assert keyboard.sent == []
