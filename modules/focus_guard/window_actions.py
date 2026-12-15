"""Actions sur la distraction active, déclenchées par les boutons de la popup d'alerte.

Une implémentation par OS (Strategy, même découpage que `window_watcher.py`).
Les deux actions "fenêtre unique" lisent la fenêtre au premier plan au
moment du clic — jamais celle qui a déclenché l'alerte, potentiellement
obsolète de plusieurs minutes. Ça suppose que la popup elle-même n'a jamais
volé le focus au premier plan (`Qt.WindowType.WindowDoesNotAcceptFocus` dans
`widgets.py`), sans quoi la fenêtre active lue serait la popup elle-même au
lieu de la vraie distraction.

Linux : X11/EWMH, `_NET_CLOSE_WINDOW` pour une fermeture propre (analogue à
`WM_CLOSE` sous Windows) et `WM_CHANGE_STATE` (ICCCM, `IconicState`) pour
minimiser — standards respectés par la quasi-totalité des gestionnaires de
fenêtres X11 (mutter, KWin, xfwm4, openbox...). macOS : pas encore
implémenté, voir `window_watcher.py`.
"""

from __future__ import annotations

import logging
import platform
from typing import TYPE_CHECKING, Protocol

from modules.focus_guard import constants

if TYPE_CHECKING:
    import Xlib.display
    from Xlib.xobject.drawable import Window

logger = logging.getLogger(__name__)


class WindowActionsGateway(Protocol):
    """Agit sur la fenêtre active ou les fenêtres distrayantes (Strategy, une impl. par OS)."""

    def close_active(self) -> bool:
        """Ferme la fenêtre actuellement au premier plan.

        Returns:
            `True` si une fenêtre active a été trouvée et une fermeture
            tentée, `False` sinon.
        """
        ...

    def minimize_active(self) -> bool:
        """Minimise la fenêtre actuellement au premier plan.

        Returns:
            `True` si une fenêtre active a été trouvée et minimisée, `False`
            sinon.
        """
        ...

    def minimize_all_distracting(self) -> int:
        """Minimise toutes les fenêtres ouvertes reconnues distrayantes (niveau 1 seulement).

        Returns:
            Le nombre de fenêtres minimisées.
        """
        ...


class _WindowsWindowActions:
    """Implémentation Windows, via `win32gui`/`win32process`/`win32con` + `psutil`."""

    def close_active(self) -> bool:
        import win32con
        import win32gui

        target = self._foreground_window()
        if target is None:
            return False
        hwnd, process_name = target

        if process_name.lower() in constants.BROWSER_PROCESS_NAMES:
            logger.info(
                "Fermeture de l'onglet actif (%s), demandée depuis une alerte.", process_name
            )
            _send_close_tab_shortcut()
        else:
            logger.info(
                "Fermeture de la fenêtre active (%s), demandée depuis une alerte.", process_name
            )
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        return True

    def minimize_active(self) -> bool:
        import win32con
        import win32gui

        target = self._foreground_window()
        if target is None:
            return False
        hwnd, process_name = target

        logger.info(
            "Minimisation de la fenêtre active (%s), demandée depuis une alerte.", process_name
        )
        win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
        return True

    def minimize_all_distracting(self) -> int:
        import win32con
        import win32gui

        from modules.focus_guard.detector import ActivityCategory, categorize
        from modules.focus_guard.window_watcher import ActiveWindow

        minimized = 0

        def _minimize_if_distracting(hwnd: int, _extra: None) -> bool:
            nonlocal minimized
            if not win32gui.IsWindowVisible(hwnd):
                return True
            title = win32gui.GetWindowText(hwnd)
            if not title:
                return True
            process_name = self._process_name(hwnd)
            if process_name is None:
                return True
            window = ActiveWindow(process_name=process_name, title=title)
            if categorize(window) is ActivityCategory.DISTRACTING:
                win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
                minimized += 1
            return True

        win32gui.EnumWindows(_minimize_if_distracting, None)
        if minimized:
            logger.info(
                "%d fenêtre(s) distrayante(s) minimisée(s) à l'entrée en Deep Work.", minimized
            )
        return minimized

    def _process_name(self, hwnd: int) -> str | None:
        import psutil
        import win32process

        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            name: str = psutil.Process(pid).name()
            return name
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return None

    def _foreground_window(self) -> tuple[int, str] | None:
        import win32gui

        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return None
        process_name = self._process_name(hwnd)
        if process_name is None:
            return None
        return hwnd, process_name


