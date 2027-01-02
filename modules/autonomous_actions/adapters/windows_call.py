"""Le son d'un appel passé par « Mobile connecté », quand Iris parle à la place de la personne.

Iris parle dans le téléphone relié, et n'écoute que lui (`phone_sound`). L'appli y envoie aussi le
micro de la personne : il est coupé pendant l'appel. Rien n'est enregistré.
"""

from __future__ import annotations

import logging
import platform
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import suppress
from queue import Empty, SimpleQueue
from threading import Event, Thread

from modules.autonomous_actions.adapters.phone_link import AppNotReady, OngoingCall
from modules.autonomous_actions.adapters.phone_sound import has_headset, has_phone, linked_phone
from shared.app_settings import SettingsStore
from shared.launcher.actions_controls import TalkNeed
from shared.voice.ear import BYTES_PER_S
from shared.voice.phone_tone import loudness

logger = logging.getLogger(__name__)

# Les micros coupés par Iris, à rétablir après l'appel. Sur le disque : Iris peut s'arrêter au
# milieu.
_MUTED_MICROPHONES = "actions_muted_microphones"
# Le téléphone reprend sa liaison au début d'un appel, et la perd parfois un instant.
_LINK_S = 15.0
_HEAR_S = 0.2
_SILENCE = bytes(int(_HEAR_S * BYTES_PER_S))
_WATCH_EVERY_S = 1.0
# L'appli change de page : le bouton disparaît parfois un instant. Plus longtemps au début, avant
# que le son arrive.
_MISSES, _FIRST_MISSES = 2, 10
_HANG_UP_S = 3.0
_RETRY_S = 0.3
# Une voix est dix fois plus forte. En dessous, la liaison n'a transmis que du vide.
_AUDIBLE = 0.005


class WindowsCall:
    """Voir `CallDevices`."""

    def __init__(self, settings: SettingsStore) -> None:
        """Ne touche à rien.

        Args:
            settings: Où les micros coupés sont retenus pendant un appel.
        """
        self._settings = settings

    @property
    def need(self) -> TalkNeed | None:
        """Voir `CallDevices.need`. Sa liaison peut dormir : l'appel la réveille."""
        if not has_phone():
            return TalkNeed.PHONE
        return TalkNeed.HEADSET if has_headset() else None

    def mute_microphone(self) -> None:
        """Voir `CallDevices.mute_microphone`."""
        from shared.voice.windows_sound import default_microphones, is_muted, set_muted

        # Déjà coupé par la personne : il le reste après.
        mine = sorted(one for one in default_microphones() if not is_muted(one))
        # Noté d'abord : Iris peut s'arrêter juste après.
        self._keep([*self._kept(), *mine])
        for one in mine:
            set_muted(one, True)

    def give_microphone_back(self) -> bool:
        """Voir `CallDevices.give_microphone_back`."""
        kept = self._kept()
        if not kept:
            return True
        from shared.voice.windows_sound import set_muted

        left = []
        for one in kept:
            try:
                set_muted(one, False)
            except OSError:
                # Débranché : les autres reviennent quand même.
                left.append(one)
        self._keep(left)
        return not left

    def is_left_muted(self) -> bool:
        """Voir `CallDevices.is_left_muted`."""
        from shared.voice.windows_sound import default_microphones

        kept = self._kept()
        try:
            return not default_microphones().isdisjoint(kept)
        except OSError:
            return bool(kept)

    def is_on_call(self) -> bool:
        """Voir `CallDevices.is_on_call`."""
        end = time.monotonic() + _HANG_UP_S
        call = OngoingCall()
        while time.monotonic() < end:
            with suppress(AppNotReady):
                return call.is_on()
            time.sleep(_RETRY_S)
        raise OSError("appli muette")

    def open_line(self, stopped: Event) -> _Line:
        """Voir `CallDevices.open_line`."""
        return _Line(stopped)

    def hang_up(self) -> bool:
        """Voir `CallDevices.hang_up`."""
        try:
            call = OngoingCall()
            # Un seul appui. Le bouton encore là : rien ne s'est passé, ou c'était un autre appel.
            return _comes_true(call.hang_up) and _comes_true(lambda: not call.is_on())
        except Exception as error:
            # Toutes : l'appel doit pouvoir se terminer, et le micro revenir.
            logger.error("Raccrocher a échoué : %s.", type(error).__name__)
        return False

    def _keep(self, microphones: list[str]) -> None:
        wanted = list(dict.fromkeys(microphones))
        if wanted != self._kept():
            self._settings.set(_MUTED_MICROPHONES, wanted or None)

    def _kept(self) -> list[str]:
        """Les micros pas encore rétablis."""
        kept = self._settings.get(_MUTED_MICROPHONES)
        if not isinstance(kept, list):
            return []
        return [one for one in kept if isinstance(one, str) and one]


