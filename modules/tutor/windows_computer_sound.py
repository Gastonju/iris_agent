"""Écoute de ce que jouent les haut-parleurs, par l'interface audio de Windows (WASAPI)."""

from __future__ import annotations

import ctypes
from collections.abc import Callable
from ctypes import POINTER, byref, c_int64, c_uint32, c_uint64, c_void_p, c_wchar_p
from ctypes.wintypes import DWORD, WORD
from threading import Event
from typing import Any

import comtypes
from comtypes import CLSCTX_ALL, COMMETHOD, GUID, HRESULT, IUnknown

from modules.tutor.ear import SAMPLE_BYTES, SAMPLE_RATE

_CLSID_DEVICES = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
# Haut-parleurs choisis dans Windows, pour l'usage courant.
_PLAYBACK, _DEFAULT_ROLE = 0, 0
_SHARED = 0
# Écoute de la sortie (LOOPBACK), convertie par Windows au format de l'oreille (AUTOCONVERTPCM,
# avec SRC_DEFAULT_QUALITY).
_STREAM_FLAGS = 0x00020000 | 0x80000000 | 0x08000000
_FLOAT_FORMAT = 3
# En centaines de nanosecondes : deux secondes de réserve si l'ordinateur est occupé.
_BUFFER = 20_000_000
_SILENT_FLAG = 0x2
_READ_EVERY_S = 0.1
# Un casque branché en cours de route : la sortie change, et l'ancienne se tait.
_CHECK_EVERY = 20
# Sorties perdues de suite avant de renoncer.
_MAX_LOSSES = 5
_LOSS_PAUSE_S = 1.0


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
    )


def listen(on_sound: Callable[[bytes], None], stopped: Event) -> None:
    """Transmet ce que joue l'ordinateur, jusqu'à ce que `stopped` soit levé. Bloquant.

    Suit la sortie choisie dans Windows si elle change. Rien n'arrive tant que rien ne joue.

    Raises:
        OSError: Aucune sortie utilisable.
    """
    comtypes.CoInitialize()
    try:
        devices = comtypes.CoCreateInstance(_CLSID_DEVICES, _Devices, CLSCTX_ALL)
        losses = 0
        while not stopped.is_set():
            try:
                if _follow(devices, on_sound, stopped):
                    losses = 0
            except comtypes.COMError as error:
                losses += 1
                if losses > _MAX_LOSSES:
                    raise OSError(f"sortie perdue ({error.hresult & 0xFFFFFFFF:#x})") from None
                stopped.wait(_LOSS_PAUSE_S)
    finally:
        comtypes.CoUninitialize()


def _follow(devices: Any, on_sound: Callable[[bytes], None], stopped: Event) -> bool:
    """Écoute la sortie du moment. Vrai quand une autre a pris sa place."""
    device = devices.GetDefaultAudioEndpoint(_PLAYBACK, _DEFAULT_ROLE)
    name = device.GetId()
    client: Any = ctypes.cast(
        device.Activate(byref(_AudioClient._iid_), CLSCTX_ALL, None), POINTER(_AudioClient)
    )
    wanted = _WaveFormat(
        _FLOAT_FORMAT,
        1,
        SAMPLE_RATE,
        SAMPLE_RATE * SAMPLE_BYTES,
        SAMPLE_BYTES,
        8 * SAMPLE_BYTES,
        0,
    )
    client.Initialize(_SHARED, _STREAM_FLAGS, _BUFFER, 0, byref(wanted), None)
    capture = ctypes.cast(client.GetService(byref(_CaptureClient._iid_)), POINTER(_CaptureClient))
    client.Start()
    rounds = 0
    try:
        while not stopped.wait(_READ_EVERY_S):
            if sound := _waiting_sound(capture):
                on_sound(sound)
            rounds += 1
            if rounds % _CHECK_EVERY == 0:
                current = devices.GetDefaultAudioEndpoint(_PLAYBACK, _DEFAULT_ROLE)
                if current.GetId() != name:
                    return True
        on_sound(_waiting_sound(capture))
    finally:
        client.Stop()
    return False


def _waiting_sound(capture: Any) -> bytes:
    sound = bytearray()
    while capture.GetNextPacketSize():
        data, frames, flags, _position, _clock = capture.GetBuffer()
        size = frames * SAMPLE_BYTES
        sound += bytes(size) if flags & _SILENT_FLAG else ctypes.string_at(data, size)
        capture.ReleaseBuffer(frames)
    return bytes(sound)
