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


def minimize_all_distracting_windows() -> int:
    """Minimise toutes les fenêtres ouvertes reconnues distrayantes (niveau 1 seulement).

    Contrairement à `minimize_active_window`, balaie TOUTES les fenêtres
    top-level visibles (`EnumWindows`), pas seulement celle au premier
    plan — appelé une fois à l'entrée en Deep Work pour ranger d'un coup ce
    qui traîne déjà en arrière-plan (ex. Steam, Xbox Game Bar, voir retour
    de Gaston, 2026-12-15 : "il fallait tout minimiser", pas seulement
    l'app regardée au moment de l'alerte). Niveau 1 (mots-clés locaux)
    uniquement, jamais d'arbitrage IA : une fenêtre `UNKNOWN` en arrière-
    plan, que l'utilisateur ne regarde pas, n'a pas besoin d'être tranchée
    pour être laissée tranquille — et interroger Groq pour chaque fenêtre
    ouverte au lancement de Deep Work serait disproportionné.

    Returns:
        Le nombre de fenêtres minimisées.
    """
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
        process_name = _process_name(hwnd)
        if process_name is None:
            return True
        window = ActiveWindow(process_name=process_name, title=title)
        if categorize(window) is ActivityCategory.DISTRACTING:
            win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
            minimized += 1
        return True

    win32gui.EnumWindows(_minimize_if_distracting, None)
    if minimized:
        logger.info("%d fenêtre(s) distrayante(s) minimisée(s) à l'entrée en Deep Work.", minimized)
    return minimized


def _process_name(hwnd: int) -> str | None:
    """Résout le nom de process propriétaire de `hwnd`.

    Returns:
        Le nom du process, ou `None` s'il est inaccessible (process déjà
        terminé, droits insuffisants).
    """
    import psutil
    import win32process

    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        name: str = psutil.Process(pid).name()
        return name
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None


def _foreground_window() -> tuple[int, str] | None:
    """Résout le hwnd et le nom de process de la fenêtre au premier plan.

    Returns:
        `(hwnd, process_name)`, ou `None` si aucune fenêtre active n'a pu
        être lue (aucune fenêtre au premier plan, process inaccessible).
    """
    import win32gui

    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        return None
    process_name = _process_name(hwnd)
    if process_name is None:
        return None
    return hwnd, process_name


def _send_close_tab_shortcut() -> None:
    """Simule Ctrl+W — raccourci universel de fermeture d'onglet (Chromium/Gecko)."""
    import pyautogui

    pyautogui.hotkey("ctrl", "w")
