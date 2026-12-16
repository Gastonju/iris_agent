"""Tests de `modules/focus_guard/window_actions.py` (une implémentation par OS).

Même approche que `test_window_watcher.py` : `win32gui`/`win32process`/
`win32con`/`pyautogui`/`psutil` sont de vrais modules monkeypatchés,
`Xlib` est injecté via la fixture `fake_xlib` (voir `conftest.py`).
"""

from __future__ import annotations

import platform
import sys
import types

import psutil
import pytest

from modules.focus_guard import window_actions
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


def _patch_pyautogui_hotkey(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    """Injecte un faux module `pyautogui` dans `sys.modules` (même technique que `fake_xlib`).

    `monkeypatch.setattr("pyautogui.hotkey", ...)` forcerait un vrai `import
    pyautogui` : sur Linux sans serveur X (CI headless, pas de `DISPLAY`),
    cet import échoue — `mouseinfo`, importé par `pyautogui`, appelle
    `Display(os.environ["DISPLAY"])` au chargement du module. Non
    reproductible sur un vrai bureau Linux (`DISPLAY` y est toujours défini),
    mais bloquant en CI — voir le run `ubuntu-latest` qui a motivé ce correctif.
    """
    hotkeys: list[tuple[str, ...]] = []
    fake_module = types.ModuleType("pyautogui")
    fake_module.hotkey = lambda *keys: hotkeys.append(keys)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pyautogui", fake_module)
    return hotkeys


# ─── Windows ────────────────────────────────────────────────────────────────


@pytest.fixture
def fake_win32(monkeypatch: pytest.MonkeyPatch) -> types.SimpleNamespace:
    if sys.platform != "win32":
        pytest.skip("pywin32 n'existe que sur Windows")

    import win32con
    import win32gui
    import win32process

    state = types.SimpleNamespace(
        hwnd=0,
        pid=0,
        hwnd_to_pid={},  # pour les tests qui énumèrent plusieurs fenêtres (PID par hwnd)
        posted_messages=[],
        shown=[],
        all_windows=[],  # list[tuple[hwnd, title, visible]]
    )

    def fake_get_window_thread_process_id(hwnd: int) -> tuple[int, int]:
        return (0, state.hwnd_to_pid.get(hwnd, state.pid))

    monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: state.hwnd)
    monkeypatch.setattr(win32process, "GetWindowThreadProcessId", fake_get_window_thread_process_id)
    monkeypatch.setattr(
        win32gui,
        "PostMessage",
        lambda hwnd, msg, wparam, lparam: state.posted_messages.append((hwnd, msg)),
    )
    monkeypatch.setattr(win32gui, "ShowWindow", lambda hwnd, cmd: state.shown.append((hwnd, cmd)))
    monkeypatch.setattr(
        win32gui,
        "IsWindowVisible",
        lambda hwnd: next(v for h, _t, v in state.all_windows if h == hwnd),
    )
    monkeypatch.setattr(
        win32gui,
        "GetWindowText",
        lambda hwnd: next(t for h, t, _v in state.all_windows if h == hwnd),
    )

    def fake_enum_windows(callback: object, extra: None) -> None:
        for hwnd, _title, _visible in state.all_windows:
            callback(hwnd, extra)  # type: ignore[operator]

    monkeypatch.setattr(win32gui, "EnumWindows", fake_enum_windows)
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    del win32con
    return state


def test_windows_close_active_distraction_sends_wm_close_for_a_non_browser(
    monkeypatch: pytest.MonkeyPatch, fake_win32: types.SimpleNamespace
) -> None:
    import win32con

    fake_win32.hwnd = 123
    fake_win32.pid = 42
    _patch_process_names(monkeypatch, {42: "notepad.exe"})

    result = window_actions.close_active_distraction()

    assert result is True
    assert fake_win32.posted_messages == [(123, win32con.WM_CLOSE)]


def test_windows_close_active_distraction_sends_ctrl_w_for_a_browser(
    monkeypatch: pytest.MonkeyPatch, fake_win32: types.SimpleNamespace
) -> None:
    hotkeys = _patch_pyautogui_hotkey(monkeypatch)
    fake_win32.hwnd = 123
    fake_win32.pid = 42
    _patch_process_names(monkeypatch, {42: "chrome.exe"})

    result = window_actions.close_active_distraction()

    assert result is True
    assert hotkeys == [("ctrl", "w")]
    assert fake_win32.posted_messages == []


def test_windows_close_active_distraction_returns_false_without_a_foreground_window(
    fake_win32: types.SimpleNamespace,
) -> None:
    fake_win32.hwnd = 0

    assert window_actions.close_active_distraction() is False


def test_windows_minimize_active_window_shows_sw_minimize(
    monkeypatch: pytest.MonkeyPatch, fake_win32: types.SimpleNamespace
) -> None:
    import win32con

    fake_win32.hwnd = 123
    fake_win32.pid = 42
    _patch_process_names(monkeypatch, {42: "notepad.exe"})

    result = window_actions.minimize_active_window()

    assert result is True
    assert fake_win32.shown == [(123, win32con.SW_MINIMIZE)]


def test_windows_minimize_active_window_returns_false_without_a_foreground_window(
    fake_win32: types.SimpleNamespace,
) -> None:
    fake_win32.hwnd = 0

    assert window_actions.minimize_active_window() is False


def test_windows_minimize_all_distracting_windows_only_minimizes_distracting_ones(
    monkeypatch: pytest.MonkeyPatch, fake_win32: types.SimpleNamespace
) -> None:
    import win32con

    fake_win32.all_windows = [
        (1, "Steam", True),
        (2, "VS Code", True),
        (3, "Hidden distracting window", False),
    ]
    fake_win32.hwnd_to_pid = {1: 101, 2: 102, 3: 103}
    _patch_process_names(monkeypatch, {101: "steam.exe", 102: "code.exe", 103: "steam.exe"})

    result = window_actions.minimize_all_distracting_windows()

    assert result == 1
    assert fake_win32.shown == [(1, win32con.SW_MINIMIZE)]


