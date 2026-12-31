"""Le son d'un appel passé par « Mobile connecté », quand Iris parle à la place de la personne.

L'appli prend la voix dans le micro choisi dans Windows. Pendant l'appel, ce micro est la sortie
d'un câble audio virtuel (VB-Cable, que la personne installe), et Iris parle à l'autre bout. Ce que
dit l'interlocuteur s'écoute sur les haut-parleurs. Rien n'est enregistré.
"""

from __future__ import annotations

import logging
import platform
import time
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass
from queue import Empty, SimpleQueue
from threading import Event, Thread

from modules.autonomous_actions.adapters.phone_link import AppNotReady, OngoingCall
from shared.app_settings import SettingsStore
from shared.voice.ear import BYTES_PER_S

logger = logging.getLogger(__name__)

# Les vrais micros, à remettre après l'appel. Sur le disque : Iris peut s'arrêter au milieu.
_OWN_MICROPHONES = "actions_own_microphones"
# Noms donnés par le câble à ses deux bouts, les mêmes dans toutes les langues.
_CABLE, _CABLE_ENTRY, _CABLE_EXIT = "VB-Audio Virtual Cable", "CABLE Input", "CABLE Output"
_HEAR_S = 0.2
_SILENCE = bytes(int(_HEAR_S * BYTES_PER_S))
_WATCH_EVERY_S = 1.0
# L'appli change de page : le bouton disparaît parfois un instant.
_MISSES = 2
_HANG_UP_S = 3.0
_RETRY_S = 0.3


@dataclass(frozen=True)
class _Cable:
    """Ses deux bouts, par leur identifiant dans Windows."""

    entry: str
    exit: str


class WindowsCall:
    """Voir `CallDevices`."""

    def __init__(self, settings: SettingsStore) -> None:
        """Remet les vrais micros si Iris s'est arrêtée au milieu d'un appel.

        Args:
            settings: Où ils sont retenus pendant un appel.
        """
        self._settings = settings
        self._cable: _Cable | None = None
        self.give_microphone_back()

    @property
    def is_ready(self) -> bool:
        """Voir `CallDevices.is_ready`."""
        self._cable = _find_cable()
        return self._cable is not None

    def lend_microphone(self) -> None:
        """Voir `CallDevices.lend_microphone`."""
        from shared.voice.windows_sound import ROLES, default_microphones, set_default_microphone

        cable = self._found_cable()
        own = {str(role): name for role, name in default_microphones().items()}
        others = {role: name for role, name in own.items() if name != cable.exit}
        self._settings.set(_OWN_MICROPHONES, {**self._kept(), **others})
        for role in ROLES:
            set_default_microphone(role, cable.exit)

    def give_microphone_back(self) -> None:
        """Voir `CallDevices.give_microphone_back`."""
        kept = self._kept()
        if not kept:
            return
        from shared.voice.windows_sound import default_microphones, set_default_microphone

        cable = _find_cable()
        try:
            now = default_microphones()
            for role, name in kept.items():
                # Changé à la main pendant l'appel : c'est ce choix qui compte.
                if cable is not None and now.get(int(role)) == cable.exit:
                    set_default_microphone(int(role), name)
        except OSError as error:
            logger.warning("Micro non remis : %s.", error)
        self._settings.set(_OWN_MICROPHONES, None)

    def open_line(self, stopped: Event) -> _Line:
        """Voir `CallDevices.open_line`."""
        return _Line(self._found_cable().entry, stopped)

    def hang_up(self) -> bool:
        """Voir `CallDevices.hang_up`."""
        end = time.monotonic() + _HANG_UP_S
        try:
            call = OngoingCall()
            while time.monotonic() < end:
                with suppress(AppNotReady):
                    if call.hang_up():
                        return True
                time.sleep(_RETRY_S)
        except Exception as error:
            # Toutes : l'appel doit pouvoir se terminer, et le micro revenir.
            logger.error("Raccrocher a échoué : %s.", type(error).__name__)
        return False

    def _found_cable(self) -> _Cable:
        if self._cable is None:
            raise OSError("câble absent")
        return self._cable

    def _kept(self) -> dict[str, str]:
        kept = self._settings.get(_OWN_MICROPHONES)
        if not isinstance(kept, dict):
            return {}
        return {
            role: name
            for role, name in kept.items()
            if role.isdecimal() and isinstance(name, str) and name
        }


class _Line:
    """Voir `CallLine`. `close` arrête l'écoute."""

    def __init__(self, entry: str, stopped: Event) -> None:
        self._entry, self._stopped = entry, stopped
        self._closed = Event()
        self._sounds: SimpleQueue[bytes] = SimpleQueue()
        self._kept = b""
        self._has_failed = self._is_over = False
        for work in (self._listen, self._watch):
            Thread(target=work, name="call-line", daemon=True).start()

    def hear(self) -> bytes:
        sound, self._kept = self._kept + self._waiting(), b""
        if sound:
            return sound
        if self._has_failed:
            raise OSError("écoute perdue")
        try:
            return self._sounds.get(timeout=_HEAR_S)
        except Empty:
            # Rien ne joue sur ce PC : Windows n'envoie rien du tout.
            return _SILENCE

    def forget(self, keep_s: float) -> None:
        self._kept = (self._kept + self._waiting())[-int(keep_s * BYTES_PER_S) :]

    def play(self, sound: Iterable[bytes]) -> None:
        from shared.voice.windows_sound import play

        play(sound, self._entry, self._stopped)

    def is_over(self) -> bool:
        return self._is_over

    def close(self) -> None:
        """N'écoute plus."""
        self._closed.set()

    def _waiting(self) -> bytes:
        sound = bytearray()
        while not self._sounds.empty():
            sound += self._sounds.get()
        return bytes(sound)

    def _listen(self) -> None:
        from shared.voice.windows_sound import listen

        try:
            listen(self._sounds.put, self._closed, is_for_calls=True)
        except OSError as error:
            logger.warning("Le son de l'appel n'est plus écouté : %s.", error)
            self._has_failed = True

    def _watch(self) -> None:
        """Remarque quand l'autre raccroche. À part : l'appli met parfois du temps à répondre."""
        try:
            self._follow(OngoingCall())
        except Exception as error:
            logger.error("L'appel n'est plus suivi : %s.", type(error).__name__)

    def _follow(self, call: OngoingCall) -> None:
        was_on, misses = False, 0
        while not self._closed.wait(_WATCH_EVERY_S):
            try:
                is_on = call.is_on()
            except AppNotReady:
                continue
            was_on |= is_on
            misses = 0 if is_on else misses + 1
            # Jamais vu : le bouton a peut-être changé de nom, et l'appel dure.
            self._is_over = was_on and misses >= _MISSES


def create_windows_call(settings: SettingsStore) -> WindowsCall | None:
    """`None` hors de Windows : Iris n'y sait pas parler dans un appel."""
    return WindowsCall(settings) if platform.system() == "Windows" else None


def _find_cable() -> _Cable | None:
    from PySide6.QtMultimedia import QAudioDevice, QMediaDevices

    def end_named(name: str, devices: Iterable[QAudioDevice]) -> str:
        found = (one for one in devices if one.description().startswith(name))
        cable = next((one for one in found if _CABLE in one.description()), None)
        return "" if cable is None else bytes(cable.id().data()).decode()

    entry = end_named(_CABLE_ENTRY, QMediaDevices.audioOutputs())
    exit_ = end_named(_CABLE_EXIT, QMediaDevices.audioInputs())
    return _Cable(entry, exit_) if entry and exit_ else None
