"""Saisie de texte à la place de l'utilisateur, sous Windows."""

from __future__ import annotations

import ctypes
import sys
import time

_INPUT_KEYBOARD = 1
_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
# Maj, Ctrl, Alt, Windows gauche et droite : tenues, elles changeraient les lettres
# tapées en raccourcis de l'application.
_MODIFIER_KEYS = (0x10, 0x11, 0x12, 0x5B, 0x5C)
_KEY_DOWN_BIT = 0x8000
# Une longue phrase part par morceaux : si l'utilisateur change de fenêtre au
# milieu, la suite n'est pas tapée ailleurs.
_CHUNK_CHARS = 60
_CHUNK_DELAY_S = 0.02


class _KeyboardInput(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_uint16),
        ("wScan", ctypes.c_uint16),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _Input(ctypes.Structure):
    # `padding` : la structure de Windows a la taille d'un événement de souris.
    _fields_ = [
        ("type", ctypes.c_uint32),
        ("keyboard", _KeyboardInput),
        ("padding", ctypes.c_byte * 8),
    ]


def type_text(text: str, window: int) -> bool:
    """Tape `text` dans `window`, sur une seule ligne.

    Args:
        text: Texte à taper. Un retour à la ligne est refusé : « Entrée » envoie
            le message dans beaucoup d'applications.
        window: Fenêtre visée. Rien n'est tapé si une autre est passée devant.

    Returns:
        `True` si tout a été tapé.
    """
    if not text or any(char in text for char in "\r\n"):
        return False
    for start in range(0, len(text), _CHUNK_CHARS):
        if start:
            time.sleep(_CHUNK_DELAY_S)
        if not _type_chunk(text[start : start + _CHUNK_CHARS], window):
            return False
    return True


def _type_chunk(text: str, window: int) -> bool:
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    if user32.GetForegroundWindow() != window:
        return False
    if any(user32.GetAsyncKeyState(key) & _KEY_DOWN_BIT for key in _MODIFIER_KEYS):
        return False
    units = text.encode("utf-16-le")
    codes = [int.from_bytes(units[i : i + 2], "little") for i in range(0, len(units), 2)]
    events = (_Input * (2 * len(codes)))()
    for index, code in enumerate(codes):
        for offset, flags in enumerate((_KEYEVENTF_UNICODE, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP)):
            event = events[2 * index + offset]
            event.type = _INPUT_KEYBOARD
            event.keyboard = _KeyboardInput(0, code, flags, 0, 0)
    sent: int = user32.SendInput(len(events), events, ctypes.sizeof(_Input))
    return sent == len(events)
