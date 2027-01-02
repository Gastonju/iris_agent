"""Écrire ce que dit un cours : le son, l'oreille, le téléchargement et le cours en préparation."""

from __future__ import annotations

import hashlib
import json
import struct
import time
import wave
from collections.abc import Callable, Iterator
from pathlib import Path
from threading import Barrier, Event, Thread
from typing import Any

import httpx
import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from modules.tutor import computer_sound, course_draft
from modules.tutor.computer_sound import ComputerSound
from modules.tutor.course_draft import CourseDraft, DocumentKind, DocumentState
from modules.tutor.recording import Recording
from shared.pdf_text.pdf_file import PdfError, PdfProblem
from shared.voice import ear_download, sound_queue
from shared.voice.ear import BYTES_PER_S, EAR_FILES, PIECE_S, Ear, EarError, pieces_at_once
from shared.voice.ear_download import EarDownload
from shared.voice.note_taker import NotesState, NoteTaker, _continued
from shared.voice.sound_queue import SoundQueue
from tests._tutor_sound import FakeEar, FakeSound, sound_of, wait_for_threads

_WAIT_MS = 5000


def _wait(is_done: Callable[[], bool]) -> None:
    """Laisse tourner Qt : `QTest.qWait` bloquerait les autres fils."""
    loop = QEventLoop()
    timer = QTimer()
    timer.timeout.connect(lambda: loop.quit() if is_done() else None)
    timer.start(5)
    QTimer.singleShot(_WAIT_MS, loop.quit)
    loop.exec()
    timer.stop()
    assert is_done()


# ─── File de son ─────────────────────────────────────────────────────────────


def test_a_long_sound_is_cut_in_pieces_without_losing_anything() -> None:
    queue = SoundQueue()
    sound = sound_of(95)
    queue.add(sound)
    queue.end()
    pieces = [piece for taken in iter(lambda: queue.take(Event()), []) for piece in taken]
    assert b"".join(pieces) == sound
    assert all(len(piece) <= PIECE_S * BYTES_PER_S for piece in pieces)
    assert queue.received_s == 95


def test_a_piece_is_cut_where_the_voice_stops() -> None:
    """Coupé au milieu d'un mot, le mot serait mal écrit deux fois."""
    queue = SoundQueue()
    # Une voix forte, un silence d'une seconde à partir de la quatrième, puis la voix.
    queue.add(sound_of(4) + bytes(BYTES_PER_S) + sound_of(4))
    piece = queue.take(Event())[0]
    assert 4 * BYTES_PER_S <= len(piece) <= 5 * BYTES_PER_S
    assert len(piece) % 4 == 0


def test_a_paused_video_does_not_keep_its_last_sentence() -> None:
    clock = [0.0]
    queue = SoundQueue(now=lambda: clock[0])
    queue.add(sound_of(3))
    assert not queue.is_quiet
    clock[0] = 5.0
    assert queue.is_quiet
    assert queue.take(Event()) == [sound_of(3)]


def test_taking_stops_at_once_when_cancelled() -> None:
    queue, cancelled, taken = SoundQueue(), Event(), []
    thread = Thread(target=lambda: taken.append(queue.take(cancelled)))
    thread.start()
    cancelled.set()
    thread.join(2)
    assert taken == [[]]


def test_a_live_video_is_written_as_it_comes_and_a_file_several_pieces_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sound_queue, "pieces_at_once", lambda: 3)
    queue = SoundQueue()
    queue.add(sound_of(PIECE_S))
    assert len(queue.take(Event())) == 1
    queue.add(sound_of(60))
    assert len(queue.take(Event())) == 3


@pytest.mark.parametrize(("cores", "expected"), [(None, 1), (2, 1), (8, 2), (18, 3)])
def test_a_small_computer_is_not_overwhelmed(
    monkeypatch: pytest.MonkeyPatch, cores: int | None, expected: int
) -> None:
    monkeypatch.setattr("shared.voice.ear.os.cpu_count", lambda: cores)
    assert pieces_at_once() == expected


def test_the_queue_asks_the_source_to_wait() -> None:
    queue = SoundQueue()
    queue.add(bytes(600 * BYTES_PER_S))
    assert queue.is_full
    queue.take(Event())
    assert not queue.is_full


# ─── Oreille ─────────────────────────────────────────────────────────────────


