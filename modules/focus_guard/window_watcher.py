"""Lecture de la fenêtre Windows actuellement au premier plan.

Les imports `pywin32`/`psutil` sont différés à l'intérieur de la fonction
(pas au niveau module) : permet de charger ce module même dans un
environnement sans ces dépendances, et facilite le monkeypatch en test.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ActiveWindow:
    """Fenêtre actuellement au premier plan."""

    process_name: str
    title: str


def get_active_window() -> ActiveWindow | None:
    """Lit la fenêtre Windows actuellement au premier plan.

    Returns:
        La fenêtre active, ou `None` si elle n'a pas pu être déterminée
        (aucune fenêtre au premier plan, process inaccessible, etc.).
    """
    import psutil
    import win32gui
    import win32process

    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        return None
    title = win32gui.GetWindowText(hwnd)
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        process_name = psutil.Process(pid).name()
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None
    return ActiveWindow(process_name=process_name, title=title)