class _LinuxWindowActions:
    """Implémentation Linux, via les propriétés/messages EWMH et ICCCM du serveur X11."""

    def close_active(self) -> bool:
        import Xlib.display

        from modules.focus_guard.window_watcher import window_pid

        display = Xlib.display.Display()
        window = self._active_window(display)
        if window is None:
            return False
        process_name = self._process_name(window_pid(display, window))
        if process_name is None:
            return False

        if process_name.lower() in constants.BROWSER_PROCESS_NAMES:
            logger.info(
                "Fermeture de l'onglet actif (%s), demandée depuis une alerte.", process_name
            )
            _send_close_tab_shortcut()
        else:
            logger.info(
                "Fermeture de la fenêtre active (%s), demandée depuis une alerte.", process_name
            )
            _send_net_close_window(display, window)
        return True

    def minimize_active(self) -> bool:
        import Xlib.display

        from modules.focus_guard.window_watcher import window_pid

        display = Xlib.display.Display()
        window = self._active_window(display)
        if window is None:
            return False
        process_name = self._process_name(window_pid(display, window))
        if process_name is None:
            return False

        logger.info(
            "Minimisation de la fenêtre active (%s), demandée depuis une alerte.", process_name
        )
        _iconify(display, window)
        return True

    def minimize_all_distracting(self) -> int:
        import Xlib.display
        import Xlib.X

        from modules.focus_guard.detector import ActivityCategory, categorize
        from modules.focus_guard.window_watcher import ActiveWindow, window_pid, window_title

        display = Xlib.display.Display()
        root = display.screen().root
        client_list_atom = display.intern_atom("_NET_CLIENT_LIST")
        prop = root.get_full_property(client_list_atom, Xlib.X.AnyPropertyType)
        window_ids = list(prop.value) if prop is not None and prop.value else []

        minimized = 0
        for window_id in window_ids:
            window = display.create_resource_object("window", window_id)
            title = window_title(display, window)
            if not title:
                continue
            process_name = self._process_name(window_pid(display, window))
            if process_name is None:
                continue
            active_window = ActiveWindow(process_name=process_name, title=title)
            if categorize(active_window) is ActivityCategory.DISTRACTING:
                _iconify(display, window)
                minimized += 1

        if minimized:
            logger.info(
                "%d fenêtre(s) distrayante(s) minimisée(s) à l'entrée en Deep Work.", minimized
            )
        return minimized

    def _process_name(self, pid: int | None) -> str | None:
        import psutil

        if pid is None:
            return None
        try:
            name: str = psutil.Process(pid).name()
            return name
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return None

    def _active_window(self, display: Xlib.display.Display) -> Window | None:
        import Xlib.X

        root = display.screen().root
        active_window_atom = display.intern_atom("_NET_ACTIVE_WINDOW")
        prop = root.get_full_property(active_window_atom, Xlib.X.AnyPropertyType)
        if prop is None or not prop.value:
            return None
        window: Window = display.create_resource_object("window", prop.value[0])
        return window


class _MacWindowActions:
    """Pas encore implémenté : aucun Mac disponible pour vérifier un vrai Quartz/AppKit."""

    def close_active(self) -> bool:
        return False

    def minimize_active(self) -> bool:
        return False

    def minimize_all_distracting(self) -> int:
        return 0


def _gateway() -> WindowActionsGateway:
    """Choisit l'implémentation selon l'OS courant (Strategy, voir `platform.system()`)."""
    system = platform.system()
    if system == "Windows":
        return _WindowsWindowActions()
    if system == "Linux":
        return _LinuxWindowActions()
    return _MacWindowActions()


