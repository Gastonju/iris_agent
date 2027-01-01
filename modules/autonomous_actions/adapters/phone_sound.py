"""Le son du téléphone relié à « Mobile connecté ».

Pour Windows, ce PC est le kit mains libres du téléphone. Il en fait deux appareils de son : une
sortie, que l'interlocuteur entend, et une entrée, où l'on n'entend que lui. Le panneau « Son » ne
les montre pas, mais une appli peut les ouvrir pendant un appel. Essayé le 2027-01-01, avec un
Pixel 9 et un vrai appel.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from dataclasses import dataclass

_DEVICES = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio"
# Le dossier de chaque sens, et le début de ses identifiants.
_OUTPUTS, _INPUTS = ("Render", "{0.0.0.00000000}"), ("Capture", "{0.0.1.00000000}")
# D'où vient un appareil : le même texte aux deux bouts.
_ORIGIN = "{b3f8fa53-0004-438e-9003-51a46e139bfc},39"
# Le service Bluetooth d'un téléphone pour les appels. Un casque a 111E.
_PHONE_SERVICE = "{0000111F-"
# L'état d'un appareil, sans ce que Windows y ajoute.
_STATE, _IS_THERE = 0xF, 1


@dataclass(frozen=True)
class PhoneSound:
    """Ses deux bouts, par leur identifiant dans Windows."""

    # Ce qu'on y joue s'entend au bout du fil.
    to_other: str
    from_other: str


def linked_phone() -> PhoneSound | None:
    """Le téléphone relié en ce moment. Sa liaison se coupe et revient souvent d'elle-même."""
    outputs = {origin: name for origin, name, is_there in _phones(_OUTPUTS) if is_there}
    for origin, name, is_there in _phones(_INPUTS):
        if is_there and origin in outputs:
            return PhoneSound(outputs[origin], name)
    return None


def has_phone() -> bool:
    """Un téléphone a déjà été relié à ce PC, même s'il ne l'est pas en ce moment."""
    return any(True for _ in _phones(_OUTPUTS))


def _phones(side: tuple[str, str]) -> Iterator[tuple[str, str, bool]]:
    """Les téléphones connus : d'où ils viennent, leur identifiant, et s'ils sont là."""
    if sys.platform != "win32":
        return
    import winreg

    folder, start = side
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{_DEVICES}\{folder}") as devices:
            names = [winreg.EnumKey(devices, at) for at in range(winreg.QueryInfoKey(devices)[0])]
    except OSError:
        return
    for name in names:
        path = rf"{_DEVICES}\{folder}\{name}"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{path}\Properties") as properties:
                origin = str(winreg.QueryValueEx(properties, _ORIGIN)[0])
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as device:
                state = winreg.QueryValueEx(device, "DeviceState")[0]
        except OSError:
            # Un appareil sans origine, ou retiré entre-temps.
            continue
        if _PHONE_SERVICE in origin.upper():
            yield origin, f"{start}.{name}", state & _STATE == _IS_THERE
