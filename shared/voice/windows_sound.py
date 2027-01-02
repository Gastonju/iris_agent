"""Le son de Windows (WASAPI) : écouter le PC ou une entrée, jouer ailleurs, y être seul."""

from __future__ import annotations

import ctypes
import logging
import os
import time
from collections.abc import Callable, Generator, Iterable
from contextlib import closing
from ctypes import POINTER, byref, c_int, c_int64, c_uint32, c_uint64, c_void_p, c_wchar_p
from ctypes.wintypes import BOOL, DWORD, WORD
from functools import partial
from threading import Event
from typing import Any, TypeVar

import comtypes
from comtypes import CLSCTX_ALL, COMMETHOD, GUID, HRESULT, IUnknown

from shared.voice import voice
from shared.voice.ear import SAMPLE_BYTES, SAMPLE_RATE

logger = logging.getLogger(__name__)

_T = TypeVar("_T")

_CLSID_DEVICES = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
_PLAYBACK, _RECORDING = 0, 1
# Windows retient un appareil par usage : courant, musique et films, appels.
_USUAL, _CALLS = 0, 2
_SHARED = 0
# Écoute de la sortie (LOOPBACK), convertie par Windows au format de l'oreille (AUTOCONVERTPCM,
# avec SRC_DEFAULT_QUALITY).
_STREAM_FLAGS = 0x00020000 | 0x80000000 | 0x08000000
_CONVERTED = 0x80000000 | 0x08000000
_INTEGER_FORMAT, _FLOAT_FORMAT = 1, 3
# En centaines de nanosecondes : deux secondes de réserve si l'ordinateur est occupé.
_BUFFER = 20_000_000
_SILENT_FLAG = 0x2
_READ_EVERY_S = 0.1
# Un casque branché en cours de route : la sortie change, et l'ancienne se tait.
_CHECK_EVERY = 20
# Sorties perdues de suite avant de renoncer.
_MAX_LOSSES = 5
_LOSS_PAUSE_S = 1.0
# La voix d'Iris : une demi-seconde d'avance, versée par petits bouts.
_PLAY_BUFFER, _PLAY_EVERY_S = 5_000_000, 0.02
# Une sortie figée n'avale plus rien, sans le dire.
_STUCK_S = 3.0
# Une entrée qui marche donne du son sans arrêt, même vide. Figée, elle se tait, sans erreur.
_MUTE_S = 1.0
# Un programme se sert d'un appareil en ce moment. Le numéro zéro : les sons de Windows.
_ACTIVE, _SYSTEM = 1, 0
# À quelle vitesse faire taire un programme qui se met à jouer, et depuis combien de temps Windows
# refuse quand il faut renoncer.
_SILENCE_EVERY_S, _REFUSED_S = 0.1, 2.0


class _WaveFormat(ctypes.Structure):
    _pack_ = 1
    _fields_ = (
        ("tag", WORD),
        ("channels", WORD),
        ("rate", DWORD),
        ("bytes_per_s", DWORD),
        ("block", WORD),
        ("bits", WORD),
        ("extra", WORD),
    )