def _send_close_tab_shortcut() -> None:
    """Simule Ctrl+W — raccourci universel de fermeture d'onglet (Chromium/Gecko).

    `pyautogui` est déjà cross-plateforme (Windows/Linux/macOS), pas besoin
    d'une implémentation par OS pour ce seul appel.
    """
    import pyautogui

    pyautogui.hotkey("ctrl", "w")


def _send_net_close_window(display: Xlib.display.Display, window: Window) -> None:
    """Demande au gestionnaire de fenêtres de fermer `window` (`_NET_CLOSE_WINDOW`, EWMH)."""
    import Xlib.protocol.event
    import Xlib.X

    root = display.screen().root
    event = Xlib.protocol.event.ClientMessage(
        window=window,
        client_type=display.intern_atom("_NET_CLOSE_WINDOW"),
        data=(32, [Xlib.X.CurrentTime, 0, 0, 0, 0]),
    )
    mask = Xlib.X.SubstructureRedirectMask | Xlib.X.SubstructureNotifyMask
    root.send_event(event, event_mask=mask)
    display.flush()


def _iconify(display: Xlib.display.Display, window: Window) -> None:
    """Minimise `window` (`WM_CHANGE_STATE`/`IconicState`, ICCCM — pas de minimize EWMH direct)."""
    import Xlib.protocol.event
    import Xlib.X
    import Xlib.Xutil

    root = display.screen().root
    event = Xlib.protocol.event.ClientMessage(
        window=window,
        client_type=display.intern_atom("WM_CHANGE_STATE"),
        data=(32, [Xlib.Xutil.IconicState, 0, 0, 0, 0]),
    )
    mask = Xlib.X.SubstructureRedirectMask | Xlib.X.SubstructureNotifyMask
    root.send_event(event, event_mask=mask)
    display.flush()


def close_active_distraction() -> bool:
    """Ferme la fenêtre actuellement au premier plan.

    Un navigateur (voir `constants.BROWSER_PROCESS_NAMES`) reçoit Ctrl+W —
    ferme l'onglet courant, pas toute la fenêtre ni les autres onglets.
    Toute autre application reçoit une fermeture propre identique à un clic
    sur la croix (jamais un `terminate()` de process) : l'appli garde
    l'occasion de proposer une sauvegarde si besoin.

    Returns:
        `True` si une fenêtre active a été trouvée et une fermeture tentée,
        `False` si aucune fenêtre active n'a pu être lue (rien à faire).
    """
    return _gateway().close_active()


def minimize_active_window() -> bool:
    """Minimise (sans la fermer) la fenêtre actuellement au premier plan.

    Déclenché par "Reprendre le travail" : une action plus douce que
    `close_active_distraction` — dégage la distraction de l'écran sans
    perdre l'onglet ni la fenêtre, au cas où l'utilisateur veuille y
    revenir plus tard.

    Returns:
        `True` si une fenêtre active a été trouvée et minimisée, `False` si
        aucune fenêtre active n'a pu être lue (rien à faire).
    """
    return _gateway().minimize_active()


def minimize_all_distracting_windows() -> int:
    """Minimise toutes les fenêtres ouvertes reconnues distrayantes (niveau 1 seulement).

    Contrairement à `minimize_active_window`, balaie TOUTES les fenêtres
    top-level visibles, pas seulement celle au premier plan — appelé une
    fois à l'entrée en Deep Work pour ranger d'un coup ce qui traîne déjà en
    arrière-plan (ex. Steam, Xbox Game Bar, voir retour de Gaston,
    2026-12-15 : "il fallait tout minimiser", pas seulement l'app regardée
    au moment de l'alerte). Niveau 1 (mots-clés locaux) uniquement, jamais
    d'arbitrage IA : une fenêtre `UNKNOWN` en arrière-plan, que l'utilisateur
    ne regarde pas, n'a pas besoin d'être tranchée pour être laissée
    tranquille — et interroger Groq pour chaque fenêtre ouverte au
    lancement de Deep Work serait disproportionné.

    Returns:
        Le nombre de fenêtres minimisées.
    """
    return _gateway().minimize_all_distracting()
