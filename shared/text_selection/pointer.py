"""État de la souris hors des fenêtres d'Iris, une implémentation par OS (Strategy).

Lecture périodique plutôt qu'un hook souris global : un hook bloqué ralentirait
la souris de tout le système. Linux et macOS : pas encore implémentés, la barre
n'y apparaît donc jamais.
"""

from __future__ import annotations

import platform
import sys
from dataclasses import dataclass
from typing import Protocol

from shared.text_selection.selection import ScreenPoint

_VK_LBUTTON = 0x01
_VK_RBUTTON = 0x02
_SM_SWAPBUTTON = 23
_KEY_DOWN_MASK = 0x8000


@dataclass(frozen=True)
class PointerState:
    """Bouton principal et position de la souris à un instant donné."""

    pressed: bool
    position: ScreenPoint


class PointerReader(Protocol):
    """Lit l'état de la souris, où qu'elle soit à l'écran."""

    def state(self) -> PointerState | None:
        """État courant, ou `None` s'il n'est pas lisible."""
        ...


class _WindowsPointerReader:
    """`GetAsyncKeyState`/`GetCursorPos`, lecture seule."""

    def state(self) -> PointerState | None:
        # Garde nécessaire à `mypy --strict` (voir `shared/animation_preference.py`).
        if sys.platform != "win32":
            return None

        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        point = wintypes.POINT()
        if not user32.GetCursorPos(ctypes.byref(point)):
            return None
        # `GetAsyncKeyState` lit le bouton physique : gaucher = boutons inversés.
        button = _VK_RBUTTON if user32.GetSystemMetrics(_SM_SWAPBUTTON) else _VK_LBUTTON
        pressed = bool(user32.GetAsyncKeyState(button) & _KEY_DOWN_MASK)
        return PointerState(pressed=pressed, position=ScreenPoint(point.x, point.y))


class _UnsupportedPointerReader:
    """Linux et macOS : pas encore implémenté."""

    def state(self) -> PointerState | None:
        return None


def pointer_reader() -> PointerReader:
    """Choisit l'implémentation selon l'OS courant."""
    if platform.system() == "Windows":
        return _WindowsPointerReader()
    return _UnsupportedPointerReader()
