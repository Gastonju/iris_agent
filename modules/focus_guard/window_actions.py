"""Actions sur la distraction active, déclenchées par les boutons de la popup d'alerte.

Les deux actions lisent la fenêtre au premier plan au moment du clic —
jamais celle qui a déclenché l'alerte, potentiellement obsolète de
plusieurs minutes. Ça suppose que la popup elle-même n'a jamais volé le
focus au premier plan (`Qt.WindowType.WindowDoesNotAcceptFocus` dans
`widgets.py`), sans quoi `GetForegroundWindow()` renverrait la popup
elle-même au lieu de la vraie distraction.
"""

from __future__ import annotations

import logging

from modules.focus_guard import constants

logger = logging.getLogger(__name__)


def close_active_distraction() -> bool:
    """Ferme la fenêtre actuellement au premier plan.

    Un navigateur (voir `constants.BROWSER_PROCESS_NAMES`) reçoit Ctrl+W —
    ferme l'onglet courant, pas toute la fenêtre ni les autres onglets.
    Toute autre application reçoit `WM_CLOSE`, une fermeture propre
    identique à un clic sur la croix (jamais un `terminate()` de process) :
    l'appli garde l'occasion de proposer une sauvegarde si besoin.

    Returns:
        `True` si une fenêtre active a été trouvée et une fermeture tentée,
        `False` si aucune fenêtre active n'a pu être lue (rien à faire).
    """
    import win32con
    import win32gui

    target = _foreground_window()
    if target is None:
        return False
    hwnd, process_name = target

    if process_name.lower() in constants.BROWSER_PROCESS_NAMES:
        logger.info("Fermeture de l'onglet actif (%s), demandée depuis une alerte.", process_name)
        _send_close_tab_shortcut()
    else:
        logger.info(
            "Fermeture de la fenêtre active (%s), demandée depuis une alerte.", process_name
        )
        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
    return True


def minimize_active_window() -> bool:
    """Minimise (sans la fermer) la fenêtre actuellement au premier plan.

    Déclenché par "Reprendre le travail" : une action plus douce que
    `close_active_distraction` — dégage la distraction de l'écran sans
    perdre l'onglet ni la fenêtre, au cas où l'utilisateur veuille y
    revenir plus tard.

    Returns:
        `True` si une fenêtre active a été trouvée et minimisée, `False`
        si aucune fenêtre active n'a pu être lue (rien à faire).
    """
    import win32con
    import win32gui

    target = _foreground_window()
    if target is None:
        return False
    hwnd, process_name = target

    logger.info("Minimisation de la fenêtre active (%s), demandée depuis une alerte.", process_name)
    win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
    return True


def _foreground_window() -> tuple[int, str] | None:
    """Résout le hwnd et le nom de process de la fenêtre au premier plan.

    Returns:
        `(hwnd, process_name)`, ou `None` si aucune fenêtre active n'a pu
        être lue (aucune fenêtre au premier plan, process inaccessible).
    """
    import psutil
    import win32gui
    import win32process

    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        return None
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        process_name = psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None
    return hwnd, process_name


def _send_close_tab_shortcut() -> None:
    """Simule Ctrl+W — raccourci universel de fermeture d'onglet (Chromium/Gecko)."""
    import pyautogui

    pyautogui.hotkey("ctrl", "w")
