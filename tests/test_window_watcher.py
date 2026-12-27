"""Tests de `modules/focus_guard/window_watcher.py` (une implémentation par OS).

Windows : `win32gui`/`win32process` sont de vrais modules installés dans ce
venv (pywin32), monkeypatchés comme `winreg` dans `test_app_autostart.py`.
Linux : `python-xlib` n'est pas installé sur cette machine de dev (Windows),
voir `tests/_fake_xlib.py` pour la technique d'injection dans `sys.modules`.
`psutil` est réellement installé partout (dépendance cross-plateforme) :
monkeypatché directement, pas besoin de le simuler.
"""

from __future__ import annotations

import os
import platform
import sys
import types

import psutil
import pytest

from modules.focus_guard import window_watcher
from tests._fake_xlib import FakeDisplay, FakeWindow, FakeXlibState


class _FakeProcess:
    def __init__(self, name: str) -> None:
        self._name = name

    def name(self) -> str:
        return self._name


def _patch_process_names(monkeypatch: pytest.MonkeyPatch, pid_to_name: dict[int, str]) -> None:
    def fake_process(pid: int) -> _FakeProcess:
        if pid not in pid_to_name:
            raise psutil.NoSuchProcess(pid)
        return _FakeProcess(pid_to_name[pid])

    monkeypatch.setattr(psutil, "Process", fake_process)


# ─── Windows ────────────────────────────────────────────────────────────────


@pytest.fixture
def fake_win32(monkeypatch: pytest.MonkeyPatch) -> types.SimpleNamespace:
    if sys.platform != "win32":
        pytest.skip("pywin32 n'existe que sur Windows")

    import win32gui
    import win32process

    state = types.SimpleNamespace(hwnd=0, title="", pid=0)

    monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: state.hwnd)
    monkeypatch.setattr(win32gui, "GetWindowText", lambda hwnd: state.title)
    monkeypatch.setattr(win32process, "GetWindowThreadProcessId", lambda hwnd: (0, state.pid))
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    return state


def test_windows_get_active_window_reads_title_and_process(
    monkeypatch: pytest.MonkeyPatch, fake_win32: types.SimpleNamespace
) -> None:
    _patch_process_names(monkeypatch, {42: "chrome.exe"})
    fake_win32.hwnd = 123
    fake_win32.title = "YouTube - Chrome"
    fake_win32.pid = 42

    window = window_watcher.get_active_window()

    assert window == window_watcher.ActiveWindow(
        process_name="chrome.exe", title="YouTube - Chrome"
    )


def test_windows_recognizes_a_window_of_iris_itself(fake_win32: types.SimpleNamespace) -> None:
    """Lancée par Python, Iris s'appellerait sinon « python.exe », comme tout autre programme."""
    fake_win32.hwnd, fake_win32.title, fake_win32.pid = 123, "Iris — personal agent", os.getpid()

    window = window_watcher.get_active_window()

    assert window == window_watcher.ActiveWindow("iris-agent", "Iris — personal agent")


def test_windows_get_active_window_returns_none_without_a_foreground_window(
    fake_win32: types.SimpleNamespace,
) -> None:
    fake_win32.hwnd = 0

    assert window_watcher.get_active_window() is None


def test_windows_get_active_window_returns_none_when_the_process_is_inaccessible(
    monkeypatch: pytest.MonkeyPatch, fake_win32: types.SimpleNamespace
) -> None:
    fake_win32.hwnd = 123
    fake_win32.pid = 99
    _patch_process_names(monkeypatch, {})

    assert window_watcher.get_active_window() is None


# ─── Linux ──────────────────────────────────────────────────────────────────


def test_linux_get_active_window_reads_title_and_process(
    monkeypatch: pytest.MonkeyPatch, fake_xlib: FakeXlibState
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    _patch_process_names(monkeypatch, {42: "firefox"})
    window = FakeWindow(1, properties={"_NET_WM_PID": [42], "_NET_WM_NAME": b"GitHub - Firefox"})
    root = FakeWindow(0, properties={"_NET_ACTIVE_WINDOW": [1]})
    fake_xlib.set_display(FakeDisplay(root=root, windows_by_id={1: window}))

    result = window_watcher.get_active_window()

    assert result == window_watcher.ActiveWindow(process_name="firefox", title="GitHub - Firefox")


def test_linux_recognizes_a_window_of_iris_itself(
    monkeypatch: pytest.MonkeyPatch, fake_xlib: FakeXlibState
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    window = FakeWindow(1, properties={"_NET_WM_PID": [os.getpid()], "_NET_WM_NAME": b"Tutor"})
    root = FakeWindow(0, properties={"_NET_ACTIVE_WINDOW": [1]})
    fake_xlib.set_display(FakeDisplay(root=root, windows_by_id={1: window}))

    assert window_watcher.get_active_window() == window_watcher.ActiveWindow("iris-agent", "Tutor")


def test_linux_get_active_window_falls_back_to_wm_name_without_net_wm_name(
    monkeypatch: pytest.MonkeyPatch, fake_xlib: FakeXlibState
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    _patch_process_names(monkeypatch, {42: "xterm"})
    window = FakeWindow(1, properties={"_NET_WM_PID": [42]}, wm_name="xterm")
    root = FakeWindow(0, properties={"_NET_ACTIVE_WINDOW": [1]})
    fake_xlib.set_display(FakeDisplay(root=root, windows_by_id={1: window}))

    result = window_watcher.get_active_window()

    assert result == window_watcher.ActiveWindow(process_name="xterm", title="xterm")


def test_linux_get_active_window_returns_none_without_an_active_window(
    monkeypatch: pytest.MonkeyPatch, fake_xlib: FakeXlibState
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    root = FakeWindow(0, properties={})
    fake_xlib.set_display(FakeDisplay(root=root))

    assert window_watcher.get_active_window() is None


def test_linux_get_active_window_returns_none_when_the_process_is_inaccessible(
    monkeypatch: pytest.MonkeyPatch, fake_xlib: FakeXlibState
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    _patch_process_names(monkeypatch, {})
    window = FakeWindow(1, properties={"_NET_WM_PID": [99]})
    root = FakeWindow(0, properties={"_NET_ACTIVE_WINDOW": [1]})
    fake_xlib.set_display(FakeDisplay(root=root, windows_by_id={1: window}))

    assert window_watcher.get_active_window() is None


# ─── macOS ──────────────────────────────────────────────────────────────────


def test_macos_get_active_window_is_always_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Darwin")

    assert window_watcher.get_active_window() is None