def test_a_cut_model_is_not_installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shared.voice.ear.EAR_FILES", {"a.txt": 3})
    ear = Ear(tmp_path)
    assert not ear.is_installed
    (tmp_path / "a.txt").write_bytes(b"ab")
    assert not ear.is_installed
    (tmp_path / "a.txt").write_bytes(b"abc")
    assert ear.is_installed


def test_a_broken_model_is_told_without_its_path(tmp_path: Path) -> None:
    with pytest.raises(EarError, match="^FileNotFoundError$") as raised:
        Ear(tmp_path / "Gaston").write_down([sound_of(1)])
    assert "Gaston" not in str(raised.value)


def test_an_error_from_the_model_never_leaves_the_writing_stuck(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class NoSuchFile(Exception):
        """ONNX Runtime : aucune de ses erreurs n'est une erreur courante de Python."""

    def load(directory: Path) -> None:
        raise NoSuchFile(directory)

    monkeypatch.setattr("shared.voice.ear._load", load)
    with pytest.raises(EarError, match="^NoSuchFile$"):
        Ear(tmp_path).write_down([sound_of(1)])


def test_pieces_are_written_at_the_same_time_and_kept_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    together = Barrier(2, timeout=5)

    class Model:
        def recognize(self, wave: Any, *, sample_rate: int) -> str:
            assert sample_rate == 16_000
            together.wait()
            return f" {len(wave)} "

    monkeypatch.setattr("shared.voice.ear._load", lambda directory: Model())
    ear = Ear(tmp_path)
    assert ear.write_down([]) == [] and ear.is_awake
    assert ear.write_down([bytes(8), bytes(4)]) == ["2", "1"]
    ear.rest()
    assert not ear.is_awake


# ─── Prise de notes ──────────────────────────────────────────────────────────


def test_notes_follow_the_lecture(qt_app: QApplication) -> None:
    del qt_app
    ear = FakeEar("Le capital", "s'accumule.", "")
    sound = FakeSound(70, duration_s=70)
    notes = NoteTaker(sound, ear)  # type: ignore[arg-type]
    notes.start()
    sound.end()
    _wait(lambda: notes.state is not NotesState.WRITING)
    assert notes.state is NotesState.DONE
    assert notes.text.startswith("Le capital s'accumule.")
    assert notes.share == pytest.approx(1) and notes.heard_s == 70


def test_what_was_heard_is_written_after_the_end(qt_app: QApplication) -> None:
    del qt_app
    sound = FakeSound(5)
    notes = NoteTaker(sound, FakeEar("La fin."))  # type: ignore[arg-type]
    notes.start()
    notes.finish()
    assert notes.is_finishing
    _wait(lambda: notes.state is NotesState.DONE)
    assert notes.text == "La fin."


@pytest.mark.parametrize("cause", ["sound", "ear"])
def test_a_failure_keeps_what_is_written(
    qt_app: QApplication, cause: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    del qt_app
    monkeypatch.setattr(sound_queue, "pieces_at_once", lambda: 1)
    ear = FakeEar("Le début.", EarError("x") if cause == "ear" else "La suite.")
    sound = FakeSound(30)
    notes = NoteTaker(sound, ear)  # type: ignore[arg-type]
    notes.start()
    sound.end(failed=cause == "sound")
    _wait(lambda: notes.state is not NotesState.WRITING)
    assert notes.state is NotesState.FAILED
    assert notes.text.startswith("Le début.")


def test_the_ear_is_not_woken_for_a_source_that_gives_nothing(qt_app: QApplication) -> None:
    """Sans micro, charger un gigaoctet ne servirait à rien."""
    del qt_app

    class NoSound(FakeSound):
        def start(self, queue: SoundQueue) -> None:
            queue.end(failed=True)

        def stop(self) -> None: ...

    ear = FakeEar()
    notes = NoteTaker(NoSound(0), ear)  # type: ignore[arg-type]
    notes.start()
    _wait(lambda: notes.state is not NotesState.WRITING)
    assert notes.state is NotesState.FAILED and notes.text == ""
    assert not ear.is_awake


def test_the_ear_gets_ready_while_the_first_words_come(qt_app: QApplication) -> None:
    del qt_app
    ear, sound = FakeEar(), FakeSound(0)
    notes = NoteTaker(sound, ear)  # type: ignore[arg-type]
    notes.start()
    _wait(lambda: ear.is_awake)
    assert ear.asked == []
    notes.cancel()
    wait_for_threads("note-taker")


def test_cancelled_notes_stop_changing(qt_app: QApplication) -> None:
    del qt_app
    ear = FakeEar("Un.", "Deux.")
    ear.gate = Event()
    sound = FakeSound(60)
    notes = NoteTaker(sound, ear)  # type: ignore[arg-type]
    notes.start()
    _wait(lambda: bool(ear.asked))
    notes.cancel()
    ear.gate.set()
    time.sleep(0.05)
    QApplication.processEvents()
    assert notes.text == "" and sound.is_stopped
    assert len(ear.asked) == 1


def test_a_paragraph_ends_with_a_sentence() -> None:
    long = "mot " * 120
    assert _continued("", "Un.") == "Un."
    assert _continued("Un.", "") == "Un."
    assert _continued("Un.", "Deux.") == "Un. Deux."
    assert _continued(f"{long}coupé", "ici.") == f"{long}coupé ici."
    assert _continued(f"{long}fini.", "Autre idée.") == f"{long}fini.\nAutre idée."


def test_a_pause_in_the_middle_of_a_sentence_adds_no_full_stop() -> None:
    assert _continued("Le capital augmente.", "tant que") == "Le capital augmente tant que"
    assert _continued("Le capital, c'est...", "une machine.") == "Le capital, c'est une machine."
    assert _continued("Et alors ?", "dit-il.") == "Et alors ? dit-il."


# ─── Fichier de l'élève ──────────────────────────────────────────────────────


def _wav(path: Path, seconds: int) -> Path:
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, 8000, 0, "NONE", ""))
        file.writeframes(struct.pack("<h", 8000) * 8000 * seconds)
    return path


