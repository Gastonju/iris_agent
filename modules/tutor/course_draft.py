"""Cours en préparation : l'élève y réunit PDF, enregistrements, photos et vidéos écoutées.

Il continue fenêtre fermée, et se retrouve après un redémarrage : une heure d'écoute ne se perd pas.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import Enum, StrEnum, auto
from pathlib import Path
from threading import Event, Thread
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal

from modules.tutor.computer_sound import ComputerSound
from modules.tutor.course import pdf_pages
from modules.tutor.course_documents import MAX_PHOTOS, CourseDocuments
from modules.tutor.recording import Recording
from shared.i18n.translator import tr
from shared.pdf_text.pdf_file import PdfError
from shared.voice.ear import Ear
from shared.voice.ear_download import EarDownload
from shared.voice.note_taker import NotesState, NoteTaker
from shared.voice.sound_queue import SoundSource

logger = logging.getLogger(__name__)

RECORDING_SUFFIXES = frozenset(
    ".aac .avi .flac .m4a .m4v .mkv .mov .mp3 .mp4 .mpeg .mpg .ogg .opus .wav .webm .wma "
    ".wmv".split()
)
PHOTO_SUFFIXES = frozenset({".jpeg", ".jpg", ".png", ".webp"})
_PDF_SUFFIX = ".pdf"
_FILE_NAME = "tutor_draft.json"
# L'élève tape encore : attendre qu'il s'arrête pour enregistrer.
_SAVE_AFTER_MS = 1000
# Quelques mots ne suffisent pas : l'IA écrirait des fiches passe-partout.
_MIN_TEXT_CHARS = 150

# Textes sources en français, à traduire avec `tr()`.
_ONE_PDF_TEXT = (
    "Un cours n'a qu'un PDF : ses pages servent de repère au reste. Retire celui qui est là pour "
    "en mettre un autre, ou fais-en un second cours."
)
_TOO_MANY_PHOTOS_TEXT = "Iris regarde {count} photos par cours, pas plus. Garde les plus utiles."
_UNKNOWN_FILE_TEXT = (
    "Iris ne sait pas lire ce genre de fichier. Choisis un PDF, un enregistrement, une vidéo ou "
    "une photo en JPEG ou en PNG."
)


class DocumentKind(StrEnum):
    """D'où vient un document."""

    PDF = "pdf"
    PHOTO = "photo"
    RECORDING = "recording"
    # Ce que jouait l'ordinateur.
    LISTENING = "listening"


class DocumentState(Enum):
    """Où en est un document."""

    # Enregistrement qui attend son tour, ou l'oreille d'Iris.
    WAITING = auto()
    WRITING = auto()
    READY = auto()
    # Le son n'a pas pu être lu jusqu'au bout. Ce qui est écrit est gardé.
    FAILED = auto()


_STATES = {
    NotesState.WRITING: DocumentState.WRITING,
    NotesState.DONE: DocumentState.READY,
    NotesState.FAILED: DocumentState.FAILED,
}


@dataclass(eq=False)
class DraftDocument:
    """Un document du cours en préparation."""

    kind: DocumentKind
    title: str = field(repr=False)
    path: Path | None = field(default=None, repr=False)
    notes: NoteTaker | None = field(default=None, repr=False)
    # Écrit avant un redémarrage d'Iris.
    kept_text: str = field(default="", repr=False)
    # Retiré par l'élève, cours créé ou Tutor éteint : inutile de finir de lire son PDF.
    is_dropped: Event = field(default_factory=Event, repr=False, compare=False)

    @property
    def text(self) -> str:
        """Ce qu'Iris a entendu, un paragraphe par ligne."""
        return self.kept_text if self.notes is None else self.notes.text

    @property
    def state(self) -> DocumentState:
        """Où il en est."""
        if self.notes is not None:
            return _STATES[self.notes.state]
        is_waiting = self.kind is DocumentKind.RECORDING and not self.kept_text
        return DocumentState.WAITING if is_waiting else DocumentState.READY


