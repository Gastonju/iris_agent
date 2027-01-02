"""Voix d'Iris gardée en mémoire, pour répondre tout de suite dans une conversation.

`Voice` relance le programme à chaque phrase : cinq secondes et plus avant le premier son. Ici il
reste ouvert et rend le son au fur et à mesure, en une demi-seconde. Il n'écoute que ce PC.
"""

from __future__ import annotations

import http.client
import logging
import os
import socket
import subprocess
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

from shared.voice.voice import (
    CONFIG_FILE,
    PROGRAM_NAME,
    SAMPLE_BYTES,
    SPEAKER_FILE,
    VoiceError,
    quiet_flags,
    voice_dir,
)

logger = logging.getLogger(__name__)

_HOST = "127.0.0.1"
# Juste après l'ouverture d'Iris, le PC est encore occupé.
_START_TIMEOUT_S = 60
_START_CHECK_S = 0.1
_SPEAK_TIMEOUT_S = 15
_CHUNK_BYTES = 4096
# En-tête d'un WAV : le son brut commence après le mot « data » et sa taille.
_DATA_MARK, _MARK_BYTES = b"data", 8
_MAX_HEADER_BYTES = 4096


class LiveVoice:
    """Un programme par appel. `close` l'arrête, quoi qu'il arrive."""

    def __init__(self, language: str, directory: Path | None = None) -> None:
        """Ne lance rien encore.

        Args:
            language: Langue installée (voir `Voice.speaks`).
            directory: Dossier de la voix (`voice_dir()` par défaut).
        """
        self._language = language
        self._directory = directory or voice_dir()
        self._process: subprocess.Popen[bytes] | None = None
        self._port = 0

    def open(self) -> None:
        """Lance la voix et attend qu'elle soit prête. Bloquant : jamais sur le fil Qt.

        Raises:
            VoiceError: Le programme manque, s'arrête ou ne répond pas.
        """
        self.close()
        self._port = _free_port()
        command = [
            str(self._directory / PROGRAM_NAME),
            "serve",
            f"--host={_HOST}",
            f"--port={self._port}",
            f"--config={self._language}/{CONFIG_FILE}",
            f"--default-voice={self._language}/{SPEAKER_FILE}",
            "--quantize",
        ]
        try:
            self._process = subprocess.Popen(
                command,
                cwd=self._directory,
                # Tout est déjà sur le disque : le programme ne doit rien télécharger.
                env={**os.environ, "HF_HUB_OFFLINE": "1"},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=quiet_flags(),
            )
        except OSError as error:
            raise VoiceError(type(error).__name__) from None
        self._wait_until_ready(self._process)

    def say(self, text: str) -> Iterator[bytes]:
        """Dit `text`, déjà écrit comme il se prononce. Rend le son dès qu'il sort.

        Raises:
            VoiceError: La voix n'est pas ouverte, ou ne répond plus. Ne transporte jamais le texte.
        """
        connection = http.client.HTTPConnection(_HOST, self._port, timeout=_SPEAK_TIMEOUT_S)
        body, kind = _form(text)
        try:
            connection.request("POST", "/tts", body, {"Content-Type": kind})
            answer = connection.getresponse()
            if answer.status != http.client.OK:
                raise VoiceError(str(answer.status))
            yield from _whole_samples(_without_header(answer))
        except (OSError, http.client.HTTPException) as error:
            raise VoiceError(type(error).__name__) from None
        finally:
            connection.close()

    def close(self) -> None:
        """Arrête le programme et rend sa mémoire."""
        process, self._process = self._process, None
        if process is not None:
            process.kill()
            process.wait()

    def _wait_until_ready(self, process: subprocess.Popen[bytes]) -> None:
        end = time.monotonic() + _START_TIMEOUT_S
        while time.monotonic() < end and process.poll() is None:
            try:
                socket.create_connection((_HOST, self._port), _START_CHECK_S).close()
            except OSError:
                time.sleep(_START_CHECK_S)
            else:
                return
        is_slow = process.poll() is None
        logger.warning("La voix %s.", "met trop de temps" if is_slow else "s'est arrêtée")
        self.close()
        raise VoiceError("pas prête")


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind((_HOST, 0))
        return int(probe.getsockname()[1])


def _form(text: str) -> tuple[bytes, str]:
    # Au hasard : le texte ne peut pas contenir la limite, donc pas ajouter de champ.
    limit = uuid.uuid4().hex
    head = f'--{limit}\r\nContent-Disposition: form-data; name="text"\r\n\r\n'
    return f"{head}{text}\r\n--{limit}--\r\n".encode(), f"multipart/form-data; boundary={limit}"


def _without_header(answer: http.client.HTTPResponse) -> Iterator[bytes]:
    head = b""
    while (start := head.find(_DATA_MARK)) < 0 or len(head) < start + _MARK_BYTES:
        chunk = answer.read1(_CHUNK_BYTES)
        if not chunk or len(head) > _MAX_HEADER_BYTES:
            raise VoiceError("son illisible")
        head += chunk
    yield head[start + _MARK_BYTES :]
    while chunk := answer.read1(_CHUNK_BYTES):
        yield chunk


def _whole_samples(chunks: Iterator[bytes]) -> Iterator[bytes]:
    rest = b""
    for chunk in chunks:
        sound = rest + chunk
        whole = len(sound) // SAMPLE_BYTES * SAMPLE_BYTES
        rest = sound[whole:]
        if whole:
            yield sound[:whole]
