"""Le son d'un appel passé par « Mobile connecté », quand Iris parle à la place de la personne.

Iris parle dans le téléphone relié, et n'écoute que lui (`phone_sound`). Windows y envoie aussi le
micro de la personne : il se tait là, et seulement là. Couper le micro lui-même rendrait Iris
sourde : Windows ne laisse alors plus rien entendre de l'appel (relevé le 2027-01-02, dans un vrai
appel). Rien n'est enregistré.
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
from modules.autonomous_actions.adapters.phone_sound import (
    PhoneSound,
    has_headset,
    has_phone,
    linked_phones,
)
from shared.launcher.actions_controls import TalkNeed
from shared.voice.ear import BYTES_PER_S
from shared.voice.phone_tone import loudness

logger = logging.getLogger(__name__)

# Le téléphone reprend sa liaison au début d'un appel, et la perd parfois un instant.
_LINK_S = 15.0
_HEAR_S = 0.2
_SILENCE = bytes(int(_HEAR_S * BYTES_PER_S))
_WATCH_EVERY_S = 1.0
# L'appli change de page : le bouton disparaît parfois un instant. Plus longtemps au début, avant
# que le son arrive.
_MISSES, _FIRST_MISSES = 2, 10
_HANG_UP_S = 3.0
# Entre l'appui et la disparition du bouton : six secondes, relevées dans de vrais appels.
_GONE_S = 10.0
_RETRY_S = 0.3
# Ouverte avant que Windows ait installé le son de l'appel, l'écoute le renvoie au téléphone.
_SETTLES_S = 0.6
# Rendre le micro prend quelques millisecondes.
_GIVE_BACK_S = 1.0
# Une voix est dix fois plus forte. En dessous, la liaison n'a transmis que du vide.
_AUDIBLE = 0.005
# Regards de suite où le micro est coupé, avant de renoncer : il l'est parfois par erreur.
_MUTED_LOOKS = 3


class WindowsCall:
    """Voir `CallDevices`."""

    @property
    def need(self) -> TalkNeed | None:
        """Voir `CallDevices.need`. Sa liaison peut dormir : l'appel la réveille."""
        if not has_phone():
            return TalkNeed.PHONE
        if has_headset():
            return TalkNeed.HEADSET
        return TalkNeed.MICROPHONE if _is_microphone_muted() else None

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
            return _comes_true(call.hang_up) and _comes_true(lambda: not call.is_on(), _GONE_S)
        except Exception as error:
            # Toutes : la suite doit se faire, dont rendre la parole à la personne.
            logger.error("Raccrocher a échoué : %s.", type(error).__name__)
        return False


class _Line:
    """Voir `OpenLine`."""

    def __init__(self, stopped: Event) -> None:
        self._stopped, self._closed = stopped, Event()
        # Quand le téléphone a donné du son pour la dernière fois. Zéro : pas encore écouté.
        self._heard_at = 0.0
        self._heard_s = self._loudest = 0.0
        # Quand Iris a pu dire quelque chose pour la dernière fois.
        self._said_at = 0.0
        self._sounds: SimpleQueue[bytes] = SimpleQueue()
        self._kept = b""
        # Plus rien ne s'entend, ou la personne s'entend encore : à elle de continuer l'appel.
        self._has_failed = False
        self._is_over = False
        self._opened_at = time.monotonic()
        # Le téléphone donne du son, même vide : il n'en donne que pendant un appel.
        self._is_flowing = False
        self._silencing: Thread | None = None
        self._start(self._watch)

    def _start(self, work: Callable[[], None]) -> Thread:
        thread = Thread(target=work, name="call-line", daemon=True)
        thread.start()
        return thread

    def hear(self) -> bytes:
        if not self._heard_at:
            # Seulement une fois l'appel parti : avant, un appel serait celui de la personne, et
            # Iris la rendrait muette. Son micro n'y arrive que trois secondes après l'appui.
            self._heard_at = time.monotonic()
            self._note("Iris écoute")
            self._silencing = self._start(self._silence_the_person)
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
        """Attend le téléphone si sa liaison se coupe un instant, et reprend la phrase.

        Ne dit rien tant que l'autre entend encore la personne.
        """
        from shared.voice.windows_sound import is_alone, play

        rest = self._noted(sound)
        self._said_at = time.monotonic()
        while not (self._is_over or self._stopped.is_set()):
            if self._has_failed:
                raise OSError("appel perdu")
            phone = _phone_on_call()
            with suppress(OSError):
                if phone is not None and is_alone(phone.to_other):
                    play(rest, phone.to_other, self._stopped)
                    return
            if time.monotonic() > self._said_at + _LINK_S:
                self._note("il ne passe plus par ce PC" if phone is None else "Iris n'y parle plus")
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
        self._closed.set()
        if self._silencing is not None:
            # Une fois revenu de là, on entend de nouveau la personne.
            self._silencing.join(_GIVE_BACK_S)

    def _waiting(self) -> bytes:
        sound = bytearray()
        while not self._sounds.empty():
            sound += self._sounds.get()
        return bytes(sound)

    def _silence_the_person(self) -> None:
        """Tant que la ligne est ouverte, l'autre n'entend qu'Iris, quel que soit le téléphone."""
        from shared.voice.windows_sound import silence_others

        try:
            silence_others(lambda: [phone.to_other for phone in linked_phones()], self._closed)
        except Exception as error:
            # Toutes : sinon l'autre entendrait la personne, et la carte dirait le contraire.
            logger.error("La personne s'entend peut-être dans l'appel : %s.", repr(error))
            self._has_failed = True

    def _listen(self) -> None:
        """Écoute le téléphone, et le reprend si sa liaison se coupe un instant.

        Tant que rien ne s'est entendu, c'est à la conversation de dire quand renoncer.
        """
        from shared.voice.windows_sound import listen_to

        while not self._closed.is_set() and not self._is_lost():
            if (phone := _phone_on_call()) is not None:
                self._note("il passe par ce PC")
                self._closed.wait(_SETTLES_S)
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
        was_on, misses, is_shown, muted = False, 0, False, 0
        while not self._closed.wait(_WATCH_EVERY_S):
            # Coupé, Windows ne laisse plus rien entendre : Iris croirait que personne ne répond.
            muted = muted + 1 if self._heard_at and _is_microphone_muted() else 0
            if muted == _MUTED_LOOKS:
                self._note("le micro de ce PC est coupé")
                self._has_failed = True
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


def _phone_on_call() -> PhoneSound | None:
    """Le téléphone dont Windows se sert lui-même : il fait passer l'appel par ce PC.

    Deux peuvent être reliés, et un seul appelle.
    """
    from shared.voice.windows_sound import is_used

    for phone in linked_phones():
        with suppress(OSError):
            if is_used(phone.from_other):
                return phone
    return None


def _is_microphone_muted() -> bool:
    """Sans micro, ou si Windows ne répond pas : faux, l'appel dira le reste."""
    from shared.voice.windows_sound import is_microphone_muted

    with suppress(OSError):
        return is_microphone_muted()
    return False


def _comes_true(question: Callable[[], bool], timeout_s: float | None = None) -> bool:
    """L'appli met parfois un instant à répondre, ou à changer de page."""
    end = time.monotonic() + (_HANG_UP_S if timeout_s is None else timeout_s)
    while time.monotonic() < end:
        with suppress(AppNotReady):
            if question():
                return True
        time.sleep(_RETRY_S)
    return False


def create_windows_call() -> WindowsCall | None:
    """`None` hors de Windows : Iris n'y sait pas parler dans un appel."""
    return WindowsCall() if platform.system() == "Windows" else None