# L'ordre des méthodes est celui de Windows : même celles qui ne servent pas doivent y être.
class _AudioClient(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")
    _methods_ = (
        COMMETHOD(
            [],
            HRESULT,
            "Initialize",
            (["in"], DWORD),
            (["in"], DWORD),
            (["in"], c_int64),
            (["in"], c_int64),
            (["in"], POINTER(_WaveFormat)),
            (["in"], POINTER(GUID)),
        ),
        COMMETHOD([], HRESULT, "GetBufferSize", (["out"], POINTER(c_uint32))),
        COMMETHOD([], HRESULT, "GetStreamLatency", (["out"], POINTER(c_int64))),
        COMMETHOD([], HRESULT, "GetCurrentPadding", (["out"], POINTER(c_uint32))),
        COMMETHOD(
            [],
            HRESULT,
            "IsFormatSupported",
            (["in"], DWORD),
            (["in"], POINTER(_WaveFormat)),
            (["out"], POINTER(c_void_p)),
        ),
        COMMETHOD([], HRESULT, "GetMixFormat", (["out"], POINTER(c_void_p))),
        COMMETHOD(
            [], HRESULT, "GetDevicePeriod", (["out"], POINTER(c_int64)), (["out"], POINTER(c_int64))
        ),
        COMMETHOD([], HRESULT, "Start"),
        COMMETHOD([], HRESULT, "Stop"),
        COMMETHOD([], HRESULT, "Reset"),
        COMMETHOD([], HRESULT, "SetEventHandle", (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetService", (["in"], POINTER(GUID)), (["out"], POINTER(c_void_p))),
    )


class _CaptureClient(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
    _methods_ = (
        COMMETHOD(
            [],
            HRESULT,
            "GetBuffer",
            (["out"], POINTER(c_void_p)),
            (["out"], POINTER(c_uint32)),
            (["out"], POINTER(DWORD)),
            (["out"], POINTER(c_uint64)),
            (["out"], POINTER(c_uint64)),
        ),
        COMMETHOD([], HRESULT, "ReleaseBuffer", (["in"], c_uint32)),
        COMMETHOD([], HRESULT, "GetNextPacketSize", (["out"], POINTER(c_uint32))),
    )


class _RenderClient(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{F294ACFC-3146-4483-A7BF-ADDCA7C260E2}")
    _methods_ = (
        COMMETHOD([], HRESULT, "GetBuffer", (["in"], c_uint32), (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "ReleaseBuffer", (["in"], c_uint32), (["in"], DWORD)),
    )


class _Device(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
    _methods_ = (
        COMMETHOD(
            [],
            HRESULT,
            "Activate",
            (["in"], POINTER(GUID)),
            (["in"], DWORD),
            (["in"], c_void_p),
            (["out"], POINTER(c_void_p)),
        ),
        COMMETHOD([], HRESULT, "OpenPropertyStore", (["in"], DWORD), (["out"], POINTER(c_void_p))),
        COMMETHOD([], HRESULT, "GetId", (["out"], POINTER(c_wchar_p))),
    )


class _Devices(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
    _methods_ = (
        COMMETHOD(
            [],
            HRESULT,
            "EnumAudioEndpoints",
            (["in"], DWORD),
            (["in"], DWORD),
            (["out"], POINTER(c_void_p)),
        ),
        COMMETHOD(
            [],
            HRESULT,
            "GetDefaultAudioEndpoint",
            (["in"], DWORD),
            (["in"], DWORD),
            (["out"], POINTER(POINTER(_Device))),
        ),
        COMMETHOD(
            [], HRESULT, "GetDevice", (["in"], c_wchar_p), (["out"], POINTER(POINTER(_Device)))
        ),
    )


class _Volume(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
    _methods_ = (
        # Onze méthodes qui ne servent pas ici. Jamais appelées : leur forme n'est pas la vraie.
        *(COMMETHOD([], HRESULT, f"Unused{number}") for number in range(11)),
        COMMETHOD([], HRESULT, "SetMute", (["in"], BOOL), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(BOOL))),
    )


class _Session(IUnknown):  # type: ignore[misc]
    """Ce qu'un programme joue, ou écoute, sur un appareil."""

    _iid_ = GUID("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")
    _methods_ = (
        COMMETHOD([], HRESULT, "GetState", (["out"], POINTER(c_int))),
        *(COMMETHOD([], HRESULT, f"Unused{number}") for number in range(10)),
        COMMETHOD([], HRESULT, "GetProcessId", (["out"], POINTER(DWORD))),
    )


class _Sessions(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{E2F5BB11-0570-40CA-ACDD-3AA01277DEE8}")
    _methods_ = (
        COMMETHOD([], HRESULT, "GetCount", (["out"], POINTER(c_int))),
        COMMETHOD(
            [], HRESULT, "GetSession", (["in"], c_int), (["out"], POINTER(POINTER(IUnknown)))
        ),
    )


class _SessionManager(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")
    _methods_ = (
        *(COMMETHOD([], HRESULT, f"Unused{number}") for number in range(2)),
        COMMETHOD([], HRESULT, "GetSessionEnumerator", (["out"], POINTER(POINTER(_Sessions)))),
    )


class _SessionVolume(IUnknown):  # type: ignore[misc]
    _iid_ = GUID("{87CE5498-68D6-44E5-9215-6DA47EF883D8}")
    _methods_ = (
        *(COMMETHOD([], HRESULT, f"Unused{number}") for number in range(2)),
        COMMETHOD([], HRESULT, "SetMute", (["in"], BOOL), (["in"], c_void_p)),
        COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(BOOL))),
    )


def listen(on_sound: Callable[[bytes], None], stopped: Event) -> None:
    """Transmet ce que joue l'ordinateur, jusqu'à ce que `stopped` soit levé. Bloquant.

    Suit la sortie choisie dans Windows si elle change. Rien n'arrive tant que rien ne joue.

    Args:
        on_sound: Reçoit la suite, au format de l'oreille.
        stopped: Levé pour arrêter.

    Raises:
        OSError: Aucune sortie utilisable.
    """
    _with_devices(partial(_listen, on_sound=on_sound, stopped=stopped))


def listen_to(device: str, on_sound: Callable[[bytes], None], stopped: Event) -> None:
    """Transmet ce qu'entend une entrée, jusqu'à ce que `stopped` soit levé. Bloquant.

    Args:
        device: Identifiant de l'entrée, celui de Windows.
        on_sound: Reçoit la suite, au format de l'oreille.
        stopped: Levé pour arrêter.

    Raises:
        OSError: L'entrée n'existe plus, refuse d'être écoutée, ou ne donne plus rien.
    """
    _with_devices(partial(_listen_to, name=device, on_sound=on_sound, stopped=stopped))


def play(sound: Iterable[bytes], device: str, stopped: Event) -> None:
    """Joue la voix d'Iris dans une sortie, au format de `Voice`. Bloquant, jusqu'au dernier son.

    Args:
        sound: Le son, au fur et à mesure.
        device: Identifiant de la sortie, celui de Windows.
        stopped: Levé pour couper tout de suite.

    Raises:
        OSError: La sortie n'existe plus, ou refuse le son.
    """
    _with_devices(partial(_play, sound=sound, name=device, stopped=stopped))


def is_microphone_muted() -> bool:
    """Le micro dont Windows se sert pour les appels est coupé, pour toutes les applis.

    Raises:
        OSError: Aucun micro, ou Windows ne répond pas.
    """
    return _with_devices(_is_microphone_muted)


def is_used(device: str) -> bool:
    """Un autre programme qu'Iris se sert de cet appareil en ce moment.

    Raises:
        OSError: L'appareil n'existe plus.
    """
    return _with_devices(lambda devices: bool(_others(devices, device)))


def is_alone(device: str) -> bool:
    """Dans cette sortie, on n'entend que ce qu'Iris y joue.

    Raises:
        OSError: La sortie n'existe plus.
    """
    return _with_devices(lambda devices: all(one.GetMute() for one in _others(devices, device)))


def silence_others(find: Callable[[], Iterable[str]], stopped: Event) -> None:
    """Fait taire les autres programmes dans des sorties, puis leur rend la parole. Bloquant.

    Args:
        find: Ces sorties, par leur identifiant dans Windows. Redemandées à chaque regard : celle
            d'un téléphone disparaît et revient.
        stopped: Levé pour qu'on les entende de nouveau.

    Raises:
        OSError: Windows refuse : l'un d'eux s'entend peut-être.
    """
    _with_devices(partial(_silence_others, find=find, stopped=stopped))


def _with_devices(work: Callable[[Any], _T]) -> _T:
    """Ouvre Windows pour `work`, qui garde ses objets pour lui.

    Rendus après `CoUninitialize`, ils pourraient faire tomber Iris.
    """
    comtypes.CoInitialize()
    try:
        return work(comtypes.CoCreateInstance(_CLSID_DEVICES, _Devices, CLSCTX_ALL))
    except comtypes.COMError as error:
        raise OSError(f"son perdu ({_code(error):#x})") from None
    finally:
        comtypes.CoUninitialize()


def _code(error: comtypes.COMError) -> int:
    return int(error.hresult) & 0xFFFFFFFF


def _listen(devices: Any, on_sound: Callable[[bytes], None], stopped: Event) -> None:
    losses = 0
    while not stopped.is_set():
        try:
            if _follow(devices, on_sound, stopped):
                losses = 0
        except comtypes.COMError:
            losses += 1
            if losses > _MAX_LOSSES:
                raise
            stopped.wait(_LOSS_PAUSE_S)


def _listen_to(devices: Any, name: str, on_sound: Callable[[bytes], None], stopped: Event) -> None:
    with closing(_captured(devices.GetDevice(name), _CONVERTED, stopped)) as sounds:
        end = time.monotonic() + _MUTE_S
        for sound in sounds:
            if sound:
                on_sound(sound)
                end = time.monotonic() + _MUTE_S
            elif time.monotonic() > end:
                raise OSError("entrée figée")


def _play(devices: Any, sound: Iterable[bytes], name: str, stopped: Event) -> None:
    client = _client_of(devices.GetDevice(name))
    wanted = _format(_INTEGER_FORMAT, voice.SAMPLE_RATE, voice.SAMPLE_BYTES)
    client.Initialize(_SHARED, _CONVERTED, _PLAY_BUFFER, 0, byref(wanted), None)
    render = ctypes.cast(client.GetService(byref(_RenderClient._iid_)), POINTER(_RenderClient))
    client.Start()
    try:
        for piece in sound:
            _pour(client, render, piece, stopped)
        end = time.monotonic() + _STUCK_S
        while client.GetCurrentPadding() and time.monotonic() < end:
            if stopped.wait(_PLAY_EVERY_S):
                break
    finally:
        client.Stop()


def _is_microphone_muted(devices: Any) -> bool:
    microphone = devices.GetDefaultAudioEndpoint(_RECORDING, _CALLS)
    return bool(_opened(microphone, _Volume).GetMute())


def _others(devices: Any, name: str) -> list[Any]:
    """Le volume de chaque autre programme qui se sert de cet appareil en ce moment."""
    found = []
    sessions = _opened(devices.GetDevice(name), _SessionManager).GetSessionEnumerator()
    for at in range(sessions.GetCount()):
        session = sessions.GetSession(at).QueryInterface(_Session)
        is_other = session.GetProcessId() not in (_SYSTEM, os.getpid())
        if is_other and session.GetState() == _ACTIVE:
            found.append(session.QueryInterface(_SessionVolume))
    return found


def _silence_others(devices: Any, find: Callable[[], Iterable[str]], stopped: Event) -> None:
    silenced: list[Any] = []
    end = time.monotonic() + _REFUSED_S
    try:
        while not stopped.is_set():
            playing, refusal = _silence(devices, find())
            # Sans attendre la fin : la sortie de qui s'arrête a peut-être disparu d'ici là.
            _give_back(one for one in silenced if not _is_playing(one))
            silenced = playing
            if not refusal:
                end = time.monotonic() + _REFUSED_S
            elif time.monotonic() > end:
                raise OSError(f"silence refusé ({refusal:#x})")
            stopped.wait(_SILENCE_EVERY_S)
    finally:
        _give_back(silenced)


def _silence(devices: Any, names: Iterable[str]) -> tuple[list[Any], int]:
    """Fait taire qui joue dans ces sorties. Un refus n'empêche pas de faire taire les autres.

    Returns:
        Le volume de chacun, même déjà muet : Windows retient parfois qu'un programme l'était, et
        il le resterait. Puis le code du dernier refus, ou zéro.
    """
    playing: list[Any] = []
    refusal = 0
    for name in names:
        try:
            playing += _others(devices, name)
        except comtypes.COMError as error:
            refusal = _code(error)
    for one in playing:
        try:
            if not one.GetMute():
                one.SetMute(True, None)
                logger.info("Un programme ne s'entend plus.")
        except comtypes.COMError as error:
            refusal = _code(error)
    return playing, refusal


def _is_playing(one: Any) -> bool:
    try:
        return bool(one.QueryInterface(_Session).GetState() == _ACTIVE)
    except comtypes.COMError:
        return False


def _give_back(silenced: Iterable[Any]) -> None:
    for one in silenced:
        try:
            one.SetMute(False, None)
            logger.info("Un programme s'entend de nouveau.")
        except comtypes.COMError as error:
            logger.warning("Un programme est peut-être resté muet (%#x).", _code(error))


def _client_of(device: Any) -> Any:
    return _opened(device, _AudioClient)


def _opened(device: Any, kind: Any) -> Any:
    return ctypes.cast(device.Activate(byref(kind._iid_), CLSCTX_ALL, None), POINTER(kind))


def _format(tag: int, rate: int, sample_bytes: int) -> _WaveFormat:
    """Une seule voie."""
    return _WaveFormat(tag, 1, rate, rate * sample_bytes, sample_bytes, 8 * sample_bytes, 0)


def _pour(client: Any, render: Any, sound: bytes, stopped: Event) -> None:
    """Verse le son à mesure que la sortie se vide."""
    room, rest = client.GetBufferSize(), sound
    end = time.monotonic() + _STUCK_S
    while len(rest) >= voice.SAMPLE_BYTES and not stopped.is_set():
        frames = min(room - client.GetCurrentPadding(), len(rest) // voice.SAMPLE_BYTES)
        if not frames:
            if time.monotonic() > end:
                raise OSError("sortie figée")
            stopped.wait(_PLAY_EVERY_S)
            continue
        end = time.monotonic() + _STUCK_S
        size = frames * voice.SAMPLE_BYTES
        ctypes.memmove(render.GetBuffer(frames), rest[:size], size)
        render.ReleaseBuffer(frames, 0)
        rest = rest[size:]


def _follow(devices: Any, on_sound: Callable[[bytes], None], stopped: Event) -> bool:
    """Écoute la sortie du moment. Vrai quand une autre a pris sa place."""
    device = devices.GetDefaultAudioEndpoint(_PLAYBACK, _USUAL)
    name = device.GetId()
    with closing(_captured(device, _STREAM_FLAGS, stopped)) as sounds:
        for rounds, sound in enumerate(sounds, start=1):
            if sound:
                on_sound(sound)
            if rounds % _CHECK_EVERY == 0:
                current = devices.GetDefaultAudioEndpoint(_PLAYBACK, _USUAL)
                if current.GetId() != name:
                    return True
    return False


def _captured(device: Any, flags: int, stopped: Event) -> Generator[bytes, None, None]:
    """Ce qui arrive, au format de l'oreille, jusqu'à `stopped`. Souvent vide, à fermer à la fin."""
    client = _client_of(device)
    wanted = _format(_FLOAT_FORMAT, SAMPLE_RATE, SAMPLE_BYTES)
    client.Initialize(_SHARED, flags, _BUFFER, 0, byref(wanted), None)
    capture = ctypes.cast(client.GetService(byref(_CaptureClient._iid_)), POINTER(_CaptureClient))
    client.Start()
    try:
        while not stopped.wait(_READ_EVERY_S):
            yield _waiting_sound(capture)
        yield _waiting_sound(capture)
    finally:
        client.Stop()


def _waiting_sound(capture: Any) -> bytes:
    sound = bytearray()
    while capture.GetNextPacketSize():
        data, frames, flags, _position, _clock = capture.GetBuffer()
        size = frames * SAMPLE_BYTES
        sound += bytes(size) if flags & _SILENT_FLAG else ctypes.string_at(data, size)
        capture.ReleaseBuffer(frames)
    return bytes(sound)
