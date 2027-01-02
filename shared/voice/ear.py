"""Oreille d'Iris : écrit ce que dit un cours, sur l'ordinateur et sans Internet (Parakeet).

Le modèle est téléchargé une fois (voir `ear_download.py`). Le son n'est jamais écrit sur le disque.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING, Final

from shared.app_paths import app_data_dir

if TYPE_CHECKING:
    from onnx_asr.adapters import TextResultsAsrAdapter

logger = logging.getLogger(__name__)

# Format du son : une voie, chaque point sur quatre octets (de -1 à 1).
SAMPLE_RATE: Final = 16_000
SAMPLE_BYTES = 4
BYTES_PER_S = SAMPLE_RATE * SAMPLE_BYTES
# Longueur d'un morceau. Dès huit secondes, l'oreille traduit parfois en anglais au lieu d'écrire.
PIECE_S = 6

_EAR_DIR_NAME = "ear-parakeet"
# Taille de chaque fichier du modèle : un fichier coupé ne passe pas pour un modèle complet.
EAR_FILES = {
    "config.json": 221,
    "vocab.txt": 93_939,
    "decoder_joint-model.int8.onnx": 23_543_873,
    "encoder-model.int8.onnx": 636_386_400,
}
_MODEL_NAME, _PRECISION = "nemo-parakeet-tdt-0.6b-v3", "int8"
# Morceaux écrits en même temps, quand le son est déjà là : trois fois trois fils vont une fois et
# demie plus vite qu'un seul morceau sur six, et laissent la moitié d'un ordinateur récent libre.
_MAX_AT_ONCE = 3
_MAX_THREADS = 3
_CORES_PER_PIECE = 4


class EarError(Exception):
    """Le modèle manque, est abîmé, ou l'ordinateur n'a plus de mémoire."""


def ear_dir() -> Path:
    """Dossier du modèle, hors du programme : il est téléchargé à la première utilisation."""
    return app_data_dir() / _EAR_DIR_NAME


def pieces_at_once() -> int:
    """Combien de morceaux cet ordinateur écrit en même temps."""
    return max(1, min(_MAX_AT_ONCE, (os.cpu_count() or 1) // _CORES_PER_PIECE))


class Ear:
    """Un seul modèle en mémoire, partagé par les enregistrements en cours."""

    def __init__(self, directory: Path | None = None) -> None:
        """Retient où est le modèle, sans le charger.

        Args:
            directory: Dossier du modèle (voir `ear_dir`).
        """
        self.directory = directory if directory is not None else ear_dir()
        self._model: TextResultsAsrAdapter | None = None
        # Qui s'en sert à tout moment, comme « Hi Iris » : recharger prendrait plusieurs secondes.
        self.awake_for: set[str] = set()
        self._lock = Lock()

    @property
    def is_installed(self) -> bool:
        """Le modèle est complet."""
        files = ((self.directory / name, size) for name, size in EAR_FILES.items())
        return all(file.is_file() and file.stat().st_size == size for file, size in files)

    @property
    def is_awake(self) -> bool:
        """Le modèle est en mémoire."""
        return self._model is not None

    def write_down(self, sounds: Sequence[bytes]) -> list[str]:
        """Écrit ce qui est dit dans chaque morceau. Bloquant : jamais sur le fil Qt.

        Args:
            sounds: Morceaux de `PIECE_S` secondes au plus, `pieces_at_once` au plus. Aucun : le
                modèle se charge, pour être prêt quand le son arrivera.

        Returns:
            Un texte par morceau, vide si personne ne parle.

        Raises:
            EarError: Le modèle n'a pas pu servir.
        """
        # Deux enregistrements à la fois : chacun son tour.
        with self._lock:
            try:
                return self._written(sounds)
            except Exception as error:
                # Toutes : une erreur propre à ONNX Runtime laisserait l'écriture en cours pour
                # toujours. Le type seul est gardé : le message peut contenir un chemin.
                raise EarError(type(error).__name__) from None

    def rest(self) -> None:
        """Rend la mémoire (un gigaoctet), sauf si `awake_for` nomme quelqu'un."""
        with self._lock:
            if not self.awake_for:
                self._model = None

    def _written(self, sounds: Sequence[bytes]) -> list[str]:
        import numpy

        model = self._model = self._model or _load(self.directory)

        def text_of(sound: bytes) -> str:
            wave = numpy.frombuffer(sound, numpy.float32)
            return model.recognize(wave, sample_rate=SAMPLE_RATE).strip()

        with ThreadPoolExecutor(_MAX_AT_ONCE, thread_name_prefix="ear") as writers:
            return list(writers.map(text_of, sounds))


def _load(directory: Path) -> TextResultsAsrAdapter:
    import onnx_asr
    import onnxruntime

    if not directory.is_dir():
        # `onnx_asr` irait le télécharger, sans rien demander ni vérifier son empreinte.
        raise FileNotFoundError(directory)

    # La version pour Windows signale son utilisation à Microsoft.
    onnxruntime.disable_telemetry_events()
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = max(1, min(_MAX_THREADS, (os.cpu_count() or 1) // 2))
    logger.info("Chargement de l'oreille d'Iris.")
    return onnx_asr.load_model(
        _MODEL_NAME,
        directory,
        quantization=_PRECISION,
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )
