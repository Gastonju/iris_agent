"""Téléchargement de l'oreille d'Iris, une seule fois, au clic de la personne."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Lock, Thread

import httpx
from PySide6.QtCore import QObject, Signal

from shared.voice.ear import EAR_FILES, Ear

logger = logging.getLogger(__name__)

# Parakeet TDT 0.6B v3 (NVIDIA, licence CC BY 4.0), converti par Ilya Stupakov. Une révision fixe :
# le modèle ne peut pas changer sans que l'empreinte le dise.
_ADDRESS = (
    "https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx/resolve/"
    "14bad591109f9512ad41f964d38c55b3c5d4a67e/"
)
_FINGERPRINTS = {
    # pragma: allowlist nextline secret
    "config.json": "eaab520009b972fb278a2ecdadb80661031aac7d14cda8b23b6a89eefe1ddd1c",
    # pragma: allowlist nextline secret
    "vocab.txt": "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d",
    "decoder_joint-model.int8.onnx": (
        # pragma: allowlist nextline secret
        "4a4a463225c6fb65618ce2d26b4a38e825a372a170b7dcbc1cd23a3e6d6dc5b0"
    ),
    "encoder-model.int8.onnx": (
        # pragma: allowlist nextline secret
        "9aae7296cc0207f48dab8f983a8a359ec21cf7bdc224d0e70af1a817681cc441"
    ),
}
_TIMEOUT_S = 30.0
_CHUNK_BYTES = 1 << 20
_TOTAL_BYTES = sum(EAR_FILES.values())
EAR_SIZE_MB = _TOTAL_BYTES // 1_000_000
# Deux modules peuvent le demander : écrits à deux, les mêmes fichiers seraient abîmés.
_ONE_AT_A_TIME = Lock()
_LOOK_EVERY_S = 0.5


@dataclass
class _Progress:
    done: int = 0


class EarDownload(QObject):
    """Avance en arrière-plan. Un téléchargement coupé reprend où il en était.

    Si un autre est déjà en cours, celui-ci suit son avancée, et prend la suite s'il s'arrête.
    """

    changed = Signal()

    _advanced = Signal(float)
    _ended = Signal(bool)

    def __init__(self, ear: Ear, address: str = _ADDRESS, parent: QObject | None = None) -> None:
        """Prépare le téléchargement, sans rien demander.

        Args:
            ear: Oreille à installer.
            address: Dossier en ligne où sont les fichiers.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._ear, self._address = ear, address
        self._cancelled = Event()
        # Part déjà reçue, `None` quand rien n'est en cours.
        self.share: float | None = None
        self.has_failed = False
        self._advanced.connect(self._on_advanced)
        self._ended.connect(self._on_ended)

    def start(self) -> None:
        """Commence, ou reprend. Sans effet si c'est déjà en cours."""
        if self.share is not None:
            return
        self.share, self.has_failed = 0.0, False
        self._cancelled = Event()
        Thread(target=self._run, args=(self._cancelled,), name="ear-download", daemon=True).start()
        self.changed.emit()

    def stop(self) -> None:
        """Arrête. Ce qui est reçu est gardé pour la prochaine fois."""
        self._cancelled.set()
        self.share = None

    def _run(self, cancelled: Event) -> None:
        """Hors du fil Qt."""
        while not _ONE_AT_A_TIME.acquire(timeout=_LOOK_EVERY_S):
            if cancelled.is_set():
                return
            self._advanced.emit(self._received() / _TOTAL_BYTES)
        try:
            self._download(cancelled)
        finally:
            _ONE_AT_A_TIME.release()

    def _received(self) -> int:
        """Ce qui est déjà sur le disque, fini ou en cours."""
        files = (self._ear.directory / name for name in EAR_FILES)
        return sum(_size_of(file) or _size_of(_partial(file)) for file in files)

    def _download(self, cancelled: Event) -> None:
        progress = _Progress()
        try:
            self._ear.directory.mkdir(parents=True, exist_ok=True)
            with httpx.Client(timeout=_TIMEOUT_S, follow_redirects=True) as client:
                for name in EAR_FILES:
                    self._fetch(client, name, progress, cancelled)
        except (httpx.HTTPError, OSError, ValueError) as error:
            logger.warning("Oreille non téléchargée : %s.", type(error).__name__)
            if not cancelled.is_set():
                self._ended.emit(False)
        else:
            if not cancelled.is_set():
                self._ended.emit(True)

    def _fetch(
        self, client: httpx.Client, name: str, progress: _Progress, cancelled: Event
    ) -> None:
        target, size = self._ear.directory / name, EAR_FILES[name]
        if not (target.is_file() and target.stat().st_size == size):
            partial = _partial(target)
            self._receive(client, name, partial, progress, cancelled)
            if cancelled.is_set():
                return
            if partial.stat().st_size < size:
                # Coupé en route : ce qui est là servira la prochaine fois.
                raise ConnectionError(name)
            if _fingerprint(partial) != _FINGERPRINTS[name]:
                # Recommencer de zéro : reprendre un fichier abîmé ne le réparerait pas.
                partial.unlink()
                raise ValueError(name)
            partial.replace(target)
        else:
            progress.done += size

    def _receive(
        self,
        client: httpx.Client,
        name: str,
        partial: Path,
        progress: _Progress,
        cancelled: Event,
    ) -> None:
        size = EAR_FILES[name]
        start = partial.stat().st_size if partial.is_file() else 0
        if start > size:
            start = 0
        headers = {"Range": f"bytes={start}-"} if start else {}
        if start == size:
            progress.done += size
            return
        with client.stream("GET", self._address + name, headers=headers) as answer:
            answer.raise_for_status()
            # Le site peut ignorer la reprise et tout renvoyer.
            if answer.status_code != httpx.codes.PARTIAL_CONTENT:
                start = 0
            progress.done += start
            with partial.open("ab" if start else "wb") as file:
                for chunk in answer.iter_bytes(_CHUNK_BYTES):
                    start += len(chunk)
                    if cancelled.is_set() or start > size:
                        return
                    file.write(chunk)
                    progress.done += len(chunk)
                    self._advanced.emit(progress.done / _TOTAL_BYTES)

    def _on_advanced(self, share: float) -> None:
        if self.share is not None:
            self.share = share
            self.changed.emit()

    def _on_ended(self, succeeded: bool) -> None:
        if self.share is None:
            # Fini juste avant l'arrêt. L'annoncer ferait écrire l'enregistrement, Tutor éteint.
            return
        self.share, self.has_failed = None, not succeeded
        self.changed.emit()


def _partial(file: Path) -> Path:
    return file.with_name(f"{file.name}.part")


def _size_of(file: Path) -> int:
    try:
        return file.stat().st_size
    except OSError:
        return 0


def _fingerprint(file: Path) -> str:
    with file.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()