def _can_decode() -> bool:
    try:
        from PySide6.QtMultimedia import QAudioDecoder
    except ImportError:
        return False
    return QAudioDecoder().isSupported()


def test_the_sound_of_a_file_is_read(qt_app: QApplication, tmp_path: Path) -> None:
    del qt_app
    if not _can_decode():
        pytest.skip("Qt ne sait pas lire de son sur cet ordinateur.")
    recording, queue = Recording(_wav(tmp_path / "cours.wav", 3)), SoundQueue()
    recording.start(queue)
    _wait(lambda: queue._is_ended)
    assert not queue.has_failed
    assert queue.received_s == pytest.approx(3, abs=0.2)
    assert recording.duration_s == pytest.approx(3, abs=0.2)


def test_a_file_without_sound_is_told(qt_app: QApplication, tmp_path: Path) -> None:
    del qt_app
    if not _can_decode():
        pytest.skip("Qt ne sait pas lire de son sur cet ordinateur.")
    path = tmp_path / "faux.mp4"
    path.write_bytes(b"pas une video")
    recording, queue = Recording(path), SoundQueue()
    recording.start(queue)
    _wait(lambda: queue._is_ended)
    assert queue.has_failed


def test_a_computer_that_cannot_be_heard_is_told(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sous Linux et macOS, le module de Windows ne peut même pas être chargé."""
    monkeypatch.setitem(
        __import__("sys").modules, "modules.tutor.windows_computer_sound", _BrokenSound()
    )
    queue = SoundQueue()
    ComputerSound().start(queue)
    assert queue.take(Event()) == []
    assert queue.has_failed


class _BrokenSound:
    __spec__ = None

    @staticmethod
    def listen(on_sound: object, stopped: object) -> None:
        raise OSError("sortie perdue")


@pytest.mark.parametrize(("system", "expected"), [("Windows", True), ("Linux", False)])
def test_only_windows_can_be_listened_to(
    monkeypatch: pytest.MonkeyPatch, system: str, expected: bool
) -> None:
    monkeypatch.setattr(computer_sound.platform, "system", lambda: system)
    assert computer_sound.can_listen_to_computer() is expected


# ─── Téléchargement de l'oreille ─────────────────────────────────────────────

_MODEL = {"config.json": b"{}", "model.bin": b"0123456789" * 50}


class _Site:
    """Site qui donne le modèle, et coupe quand le test le demande."""

    def __init__(self) -> None:
        self.files = dict(_MODEL)
        self.cut_after: int | None = None
        self.ranges: list[str] = []
        # Fermé : le site fait attendre ses réponses.
        self.is_open = Event()
        self.is_open.set()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert self.is_open.wait(5)
        content = self.files[request.url.path.rpartition("/")[2]]
        asked = request.headers.get("Range", "")
        self.ranges.append(asked)
        start = int(asked.removeprefix("bytes=").rstrip("-")) if asked else 0
        body = content[start:]
        if self.cut_after is not None and len(body) > self.cut_after:
            body = body[: self.cut_after]
        return httpx.Response(206 if start else 200, content=body)


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> _Site:
    made, client = _Site(), httpx.Client
    sizes = {name: len(content) for name, content in _MODEL.items()}
    prints = {name: hashlib.sha256(content).hexdigest() for name, content in _MODEL.items()}
    monkeypatch.setattr(ear_download, "EAR_FILES", sizes)
    monkeypatch.setattr("shared.voice.ear.EAR_FILES", sizes)
    monkeypatch.setattr(ear_download, "_TOTAL_BYTES", sum(sizes.values()))
    monkeypatch.setattr(ear_download, "_FINGERPRINTS", prints)
    monkeypatch.setattr(
        ear_download.httpx,
        "Client",
        lambda **options: client(transport=httpx.MockTransport(made), **options),
    )
    return made


def _downloaded(ear: Ear) -> EarDownload:
    download = EarDownload(ear)
    download.start()
    assert download.share == 0
    _wait(lambda: download.share is None)
    return download


def test_the_ear_is_downloaded_once(qt_app: QApplication, tmp_path: Path, site: _Site) -> None:
    del qt_app
    ear = Ear(tmp_path / "ear")
    assert not _downloaded(ear).has_failed
    assert ear.is_installed
    asked = len(site.ranges)
    assert not _downloaded(ear).has_failed
    assert len(site.ranges) == asked


def test_a_cut_download_resumes(qt_app: QApplication, tmp_path: Path, site: _Site) -> None:
    del qt_app
    ear = Ear(tmp_path / "ear")
    site.cut_after = 200
    assert _downloaded(ear).has_failed
    assert not ear.is_installed
    site.cut_after = None
    assert not _downloaded(ear).has_failed
    assert ear.is_installed
    assert site.ranges[-1] == "bytes=200-"


def test_a_download_that_ends_as_it_is_stopped_says_nothing(
    qt_app: QApplication, tmp_path: Path, site: _Site
) -> None:
    del qt_app, site
    download, told = EarDownload(Ear(tmp_path / "ear")), []
    download.start()
    download.changed.connect(lambda: told.append(True))
    wait_for_threads("ear-download")
    download.stop()
    QApplication.processEvents()
    assert told == [] and not download.has_failed


def test_two_downloads_never_write_the_same_file(
    qt_app: QApplication, tmp_path: Path, site: _Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le Tutor et Autonomous Actions le demandent ensemble : un seul télécharge, l'autre suit."""
    del qt_app
    monkeypatch.setattr(ear_download, "_LOOK_EVERY_S", 0.01)
    ear = Ear(tmp_path / "ear")
    first, second = EarDownload(ear), EarDownload(Ear(ear.directory))
    site.is_open.clear()
    first.start()
    _wait(lambda: ear.directory.is_dir())
    (ear.directory / "model.bin.part").write_bytes(_MODEL["model.bin"][:251])
    second.start()
    _wait(lambda: second.share == 0.5)
    site.is_open.set()
    _wait(lambda: first.share is None and second.share is None)
    assert not first.has_failed and not second.has_failed and ear.is_installed
    assert site.ranges == ["", "bytes=251-"]


def test_a_waiting_download_takes_over_from_a_stopped_one(
    qt_app: QApplication, tmp_path: Path, site: _Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Éteindre un module ne coupe pas ce que l'autre attend."""
    del qt_app
    monkeypatch.setattr(ear_download, "_LOOK_EVERY_S", 0.01)
    ear = Ear(tmp_path / "ear")
    first, second, third = (EarDownload(ear) for _ in range(3))
    site.is_open.clear()
    first.start()
    _wait(lambda: ear.directory.is_dir())
    second.start()
    third.start()
    third.stop()
    first.stop()
    site.is_open.set()
    _wait(lambda: second.share is None)
    assert not second.has_failed and ear.is_installed and third.share is None


def test_an_altered_model_is_refused(qt_app: QApplication, tmp_path: Path, site: _Site) -> None:
    del qt_app
    ear = Ear(tmp_path / "ear")
    site.files["model.bin"] = b"x" * len(_MODEL["model.bin"])
    assert _downloaded(ear).has_failed
    assert not ear.is_installed
    # Rien d'abîmé ne reste : la prochaine fois repart de zéro.
    assert not (tmp_path / "ear" / "model.bin.part").exists()


def test_the_real_model_is_the_one_that_was_checked() -> None:
    assert set(ear_download._FINGERPRINTS) == set(EAR_FILES)
    assert "/resolve/main/" not in ear_download._ADDRESS


# ─── Cours en préparation ────────────────────────────────────────────────────


class _Desk:
    """Un cours en préparation, une fausse oreille et de faux sons."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.ear = FakeEar(folder=folder)
        self.opened: list[FakeSound] = []
        self.read: list[str] = []
        self.dropped: list[Event] = []
        self.draft = self.reopen()

    def reopen(self) -> CourseDraft:
        self.draft = CourseDraft(
            self.folder,
            self.ear,  # type: ignore[arg-type]
            open_recording=lambda path: self._open(path.name),
            listen_to_computer=lambda: self._open(""),
            read_pdf=self._read,
        )
        return self.draft

    def _read(self, path: Path, is_dropped: Event) -> None:
        self.dropped.append(is_dropped)
        self.read.append(path.name)
        raise PdfError(PdfProblem.UNREADABLE)

    def _open(self, name: str) -> FakeSound:
        self.opened.append(FakeSound(12, name=name))
        return self.opened[-1]

    def file(self, name: str) -> Path:
        path = self.folder / name
        path.write_bytes(b"x")
        return path


@pytest.fixture
def desk(qt_app: QApplication, tmp_path: Path) -> Iterator[_Desk]:
    del qt_app
    made = _Desk(tmp_path)
    yield made
    made.draft.stop()
    wait_for_threads("note-taker", "pdf-ahead")


def test_each_file_goes_to_its_place(desk: _Desk) -> None:
    files = [desk.file(name) for name in ("Cours_1.pdf", "tableau.JPG", "amphi.mp4")]
    assert desk.draft.add_files(files) == ""
    assert [document.kind for document in desk.draft.documents] == [
        DocumentKind.PDF,
        DocumentKind.PHOTO,
        DocumentKind.RECORDING,
    ]
    assert desk.draft.documents[0].title == "Cours 1"
    # Le même fichier, choisi deux fois, ne compte qu'une fois.
    desk.draft.add_files(files)
    assert len(desk.draft.documents) == 3


def test_a_pdf_is_read_while_the_student_prepares_the_rest(desk: _Desk) -> None:
    desk.draft.add_files([desk.file("cours.pdf"), desk.file("tableau.jpg")])
    _wait(lambda: desk.read == ["cours.pdf"])
    # Illisible : dit à la création du cours, pas avant.
    assert desk.draft.documents[0].state is DocumentState.READY


def test_a_pdf_the_student_no_longer_wants_is_not_read_to_the_end(desk: _Desk) -> None:
    desk.draft.add_files([desk.file("piege.pdf")])
    _wait(lambda: len(desk.dropped) == 1)
    assert not desk.dropped[0].is_set()
    desk.draft.remove(desk.draft.documents[0])
    assert desk.dropped[0].is_set()
    # Un autre, et le Tutor s'éteint.
    desk.draft.add_files([desk.file("cours.pdf")])
    _wait(lambda: len(desk.dropped) == 2)
    assert not desk.dropped[1].is_set()
    desk.draft.stop()
    assert desk.dropped[1].is_set()
    # Un cours déjà dans le carnet : Iris ne finit pas de le lire.
    desk.draft.remove(desk.draft.documents[0])
    desk.draft.add_files([desk.file("connu.pdf")])
    _wait(lambda: len(desk.dropped) == 3)
    desk.draft.clear()
    assert desk.dropped[2].is_set()


def test_what_cannot_be_added_is_explained(desk: _Desk) -> None:
    draft = desk.draft
    draft.add_files([desk.file("un.pdf")])
    assert "Un cours n'a qu'un PDF" in draft.add_files([desk.file("deux.pdf")])
    photos = [desk.file(f"{number}.png") for number in range(7)]
    assert "6 photos par cours" in draft.add_files(photos)
    assert "ce genre de fichier" in draft.add_files([desk.file("notes.docx")])
    assert len(draft.documents) == 1 + 6


def test_recordings_are_written_one_after_the_other(desk: _Desk) -> None:
    desk.draft.add_files([desk.file("un.mp3"), desk.file("deux.mp3")])
    first, second = desk.draft.documents
    assert [sound.name for sound in desk.opened] == ["un.mp3"]
    assert second.state is DocumentState.WAITING
    desk.opened[0].end()
    _wait(lambda: len(desk.opened) == 2)
    assert first.state is DocumentState.READY and first.text
    desk.opened[1].end()
    _wait(lambda: not desk.draft.is_writing)
    # Un demi-gigaoctet de mémoire est rendu une fois tout écrit.
    _wait(lambda: not desk.ear.is_awake)


def test_a_recording_waits_for_the_ear(desk: _Desk) -> None:
    desk.ear.is_installed = False
    desk.draft.add_files([desk.file("un.mp3")])
    assert desk.opened == [] and desk.draft.is_writing
    desk.ear.is_installed = True
    desk.draft.download.changed.emit()
    assert len(desk.opened) == 1


def test_a_removed_recording_leaves_its_place(desk: _Desk) -> None:
    desk.draft.add_files([desk.file("un.mp3"), desk.file("deux.mp3")])
    desk.draft.remove(desk.draft.documents[0])
    assert desk.opened[0].is_stopped
    assert [sound.name for sound in desk.opened] == ["un.mp3", "deux.mp3"]
    # Le fichier de l'élève ne bouge pas.
    assert (desk.folder / "un.mp3").exists()


def test_listening_stops_only_when_asked(desk: _Desk) -> None:
    draft = desk.draft
    draft.listen("Solow")
    draft.listen("Une autre")
    assert [document.title for document in draft.documents] == ["Solow"]
    assert draft.listening is draft.documents[0]
    draft.stop_listening()
    assert draft.listening is None
    _wait(lambda: not draft.is_writing)
    assert draft.course_documents().spoken == (draft.documents[0].text,)
    assert draft.course_documents().title == "Solow"


def test_an_hour_of_listening_survives_a_restart(desk: _Desk) -> None:
    draft = desk.draft
    draft.text = "Mes notes"
    draft.add_files([desk.file("cours.pdf"), desk.file("amphi.mp3")])
    draft.listen("Solow")
    _wait(lambda: bool(draft.documents[2].text))
    heard = draft.documents[2].text
    draft.stop()
    assert all(sound.is_stopped for sound in desk.opened)

    found = desk.reopen()
    assert found.text == "Mes notes"
    assert [document.title for document in found.documents] == ["cours", "amphi", "Solow"]
    assert found.documents[2].text == heard and found.documents[2].state is DocumentState.READY
    # L'enregistrement reprend du début, et seulement quand l'élève revient à son cours.
    assert found.documents[1].state is DocumentState.WAITING
    before = len(desk.opened)
    found.resume()
    assert len(desk.opened) == before + 1


def test_a_stopped_draft_never_starts_again_on_its_own(desk: _Desk) -> None:
    desk.draft.add_files([desk.file("amphi.mp3")])
    desk.opened[0].end()
    # Tout est écrit, mais Qt ne l'a pas encore annoncé quand le Tutor s'éteint.
    wait_for_threads("note-taker")
    desk.draft.stop()
    QApplication.processEvents()
    assert len(desk.opened) == 1
    assert desk.draft.documents[0].state is DocumentState.WAITING


def test_a_file_deleted_in_between_is_forgotten(desk: _Desk) -> None:
    path = desk.file("cours.pdf")
    desk.draft.add_files([path])
    desk.draft.stop()
    path.unlink()
    assert desk.reopen().is_empty


@pytest.mark.parametrize("content", ["", "{", "[]", '{"documents": [{}], "text": ""}'])
def test_a_broken_file_starts_empty(desk: _Desk, content: str) -> None:
    (desk.folder / "tutor_draft.json").write_text(content, encoding="utf-8")
    assert desk.reopen().is_empty


def test_a_finished_course_leaves_nothing_behind(desk: _Desk) -> None:
    desk.draft.text = "Mes notes"
    desk.draft.add_files([desk.file("cours.pdf")])
    desk.draft._save()
    saved = desk.folder / "tutor_draft.json"
    assert json.loads(saved.read_text(encoding="utf-8"))["text"] == "Mes notes"
    desk.draft.clear()
    desk.draft._save()
    assert desk.draft.is_empty and not saved.exists()


def test_a_few_words_do_not_make_a_course(desk: _Desk) -> None:
    desk.draft.text = "Les obligations"
    assert desk.draft.is_too_short
    desk.draft.add_files([desk.file("cours.pdf")])
    assert not desk.draft.is_too_short


def test_the_suffixes_are_those_of_the_file_window() -> None:
    assert all(suffix.startswith(".") for suffix in course_draft.RECORDING_SUFFIXES)
    assert {".mp3", ".mp4", ".m4a", ".wmv"} <= course_draft.RECORDING_SUFFIXES
