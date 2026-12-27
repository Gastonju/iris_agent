"""« Ajoute ton cours » et le panneau d'écoute : ce que voit l'élève, du clic aux fiches."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEventLoop, QMimeData, QPoint, QPointF, QTimer, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, Qt
from PySide6.QtWidgets import QApplication, QLabel, QPlainTextEdit, QPushButton, QWidget

from modules.tutor import add_course_view
from modules.tutor.add_course_view import AddCourseView
from modules.tutor.ai_desk import AiDesk
from modules.tutor.course_draft import CourseDraft, DocumentState
from modules.tutor.course_reading import CourseReading
from modules.tutor.draft_document_row import clock_label
from modules.tutor.ear_download import EAR_SIZE_MB
from modules.tutor.notebook import Notebook
from modules.tutor.study_room import StudyRoom
from modules.tutor.teacher import Teacher
from modules.tutor.teacher_rules import SPOKEN_MARK
from shared.i18n.translator import DEFAULT_LANGUAGE, translator
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.side_panel.side_panel import SidePanel
from shared.ui_theme.theme import DEFAULT_THEME_NAME, theme_manager
from tests._pdf_files import sentence, write_pdf
from tests._tutor_scene import FakeAi, deck
from tests._tutor_sound import FakeEar, FakeSound, wait_for_threads

_WAIT_MS = 5000


class _Scene:
    """Fenêtre, panneau, fausse IA, fausse oreille et faux sons."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.ai = FakeAi(deck(), deck())
        self.ear = FakeEar()
        self.sounds: list[FakeSound] = []
        self.notebook = Notebook(folder / "tutor.db")
        consents = ConsentManager(SqliteConsentRepository(folder / "iris_memory.db"))
        consents.set_consent(ConsentFeature.CLOUD_TUTORING, granted=True)

        def desk() -> AiDesk:
            return AiDesk(consents, lambda language: Teacher(language, self.ai))

        self.draft = CourseDraft(
            folder,
            self.ear,  # type: ignore[arg-type]
            open_recording=lambda path: self._sound(path.name),
            listen_to_computer=lambda: self._sound("ordinateur"),
        )
        reading = CourseReading(self.notebook, desk(), lambda: False)
        self.room = StudyRoom(
            self.notebook, desk(), reading, self.draft, on_open_settings=lambda: None
        )
        self.window, self.panel = self.room.window, self.room.listening.window
        for window in (self.window, self.panel):
            window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.screen = QApplication.primaryScreen()

    def _sound(self, name: str) -> FakeSound:
        self.sounds.append(FakeSound(24, duration_s=24, name=name))
        return self.sounds[-1]

    def file(self, name: str) -> Path:
        path = self.folder / name
        path.write_bytes(b"x")
        return path