class CourseDraft(QObject):
    """Un seul cours se prépare à la fois. À n'utiliser que depuis le fil Qt."""

    # Document ajouté, retiré ou avancé, ou téléchargement en cours.
    changed = Signal()

    def __init__(
        self,
        directory: Path,
        ear: Ear | None = None,
        *,
        open_recording: Callable[[Path], SoundSource] = Recording,
        listen_to_computer: Callable[[], SoundSource] = ComputerSound,
        read_pdf: Callable[[Path, Event], object] = pdf_pages,
        parent: QObject | None = None,
    ) -> None:
        """Retrouve le cours en préparation, sans rien écouter jusqu'à `resume`.

        Args:
            directory: Dossier où le garder.
            ear: Oreille d'Iris.
            open_recording: Donne le son d'un fichier.
            listen_to_computer: Donne le son que joue l'ordinateur.
            read_pdf: Lit un PDF, et retient son texte pour la création du cours. S'arrête quand
                son second argument est levé.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._file = directory / _FILE_NAME
        self._ear = ear if ear is not None else Ear()
        self._open_recording, self._listen_to_computer = open_recording, listen_to_computer
        self._read_pdf = read_pdf
        self._documents: list[DraftDocument] = []
        self._text = ""
        # L'élève a cliqué sur « Créer mon cours » avant la fin de l'écriture.
        self.is_wanted = False
        # Titre de la vidéo qu'il voulait écouter quand l'oreille manquait, `None` sinon.
        self.video_title: str | None = None
        self.download = EarDownload(self._ear, parent=self)
        self.download.changed.connect(self._on_download)
        self._save_soon = QTimer(self)
        self._save_soon.setSingleShot(True)
        self._save_soon.setInterval(_SAVE_AFTER_MS)
        self._save_soon.timeout.connect(self._save)
        self._restore()

    # ─── État ─────────────────────────────────────────────────────────────────

    @property
    def documents(self) -> tuple[DraftDocument, ...]:
        """Documents réunis, dans l'ordre d'ajout."""
        return tuple(self._documents)

    @property
    def text(self) -> str:
        """Texte collé par l'élève."""
        return self._text

    @text.setter
    def text(self, text: str) -> None:
        self._text = text
        self._save_soon.start()

    @property
    def is_empty(self) -> bool:
        """Rien n'a été ajouté."""
        return not self._documents and not self._text.strip()

    @property
    def is_writing(self) -> bool:
        """Il reste du son à écrire."""
        unfinished = (DocumentState.WAITING, DocumentState.WRITING)
        return any(document.state in unfinished for document in self._documents)

    @property
    def listening(self) -> DraftDocument | None:
        """Vidéo qu'Iris écoute en ce moment."""
        return next(
            (
                document
                for document in self._documents
                if document.kind is DocumentKind.LISTENING
                and document.state is DocumentState.WRITING
                and document.notes is not None
                and not document.notes.is_finishing
            ),
            None,
        )

    @property
    def has_ear(self) -> bool:
        """L'oreille d'Iris est sur l'ordinateur."""
        return self._ear.is_installed

    @property
    def is_too_short(self) -> bool:
        """Ni PDF ni photo, et trop peu de texte pour en tirer un cours."""
        if any(self._paths(kind) for kind in (DocumentKind.PDF, DocumentKind.PHOTO)):
            return False
        spoken = sum(len(document.text) for document in self._documents)
        return spoken + len(self._text.strip()) < _MIN_TEXT_CHARS

    def course_documents(self) -> CourseDocuments:
        """Tout ce qui servira au cours."""
        paths = {kind: self._paths(kind) for kind in (DocumentKind.PDF, DocumentKind.PHOTO)}
        spoken = [document for document in self._documents if document.text]
        title = spoken[0].title if spoken else ""
        if not title and not self._text.strip():
            title = tr("Photos de cours")
        return CourseDocuments(
            title=title,
            pdf=next(iter(paths[DocumentKind.PDF]), None),
            spoken=tuple(document.text for document in spoken),
            photos=paths[DocumentKind.PHOTO],
            text=self._text.strip(),
        )

    # ─── Choix de l'élève ─────────────────────────────────────────────────────

    def add_files(self, paths: Sequence[Path]) -> str:
        """Ajoute des fichiers. Les enregistrements s'écrivent tout de suite, si l'oreille est là.

        Returns:
            Pourquoi un fichier n'a pas été pris, déjà traduit. Vide si tout va bien.
        """
        problem = ""
        for path in paths:
            if any(document.path == path for document in self._documents):
                continue
            suffix = path.suffix.lower()
            if suffix == _PDF_SUFFIX:
                kind = DocumentKind.PDF
                if self._paths(kind):
                    problem = tr(_ONE_PDF_TEXT)
                    continue
            elif suffix in PHOTO_SUFFIXES:
                kind = DocumentKind.PHOTO
                if len(self._paths(kind)) >= MAX_PHOTOS:
                    problem = tr(_TOO_MANY_PHOTOS_TEXT).format(count=MAX_PHOTOS)
                    continue
            elif suffix in RECORDING_SUFFIXES:
                kind = DocumentKind.RECORDING
            else:
                problem = tr(_UNKNOWN_FILE_TEXT)
                continue
            title = " ".join(path.stem.replace("_", " ").split())
            document = DraftDocument(kind, title, path)
            self._documents.append(document)
            if kind is DocumentKind.PDF:
                Thread(
                    target=self._read_ahead,
                    args=(path, document.is_dropped),
                    name="pdf-ahead",
                    daemon=True,
                ).start()
        self.resume()
        return problem

    def listen(self, title: str) -> None:
        """Écoute ce que joue l'ordinateur, jusqu'à `stop_listening`.

        Args:
            title: Titre de la vidéo.
        """
        if self.listening is not None:
            return
        self.video_title = None
        document = DraftDocument(DocumentKind.LISTENING, title)
        self._documents.append(document)
        self._take_notes(document, self._listen_to_computer())
        self._on_changed()

    def stop_listening(self) -> None:
        """N'écoute plus. Ce qui a été entendu finit de s'écrire."""
        document = self.listening
        if document is not None and document.notes is not None:
            document.notes.finish()
            self._on_changed()

    def remove(self, document: DraftDocument) -> None:
        """Retire un document. Le fichier de l'élève ne bouge pas."""
        self._documents.remove(document)
        document.is_dropped.set()
        if document.notes is not None:
            document.notes.cancel()
        self.resume()

    def stop_download(self) -> None:
        """Arrête l'installation de l'oreille. Ce qui est reçu est gardé."""
        self.download.stop()
        self.changed.emit()

    def clear(self) -> None:
        """Le cours est créé : recommence à vide."""
        for document in self._documents:
            document.is_dropped.set()
            if document.notes is not None:
                document.notes.cancel()
        self._documents = []
        self._text, self.is_wanted, self.video_title = "", False, None
        self._on_changed()

    def resume(self) -> None:
        """Écrit le prochain enregistrement en attente, un à la fois."""
        if self.has_ear and not any(
            document.kind is DocumentKind.RECORDING and document.state is DocumentState.WRITING
            for document in self._documents
        ):
            for document in self._documents:
                if document.state is DocumentState.WAITING and document.path is not None:
                    self._take_notes(document, self._open_recording(document.path))
                    break
        self._on_changed()

    def stop(self) -> None:
        """Le Tutor s'éteint : plus rien n'est écouté. Tout se retrouve à la prochaine fois."""
        self.download.stop()
        self.is_wanted = False
        for document in self._documents:
            document.is_dropped.set()
            if document.notes is None or document.notes.state is not NotesState.WRITING:
                continue
            document.notes.cancel()
            if document.kind is DocumentKind.RECORDING:
                # Sera relu depuis le début : le fichier est toujours là.
                document.notes = None
        self._save()

    # ─── Écriture ─────────────────────────────────────────────────────────────

    def _take_notes(self, document: DraftDocument, source: SoundSource) -> None:
        notes = NoteTaker(source, self._ear, self)
        document.notes = notes
        notes.changed.connect(self.resume)
        notes.start()

    def _read_ahead(self, path: Path, is_dropped: Event) -> None:
        """Hors du fil Qt : le texte sera prêt quand l'élève créera son cours."""
        try:
            self._read_pdf(path, is_dropped)
        except (PdfError, OSError) as error:
            # Dit à l'élève quand il crée son cours : il a peut-être changé d'avis d'ici là.
            logger.info("PDF non lu d'avance : %s.", type(error).__name__)

    def _on_download(self) -> None:
        if self.download.share is None and self.has_ear:
            self.resume()
        else:
            self.changed.emit()

    def _on_changed(self) -> None:
        if self._ear.is_awake and not self.is_writing:
            # À part : l'oreille finit peut-être un morceau.
            Thread(target=self._ear.rest, name="ear-rest", daemon=True).start()
        self._save_soon.start()
        self.changed.emit()

    def _paths(self, kind: DocumentKind) -> tuple[Path, ...]:
        found = [document.path for document in tuple(self._documents) if document.kind is kind]
        return tuple(path for path in found if path is not None)

    # ─── D'un lancement à l'autre ─────────────────────────────────────────────

    def _save(self) -> None:
        self._save_soon.stop()
        try:
            if self.is_empty:
                self._file.unlink(missing_ok=True)
                return
            content = {"text": self._text, "documents": [_saved(one) for one in self._documents]}
            partial = self._file.with_suffix(".part")
            partial.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
            partial.replace(self._file)
        except OSError as error:
            logger.warning("Cours en préparation non gardé : %s.", type(error).__name__)

    def _restore(self) -> None:
        try:
            content = json.loads(self._file.read_text(encoding="utf-8"))
            self._documents = [
                document for item in content["documents"] if (document := _restored(item))
            ]
            self._text = str(content["text"])
        except FileNotFoundError:
            return
        except (OSError, ValueError, KeyError, TypeError) as error:
            logger.warning("Cours en préparation illisible : %s.", type(error).__name__)


def _saved(document: DraftDocument) -> dict[str, str]:
    # Un enregistrement coupé au milieu sera relu en entier.
    is_whole = document.kind is DocumentKind.LISTENING or document.state is DocumentState.READY
    return {
        "kind": document.kind.value,
        "title": document.title,
        "path": "" if document.path is None else str(document.path),
        "text": document.text if is_whole else "",
    }


def _restored(item: dict[str, Any]) -> DraftDocument | None:
    """`None` si le fichier a disparu, ou si rien n'avait été entendu."""
    kind, path = DocumentKind(item["kind"]), Path(item["path"]) if item["path"] else None
    text = str(item["text"])
    if not text and (path is None or not path.is_file()):
        return None
    return DraftDocument(kind, str(item["title"]), path, kept_text=text)