# ─── Linux ──────────────────────────────────────────────────────────────────


def test_linux_close_active_distraction_sends_net_close_window_for_a_non_browser(
    monkeypatch: pytest.MonkeyPatch, fake_xlib: FakeXlibState
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    _patch_process_names(monkeypatch, {42: "gedit"})
    window = FakeWindow(1, properties={"_NET_WM_PID": [42]})
    root = FakeWindow(0, properties={"_NET_ACTIVE_WINDOW": [1]})
    display = FakeDisplay(root=root, windows_by_id={1: window})
    fake_xlib.set_display(display)

    result = window_actions.close_active_distraction()

    assert result is True
    assert window.sent_events == []  # l'événement EWMH est livré via root, pas la fenêtre cible
    assert len(root.sent_events) == 1
    assert root.sent_events[0].client_type == "_NET_CLOSE_WINDOW"
    assert root.sent_events[0].window is window
    assert display.flush_count == 1


def test_linux_close_active_distraction_sends_ctrl_w_for_a_browser(
    monkeypatch: pytest.MonkeyPatch, fake_xlib: FakeXlibState
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    hotkeys = _patch_pyautogui_hotkey(monkeypatch)
    _patch_process_names(monkeypatch, {42: "firefox"})
    window = FakeWindow(1, properties={"_NET_WM_PID": [42]})
    root = FakeWindow(0, properties={"_NET_ACTIVE_WINDOW": [1]})
    fake_xlib.set_display(FakeDisplay(root=root, windows_by_id={1: window}))

    result = window_actions.close_active_distraction()

    assert result is True
    assert hotkeys == [("ctrl", "w")]
    assert window.sent_events == []
    assert root.sent_events == []


def test_linux_close_active_distraction_returns_false_without_an_active_window(
    monkeypatch: pytest.MonkeyPatch, fake_xlib: FakeXlibState
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    root = FakeWindow(0, properties={})
    fake_xlib.set_display(FakeDisplay(root=root))

    assert window_actions.close_active_distraction() is False


def test_linux_minimize_active_window_sends_wm_change_state_iconic(
    monkeypatch: pytest.MonkeyPatch, fake_xlib: FakeXlibState
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    _patch_process_names(monkeypatch, {42: "gedit"})
    window = FakeWindow(1, properties={"_NET_WM_PID": [42]})
    root = FakeWindow(0, properties={"_NET_ACTIVE_WINDOW": [1]})
    display = FakeDisplay(root=root, windows_by_id={1: window})
    fake_xlib.set_display(display)

    result = window_actions.minimize_active_window()

    assert result is True
    assert window.sent_events == []  # l'événement ICCCM est livré via root, pas la fenêtre cible
    assert len(root.sent_events) == 1
    assert root.sent_events[0].client_type == "WM_CHANGE_STATE"
    assert root.sent_events[0].window is window
    assert root.sent_events[0].data == (32, [3, 0, 0, 0, 0])  # IconicState == 3 (fake Xutil)
    assert display.flush_count == 1


def test_linux_minimize_active_window_returns_false_without_an_active_window(
    monkeypatch: pytest.MonkeyPatch, fake_xlib: FakeXlibState
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    root = FakeWindow(0, properties={})
    fake_xlib.set_display(FakeDisplay(root=root))

    assert window_actions.minimize_active_window() is False


def test_linux_minimize_all_distracting_windows_only_minimizes_distracting_ones(
    monkeypatch: pytest.MonkeyPatch, fake_xlib: FakeXlibState
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    # "steam.exe" (`constants.DISTRACTING_KEYWORDS`) ne matche pas le nom de
    # process Linux réel ("steam", sans suffixe) — lacune connue et déjà
    # notée dans `registry.md`/`projet.md` (mots-clés encore Windows-only),
    # hors scope de cette tâche (détection de fenêtre). On catégorise ici
    # via un onglet de navigateur distrayant (titre, pas process), qui lui
    # fonctionne déjà pareil sur tous les OS.
    _patch_process_names(monkeypatch, {1: "firefox", 2: "code"})
    reddit_tab = FakeWindow(
        1, properties={"_NET_WM_PID": [1]}, wm_name="reddit.com - Mozilla Firefox"
    )
    vscode = FakeWindow(2, properties={"_NET_WM_PID": [2]}, wm_name="VS Code")
    root = FakeWindow(0, properties={"_NET_CLIENT_LIST": [1, 2]})
    fake_xlib.set_display(FakeDisplay(root=root, windows_by_id={1: reddit_tab, 2: vscode}))

    result = window_actions.minimize_all_distracting_windows()

    assert result == 1
    assert reddit_tab.sent_events == []
    assert vscode.sent_events == []
    assert len(root.sent_events) == 1
    assert root.sent_events[0].client_type == "WM_CHANGE_STATE"
    assert root.sent_events[0].window is reddit_tab


def test_linux_minimize_all_distracting_windows_returns_zero_without_a_client_list(
    monkeypatch: pytest.MonkeyPatch, fake_xlib: FakeXlibState
) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    root = FakeWindow(0, properties={})
    fake_xlib.set_display(FakeDisplay(root=root))

    assert window_actions.minimize_all_distracting_windows() == 0


# ─── macOS ──────────────────────────────────────────────────────────────────


def test_macos_actions_are_all_safe_noops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Darwin")

    assert window_actions.close_active_distraction() is False
    assert window_actions.minimize_active_window() is False
    assert window_actions.minimize_all_distracting_windows() == 0
