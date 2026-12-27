"""Lecture de la fenêtre actuellement au premier plan, une implémentation par OS (Strategy).

Windows : `win32gui`/`win32process` (pywin32) + `psutil` pour le process.
Linux : X11/EWMH (`_NET_ACTIVE_WINDOW`, `_NET_WM_PID`, `_NET_WM_NAME`) via
`python-xlib`. Couvre les sessions Xorg et la plupart des sessions Wayland
qui exposent leurs fenêtres via XWayland (GNOME, KDE...) ; une application
Wayland native sans ce pont n'a pas d'identifiant X11 et n'est pas vue —
limitation de l'architecture Wayland elle-même (aucun protocole standard
« fenêtre active », par conception, pour des raisons de sécurité), pas de
cette implémentation. macOS : pas encore implémenté (Quartz/AppKit) — même
décision que `shared/app_autostart.py`, en attente d'un Mac pour vérifier
(voir `projet.md`, roadmap multi-plateforme).

Les imports des bibliothèques spécifiques à l'OS sont différés à
l'intérieur des méthodes (pas au niveau module) : permet de charger ce
module même dans un environnement sans ces dépendances, et facilite le
monkeypatch en test.
"""

from __future__ import annotations

import os
import platform
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from modules.focus_guard.constants import IRIS_PROCESS_NAME

if TYPE_CHECKING:
    import Xlib.display
    from Xlib.xobject.drawable import Window


@dataclass(frozen=True)
class ActiveWindow:
    """Fenêtre actuellement au premier plan."""

    process_name: str
    title: str


class WindowReader(Protocol):
    """Lit la fenêtre actuellement au premier plan (Strategy, une implémentation par OS)."""

    def active_window(self) -> ActiveWindow | None:
        """Lit la fenêtre actuellement au premier plan.

        Returns:
            La fenêtre active, ou `None` si elle n'a pas pu être déterminée.
        """
        ...


class _WindowsWindowReader:
    """Implémentation Windows, via `win32gui`/`win32process` + `psutil`."""

    def active_window(self) -> ActiveWindow | None:
        import win32gui
        import win32process

        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return None
        title = win32gui.GetWindowText(hwnd)
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        process_name = _process_name(pid)
        if process_name is None:
            return None
        return ActiveWindow(process_name=process_name, title=title)


class _LinuxWindowReader:
    """Implémentation Linux, via les propriétés EWMH du gestionnaire de fenêtres X11."""

    def active_window(self) -> ActiveWindow | None:
        import Xlib.display
        import Xlib.X

        display = Xlib.display.Display()
        root = display.screen().root

        active_window_atom = display.intern_atom("_NET_ACTIVE_WINDOW")
        prop = root.get_full_property(active_window_atom, Xlib.X.AnyPropertyType)
        if prop is None or not prop.value:
            return None
        window = display.create_resource_object("window", prop.value[0])

        pid = window_pid(display, window)
        process_name = None if pid is None else _process_name(pid)
        if process_name is None:
            return None

        return ActiveWindow(process_name=process_name, title=window_title(display, window))


class _MacWindowReader:
    """Pas encore implémenté : aucun Mac disponible pour vérifier un vrai Quartz/AppKit."""

    def active_window(self) -> ActiveWindow | None:
        return None


def _process_name(pid: int) -> str | None:
    """Nom du programme `pid`, ou `None` s'il est fermé ou protégé."""
    import psutil

    if pid == os.getpid():
        return IRIS_PROCESS_NAME
    try:
        name: str = psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None
    return name


def window_pid(display: Xlib.display.Display, window: Window) -> int | None:
    """Lit `_NET_WM_PID`, le PID du process propriétaire de `window`.

    Fonction partagée par `_LinuxWindowReader` et `window_actions.py`.

    Returns:
        Le PID, ou `None` si la propriété est absente.
    """
    import Xlib.X

    pid_atom = display.intern_atom("_NET_WM_PID")
    prop = window.get_full_property(pid_atom, Xlib.X.AnyPropertyType)
    if prop is None or not prop.value:
        return None
    return int(prop.value[0])


def window_title(display: Xlib.display.Display, window: Window) -> str:
    """Lit `_NET_WM_NAME` (UTF-8), avec repli sur `WM_NAME` (ICCCM) si absent.

    Fonction partagée par `_LinuxWindowReader` et `window_actions.py` (même
    logique de lecture de titre, un seul endroit).
    """
    import Xlib.X

    name_atom = display.intern_atom("_NET_WM_NAME")
    prop = window.get_full_property(name_atom, Xlib.X.AnyPropertyType)
    if prop is not None and prop.value:
        value = prop.value
        return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)
    wm_name = window.get_wm_name()
    if isinstance(wm_name, bytes):
        return wm_name.decode("utf-8", errors="replace")
    return str(wm_name) if wm_name else ""


def _reader() -> WindowReader:
    """Choisit l'implémentation selon l'OS courant (Strategy, voir `platform.system()`)."""
    system = platform.system()
    if system == "Windows":
        return _WindowsWindowReader()
    if system == "Linux":
        return _LinuxWindowReader()
    return _MacWindowReader()


def get_active_window() -> ActiveWindow | None:
    """Lit la fenêtre actuellement au premier plan.

    Returns:
        La fenêtre active, ou `None` si elle n'a pas pu être déterminée
        (aucune fenêtre au premier plan, process inaccessible, etc.).
    """
    return _reader().active_window()