@pytest.fixture
def scene(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[_Scene]:
    del qt_app
    # Les mêmes boutons partout : la vraie écoute n'existe que sous Windows.
    monkeypatch.setattr(add_course_view, "can_listen_to_computer", lambda: True)
    made = _Scene(tmp_path)
    yield made
    made.room.stop()
    wait_for_threads("note-taker", "pdf-ahead")
    made.window.close()
    made.panel.hide()
    translator.set_language(DEFAULT_LANGUAGE)
    theme_manager.set_theme(DEFAULT_THEME_NAME)


def _texts(widget: QWidget) -> str:
    labels = [*widget.findChildren(QLabel), *widget.findChildren(QPushButton)]
    return "\n".join(
        label.text().replace("\u00a0", " ") for label in labels if label.isVisibleTo(widget)
    )


def _button(widget: QWidget, text: str) -> QPushButton:
    return next(
        button
        for button in widget.findChildren(QPushButton)
        if button.isVisibleTo(widget) and text in (button.text(), button.accessibleName())
    )


def _wait(is_done: Callable[[], bool]) -> None:
    loop = QEventLoop()
    timer = QTimer()
    timer.timeout.connect(lambda: loop.quit() if is_done() else None)
    timer.start(5)
    QTimer.singleShot(_WAIT_MS, loop.quit)
    loop.exec()
    timer.stop()
    assert is_done()


def _turn() -> None:
    """Laisse passer quelques tours de Qt."""
    loop = QEventLoop()
    QTimer.singleShot(30, loop.quit)
    loop.exec()


# ─── Ajouter un cours ────────────────────────────────────────────────────────


def test_a_video_file_becomes_cards_without_waiting_twice(scene: _Scene) -> None:
    """Un clic pendant l'écriture suffit : la suite se fait seule, fenêtre fermée."""
    scene.room.open(scene.screen)
    scene.draft.add_files([scene.file("Cours du 12 mars.mp4")])
    assert "Cours du 12 mars" in _texts(scene.window)
    _button(scene.window, "Créer mon cours").click()
    assert "ton cours se crée tout seul" in _texts(scene.window)
    assert scene.ai.texts == []
    scene.window.close()
    scene.sounds[0].end()
    _wait(lambda: len(scene.notebook.subjects()) == 1)
    assert SPOKEN_MARK in scene.ai.texts[0]
    # Rien ne reste à préparer, et la fenêtre s'ouvre sur les fiches.
    assert scene.draft.is_empty
    scene.room.open(scene.screen)
    assert "Que verse un coupon ?" in _texts(scene.window)


def test_a_pdf_and_a_recording_make_one_course(scene: _Scene) -> None:
    pdf = write_pdf(
        scene.folder / "Bonds.pdf",
        sentence("Le coupon verse des intérêts au prêteur, chaque année."),
        sentence("Unrelated page about unemployment and inflation."),
    )
    scene.room.open(scene.screen)
    scene.draft.add_files([pdf, scene.file("amphi.mp3")])
    scene.sounds[0].end()
    _wait(lambda: not scene.draft.is_writing)
    _button(scene.window, "Créer mon cours").click()
    _wait(lambda: len(scene.notebook.subjects()) == 1)
    studied = scene.notebook.last_course(scene.notebook.subjects()[0].id)
    assert studied is not None and studied.course.is_numbered
    assert SPOKEN_MARK in studied.course.pages[0] and SPOKEN_MARK not in studied.course.pages[1]


def test_the_student_can_change_their_mind(scene: _Scene) -> None:
    scene.room.open(scene.screen)
    scene.draft.add_files([scene.file("amphi.mp3")])
    _button(scene.window, "Créer mon cours").click()
    _button(scene.window, "Attendre, je veux encore ajouter").click()
    scene.sounds[0].end()
    _wait(lambda: not scene.draft.is_writing)
    _turn()
    assert scene.notebook.subjects() == () and not scene.draft.is_empty
    assert "Créer mon cours" in _texts(scene.window)


def test_the_course_waits_if_the_student_does_something_else(scene: _Scene) -> None:
    """Le créer à ce moment-là effacerait ce que l'élève a sous les yeux."""
    subject_id = scene.notebook.add_cards("Finance", [])
    scene.room.ask_for_course()
    scene.draft.add_files([scene.file("amphi.mp3")])
    scene.room.create_course()
    scene.room.choose_subject(subject_id)
    scene.sounds[0].end()
    _wait(lambda: not scene.draft.is_writing)
    _turn()
    assert scene.ai.texts == []
    scene.room.ask_for_course()
    _wait(lambda: len(scene.notebook.subjects()) == 2)


def test_typed_text_survives_everything(scene: _Scene) -> None:
    scene.room.open(scene.screen)
    field = next(f for f in scene.window.findChildren(QPlainTextEdit) if not f.isReadOnly())
    field.setPlainText("Mes notes")
    scene.draft.add_files([scene.file("tableau.png")])
    assert field.isVisibleTo(scene.window) and field.toPlainText() == "Mes notes"
    theme_manager.set_theme("dark")
    field = next(f for f in scene.window.findChildren(QPlainTextEdit) if not f.isReadOnly())
    assert field.toPlainText() == "Mes notes"
    scene.window.close()
    scene.room.open(scene.screen)
    assert "tableau" in _texts(scene.window)


def test_a_document_is_removed_with_its_cross(scene: _Scene) -> None:
    scene.room.open(scene.screen)
    scene.draft.add_files([scene.file("tableau.png"), scene.file("schéma.png")])
    _button(scene.window, "Retirer tableau").click()
    assert [document.title for document in scene.draft.documents] == ["schéma"]
    assert "tableau" not in _texts(scene.window)


def test_files_can_be_dropped_on_the_screen(scene: _Scene) -> None:
    scene.room.open(scene.screen)
    (view,) = scene.window.findChildren(AddCourseView)
    dragged = QMimeData()
    # Une image prise sur un site n'est pas un fichier de l'ordinateur.
    site = QUrl("https://exemple.fr/schema.png")
    dragged.setUrls([QUrl.fromLocalFile(str(scene.file("tableau.png"))), site])
    copy, left, keys = Qt.DropAction.CopyAction, Qt.MouseButton.LeftButton, Qt.KeyboardModifier
    enter = QDragEnterEvent(QPoint(9, 9), copy, dragged, left, keys.NoModifier)
    QApplication.sendEvent(view, enter)
    assert enter.isAccepted()
    drop = QDropEvent(QPointF(9, 9), copy, dragged, left, keys.NoModifier)
    QApplication.sendEvent(view, drop)
    assert [document.title for document in scene.draft.documents] == ["tableau"]


def test_dropped_text_is_not_a_file(scene: _Scene) -> None:
    scene.room.open(scene.screen)
    (view,) = scene.window.findChildren(AddCourseView)
    dragged = QMimeData()
    dragged.setText("un mot")
    copy, left, keys = Qt.DropAction.CopyAction, Qt.MouseButton.LeftButton, Qt.KeyboardModifier
    enter = QDragEnterEvent(QPoint(9, 9), copy, dragged, left, keys.NoModifier)
    enter.ignore()
    QApplication.sendEvent(view, enter)
    assert not enter.isAccepted()


def test_nothing_to_create_is_told(scene: _Scene) -> None:
    scene.room.open(scene.screen)
    _button(scene.window, "Créer mon cours").click()
    assert "Ajoute d'abord ton cours" in _texts(scene.window)
    scene.ear.is_installed = False
    scene.draft.add_files([scene.file("amphi.mp3")])
    _button(scene.window, "Créer mon cours").click()
    assert "Installe d'abord l'oreille d'Iris" in _texts(scene.window)
    assert not scene.draft.is_wanted


def test_a_file_that_disappeared_keeps_the_rest(scene: _Scene) -> None:
    scene.room.open(scene.screen)
    path = scene.file("tableau.png")
    scene.draft.add_files([path])
    path.unlink()
    _button(scene.window, "Créer mon cours").click()
    assert "déplacé ou supprimé" in _texts(scene.window)
    assert "tableau" in _texts(scene.window)


def test_the_ear_is_offered_only_when_needed(scene: _Scene) -> None:
    scene.ear.is_installed = False
    install = f"Installer ({EAR_SIZE_MB} Mo)"
    scene.room.open(scene.screen)
    scene.draft.add_files([scene.file("tableau.png")])
    assert install not in _texts(scene.window)
    scene.draft.add_files([scene.file("amphi.mp3")])
    assert install in _texts(scene.window)
    assert "Attend l'oreille d'Iris" in _texts(scene.window)


# ─── Écouter une vidéo ───────────────────────────────────────────────────────


def test_a_video_is_followed_then_becomes_a_course(scene: _Scene) -> None:
    scene.room.open(scene.screen)
    _button(scene.window, "Écouter une vidéo").click()
    # La fenêtre laisse la place à la vidéo.
    assert not scene.window.isVisible() and scene.panel.isVisible()
    field = scene.panel.findChild(QPlainTextEdit)
    assert field is not None
    _wait(lambda: "Le taux de coupon" in field.toPlainText())
    _button(scene.panel, "Terminer").click()
    assert not scene.panel.isVisible() and scene.window.isVisible()
    assert scene.sounds[0].is_stopped
    _button(scene.window, "Créer mon cours").click()
    _wait(lambda: len(scene.notebook.subjects()) == 1)


def test_the_video_waits_for_the_ear_with_its_title(scene: _Scene) -> None:
    scene.ear.is_installed = False
    scene.room.listen("Solow : le cours complet", scene.screen)
    assert "Iris a besoin de son oreille" in _texts(scene.window)
    assert scene.sounds == []
    scene.ear.is_installed = True
    scene.draft.download.changed.emit()
    # L'écoute ne part jamais seule.
    assert "L'oreille d'Iris est prête" in _texts(scene.window) and scene.sounds == []
    _button(scene.window, "Commencer à écouter").click()
    assert scene.panel.isVisible()
    assert scene.draft.documents[0].title == "Solow : le cours complet"


def test_closing_the_panel_stops_the_listening(scene: _Scene) -> None:
    """Iris n'écoute jamais sans que ça se voie."""
    scene.room.listen("Solow", scene.screen)
    scene.panel.dismiss()
    _wait(lambda: scene.draft.listening is None)
    _wait(lambda: scene.draft.documents[0].state is DocumentState.READY)
    assert scene.draft.documents[0].text and not scene.panel.isVisible()


def test_another_panel_does_not_stop_the_listening(scene: _Scene) -> None:
    other = SidePanel("Article Reader")
    other.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    other.set_content(QLabel("Résumé"))
    scene.room.listen("Solow", scene.screen)
    other.open_on(scene.screen)
    _turn()
    assert not scene.panel.isVisible() and scene.draft.listening is not None
    other.dismiss()
    _wait(scene.panel.isVisible)
    assert scene.draft.listening is not None
    other.deleteLater()


def test_the_text_can_be_hidden(scene: _Scene) -> None:
    scene.room.listen("Solow", scene.screen)
    height = scene.panel.height()
    _button(scene.panel, "Cacher le texte").click()
    assert scene.panel.height() < height
    _button(scene.panel, "Voir le texte").click()
    assert scene.panel.height() == height


def test_turning_the_tutor_off_stops_everything(scene: _Scene) -> None:
    scene.room.listen("Solow", scene.screen)
    scene.room.stop()
    assert scene.sounds[0].is_stopped and scene.draft.listening is None
    _wait(lambda: not scene.panel.isVisible())


@pytest.mark.parametrize(("seconds", "expected"), [(0, "0:00"), (65.9, "1:05"), (3845, "1:04:05")])
def test_the_clock(seconds: float, expected: str) -> None:
    assert clock_label(seconds) == expected
