"""Voix d'Iris (Pocket TTS), fabriquée sur cet ordinateur : aucun texte ne sort de la machine.

Le programme et les voix viennent de `scripts/build_voice.py`.
"""

from __future__ import annotations

import logging
import os
import platform
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from threading import Event

from shared.app_paths import app_data_dir

logger = logging.getLogger(__name__)

VOICE_DIR_NAME = "voice"
PROGRAM_NAME = "pocket-tts.exe" if platform.system() == "Windows" else "pocket-tts"
MODEL_FILE = "model.safetensors"
TOKENIZER_FILE = "tokenizer.json"
CONFIG_FILE = "config.yaml"
SPEAKER_FILE = "speaker.safetensors"
_NEEDED_FILES = (MODEL_FILE, TOKENIZER_FILE, CONFIG_FILE, SPEAKER_FILE)

# Son rendu : un canal, 16 bits.
SAMPLE_RATE = 24_000
SAMPLE_BYTES = 2
_SOUND_FORMAT = (1, SAMPLE_BYTES, SAMPLE_RATE)

# Une phrase prend 2 à 7 s, bien plus sur un PC chargé.
_TIMEOUT_S = 120
_CANCEL_CHECK_S = 0.1


class VoiceError(Exception):
    """Phrase impossible à dire. Ne transporte jamais le texte."""


def voice_dir() -> Path:
    """Dossier de la voix : celui de l'Iris installé, ou celui du développeur.

    Le second est hors du dépôt, donc commun à toutes les copies de travail.
    """
    # PyInstaller pose cet attribut : le dossier des fichiers livrés avec l'exécutable.
    packed = getattr(sys, "_MEIPASS", None)
    return (Path(packed) if packed else app_data_dir()) / VOICE_DIR_NAME


class Voice:
    """Dit des phrases en français ou en anglais, sans Internet."""

    def __init__(self, directory: Path | None = None) -> None:
        """Prépare la voix, sans rien lancer.

        Args:
            directory: Dossier de la voix (`voice_dir()` par défaut).
        """
        self._directory = directory or voice_dir()

    def speaks(self, language: str) -> bool:
        """Indique si la voix de cette langue est installée."""
        files = [self._directory / language / name for name in _NEEDED_FILES]
        return all(file.is_file() for file in [self._directory / PROGRAM_NAME, *files])

    def say(self, sentence: str, language: str, cancelled: Event) -> bytes:
        """Fabrique le son d'une phrase. Long (quelques secondes) : jamais sur le fil Qt.

        Args:
            sentence: Phrase déjà écrite comme elle se dit.
            language: Langue installée (voir `speaks`).
            cancelled: Levé pour arrêter le programme en cours.

        Returns:
            Son brut (voir `SAMPLE_RATE`), vide si la demande a été annulée.

        Raises:
            VoiceError: Le programme manque, échoue ou ne répond pas.
        """
        with tempfile.TemporaryDirectory(
            prefix="iris-voice-", ignore_cleanup_errors=True
        ) as folder:
            sound = Path(folder) / "sentence.wav"
            try:
                is_done = self._run(sentence, language, sound, cancelled)
                return _samples(sound) if is_done else b""
            except (OSError, EOFError, wave.Error, subprocess.SubprocessError) as error:
                # Le type seul : le message contient la ligne de commande, donc le texte.
                raise VoiceError(type(error).__name__) from None

    def _run(self, sentence: str, language: str, sound: Path, cancelled: Event) -> bool:
        # Chemins relatifs, comme dans `config.yaml` : le dossier peut être déplacé.
        command = [
            str(self._directory / PROGRAM_NAME),
            "generate",
            "--quiet",
            "--config",
            f"{language}/{CONFIG_FILE}",
            "--voice",
            f"{language}/{SPEAKER_FILE}",
            # Collé : une phrase qui commence par un tiret passerait pour une option.
            f"--text={sentence}",
            "--output-path",
            str(sound),
        ]
        process = subprocess.Popen(
            command,
            cwd=self._directory,
            # Tout est déjà sur le disque : le programme ne doit rien télécharger.
            env={**os.environ, "HF_HUB_OFFLINE": "1"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=_quiet_flags(),
        )
        try:
            for _ in range(int(_TIMEOUT_S / _CANCEL_CHECK_S)):
                if cancelled.is_set():
                    return False
                try:
                    status = process.wait(_CANCEL_CHECK_S)
                except subprocess.TimeoutExpired:
                    continue
                if status:
                    raise subprocess.SubprocessError
                return True
            raise subprocess.SubprocessError
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


def _quiet_flags() -> int:
    """Windows : pas de console à l'écran, et le reste de l'ordinateur passe avant la voix."""
    if sys.platform != "win32":
        return 0
    return subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS


def _samples(sound: Path) -> bytes:
    with wave.open(str(sound), "rb") as file:
        if (file.getnchannels(), file.getsampwidth(), file.getframerate()) != _SOUND_FORMAT:
            raise wave.Error
        return file.readframes(file.getnframes())
