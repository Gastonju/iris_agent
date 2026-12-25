"""Accès direct aux objets d'Office, assez rapide pour être fait plusieurs fois par seconde."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Any, ClassVar

import pythoncom
from comtypes.automation import IDispatch

# Valeur fixe de Windows (WinUser.h) : « donne-moi l'objet de l'application ».
_OBJID_NATIVEOM = 0xFFFFFFF0
_DEFAULT_LANGUAGE = 0


class OfficeObject:
    """Un objet d'Office : ses propriétés se lisent comme des attributs.

    `win32com` ferait pareil, mais redemande à Office la description de chaque objet : un
    relevé de PowerPoint prend 21 ms au lieu de 5.
    """

    # Numéro de chaque propriété, le même pour tous les objets d'une même sorte.
    _numbers: ClassVar[dict[tuple[str, str], int]] = {}

    def __init__(self, raw: Any, kind: str) -> None:
        """Enveloppe un objet reçu d'Office.

        Args:
            raw: L'objet, tel que `pythoncom` le donne.
            kind: Sa sorte : le chemin suivi pour l'obtenir.
        """
        self._raw = raw
        self._kind = kind

    def __getattr__(self, name: str) -> Any:
        """Lit une propriété."""
        return self._invoke(name, pythoncom.DISPATCH_PROPERTYGET)

    def call(self, name: str, *arguments: object) -> Any:
        """Appelle une méthode, ou lit une propriété qui demande des précisions."""
        flags = pythoncom.DISPATCH_METHOD | pythoncom.DISPATCH_PROPERTYGET
        return self._invoke(name, flags, *arguments)

    def put(self, name: str, value: object) -> None:
        """Change une propriété."""
        self._invoke(name, pythoncom.DISPATCH_PROPERTYPUT, value)

    def _invoke(self, name: str, flags: int, *arguments: object) -> Any:
        key = self._kind, name
        if key not in self._numbers:
            self._numbers[key] = self._raw.GetIDsOfNames(name)
        value = self._raw.Invoke(self._numbers[key], _DEFAULT_LANGUAGE, flags, True, *arguments)
        if isinstance(value, pythoncom.TypeIIDs[pythoncom.IID_IDispatch]):
            return OfficeObject(value, f"{self._kind}.{name}")
        return value


def office_object_of(pane: int, kind: str) -> OfficeObject:
    """Objet d'Office qui correspond à un volet de sa fenêtre.

    Raises:
        OSError: Office ne répond pas, ou ce volet n'en a pas.
    """
    # Garde nécessaire à `mypy --strict` (voir `shared/animation_preference.py`).
    if sys.platform != "win32":
        raise OSError("Office n'est géré que sous Windows.")
    pointer = ctypes.POINTER(IDispatch)()
    ctypes.oledll.oleacc.AccessibleObjectFromWindow(
        wintypes.HWND(pane),
        wintypes.DWORD(_OBJID_NATIVEOM),
        ctypes.byref(IDispatch._iid_),
        ctypes.byref(pointer),
    )
    address = ctypes.cast(pointer, ctypes.c_void_p).value
    return OfficeObject(pythoncom.ObjectFromAddress(address, pythoncom.IID_IDispatch), kind)