class _Line:
    """Voir `CallLine`. `close` arrête l'écoute."""

    def __init__(self, stopped: Event) -> None:
        self._stopped, self._closed = stopped, Event()
        # Quand le téléphone a donné du son pour la dernière fois. Zéro : pas encore écouté.
        self._heard_at = 0.0
        self._heard_s = self._loudest = 0.0
        # Quand Iris a pu dire quelque chose pour la dernière fois.
        self._said_at = 0.0
        self._sounds: SimpleQueue[bytes] = SimpleQueue()
        self._kept = b""
        self._has_failed = self._is_over = False
        self._opened_at = time.monotonic()
        # Le téléphone donne du son, même vide : il n'en donne que pendant un appel.
        self._is_flowing = False
        self._start(self._watch)

    def _start(self, work: Callable[[], None]) -> None:
        Thread(target=work, name="call-line", daemon=True).start()

    def hear(self) -> bytes:
        if not self._heard_at:
            # Seulement une fois l'appel parti : avant, le téléphone n'a rien à faire entendre.
            self._heard_at = time.monotonic()
            self._note("Iris écoute")
            self._start(self._listen)
        sound, self._kept = self._kept + self._waiting(), b""
        if sound:
            return sound
        if self._has_failed:
            raise OSError("écoute perdue")
        try:
            return self._sounds.get(timeout=_HEAR_S)
        except Empty:
            # La liaison avec le téléphone s'établit.
            return _SILENCE

    def forget(self, keep_s: float) -> None:
        self._kept = (self._kept + self._waiting())[-int(keep_s * BYTES_PER_S) :]

    def play(self, sound: Iterable[bytes]) -> None:
        """Attend le téléphone si sa liaison se coupe un instant, et reprend la phrase."""
        from shared.voice.windows_sound import play

        rest = self._noted(sound)
        self._said_at = time.monotonic()
        while not (self._is_over or self._stopped.is_set()):
            if (phone := linked_phone()) is not None:
                with suppress(OSError):
                    play(rest, phone.to_other, self._stopped)
                    return
            if time.monotonic() > self._said_at + _LINK_S:
                raise OSError("téléphone perdu")
            self._stopped.wait(_RETRY_S)

    def _noted(self, sound: Iterable[bytes]) -> Iterator[bytes]:
        for piece in sound:
            self._said_at = time.monotonic()
            yield piece

    def is_over(self) -> bool:
        return self._is_over

    def has_sound(self) -> bool:
        return self._loudest >= _AUDIBLE

    def close(self) -> None:
        """N'écoute plus."""
        self._closed.set()

    def _waiting(self) -> bytes:
        sound = bytearray()
        while not self._sounds.empty():
            sound += self._sounds.get()
        return bytes(sound)

    def _listen(self) -> None:
        """Écoute le téléphone, et le reprend si sa liaison se coupe un instant.

        Le son change parfois de chemin quand l'autre décroche : l'écoute déjà ouverte se fige. Tant
        que rien ne s'est entendu, c'est à la conversation de dire quand renoncer.
        """
        from shared.voice.windows_sound import listen_to

        while not self._closed.is_set() and not self._is_lost():
            if (phone := linked_phone()) is not None:
                with suppress(OSError):
                    listen_to(phone.from_other, self._on_sound, self._closed)
            if self._is_flowing and not self._closed.is_set():
                self._is_flowing = False
                self._note("le son ne vient plus")
            self._closed.wait(_RETRY_S)
        if not self._closed.is_set():
            logger.warning("Le téléphone n'est plus relié : l'appel n'est plus écouté.")
            self._has_failed = True
        # Seulement combien : rien de ce qui s'est dit.
        logger.info(
            "Son de l'appel : %.0f s reçues, force %.3f au plus.", self._heard_s, self._loudest
        )

    def _is_lost(self) -> bool:
        return self.has_sound() and time.monotonic() > self._heard_at + _LINK_S

    def _note(self, what: str) -> None:
        """De quoi comprendre un appel raté : ce qui change, et quand. Jamais ce qui se dit."""
        logger.info("Appel, %.0f s : %s.", time.monotonic() - self._opened_at, what)

    def _on_sound(self, sound: bytes) -> None:
        self._heard_at = time.monotonic()
        self._heard_s += len(sound) / BYTES_PER_S
        if not self._is_flowing:
            self._is_flowing = True
            self._note("le son arrive")
        was_empty = not self.has_sound()
        self._loudest = max(self._loudest, loudness(sound))
        if was_empty and self.has_sound():
            self._note("quelque chose s'entend")
        self._sounds.put(sound)

    def _watch(self) -> None:
        """Remarque quand l'autre raccroche. À part : l'appli met parfois du temps à répondre."""
        try:
            self._follow(OngoingCall())
        except Exception as error:
            logger.error("L'appel n'est plus suivi : %s.", type(error).__name__)

    def _follow(self, call: OngoingCall) -> None:
        was_on, misses, is_shown = False, 0, False
        while not self._closed.wait(_WATCH_EVERY_S):
            try:
                is_on = call.is_on()
            except AppNotReady:
                continue
            if is_on != is_shown:
                is_shown = is_on
                self._note("« Raccrocher » est là" if is_on else "« Raccrocher » a disparu")
            was_on |= is_on
            misses = 0 if is_on else misses + 1
            # Jamais vu : le bouton a peut-être changé de nom, et l'appel dure. Il dure aussi tant
            # que le son arrive.
            is_gone = was_on and misses >= (_MISSES if self._heard_s else _FIRST_MISSES)
            is_over = is_gone and not self._is_flowing
            if is_over and not self._is_over:
                self._note("fini")
            self._is_over = is_over


def _comes_true(question: Callable[[], bool]) -> bool:
    """L'appli met parfois un instant à répondre, ou à changer de page."""
    end = time.monotonic() + _HANG_UP_S
    while time.monotonic() < end:
        with suppress(AppNotReady):
            if question():
                return True
        time.sleep(_RETRY_S)
    return False


def create_windows_call(settings: SettingsStore) -> WindowsCall | None:
    """`None` hors de Windows : Iris n'y sait pas parler dans un appel."""
    return WindowsCall(settings) if platform.system() == "Windows" else None
