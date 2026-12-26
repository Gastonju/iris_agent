"""Tests du parcours dans la fenêtre : plan, leçon, quiz, fiches par thème."""

from __future__ import annotations

import wave
from collections.abc import Iterator
from functools import partial
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from modules.tutor import flash_card, podcast_view, revision_view
from modules.tutor import podcast as podcast_module
from modules.tutor.ai_desk import AiDesk
from modules.tutor.course import Course, CoursePart
from modules.tutor.course_draft import CourseDraft
from modules.tutor.course_reading import CourseReading
from modules.tutor.lesson import StudyMode
from modules.tutor.notebook import Notebook
from modules.tutor.outline import Idea, Theme
from modules.tutor.quiz import MAX_TRIES
from modules.tutor.study_room import StudyRoom
from modules.tutor.teacher import Teacher
from shared.ask_ai import AiError, AiProblem
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.voice.listening import Listening
from tests._tutor_scene import (
    FakeAi,
    FakeVoice,
    explanation,
    lesson,
    podcast,
    quiz,
    quiz_check,
    quiz_question,
)
from tests._writing_coach_scene import wait_for

_SUBJECT = "Obligations"
_COURSE = Course(
    "bonds.pdf|1", "Les obligations", ("Le coupon.", "Le nominal.", "Le prix."), is_numbered=True
)
_THEMES = (
    Theme(
        "Bases",
        "Expliquer un coupon.",
        (Idea("Coupon", "Les intérêts.", page=1), Idea("Nominal", "La somme prêtée.", page=2)),
    ),
    Theme("Prix", "Calculer un prix.", (Idea("Actualiser", "Ramener à aujourd'hui.", page=3),)),
)
_RIGHT, _WRONG = "À celui qui prête 1", "Au vendeur 1"


class _Speakers:
    """Haut-parleurs qui n'ont encore rien joué."""

    is_working = True
    waiting = 0

    def open(self) -> bool:
        return True

    def write(self, sound: bytes) -> int:
        self.waiting += len(sound)
        return len(sound)

    def close(self) -> None:
        self.waiting = 0


class _Scene:
    """La fenêtre d'un élève dont Iris a lu le cours, et une fausse IA."""

    def __init__(self, folder: Path, qt_app: QApplication) -> None:
        self.ai = FakeAi()
        self.notebook = Notebook(folder / "tutor.db")
        self._qt_app = qt_app
        consents = ConsentManager(SqliteConsentRepository(folder / "iris_memory.db"))
        consents.set_consent(ConsentFeature.CLOUD_TUTORING, granted=True)

        def desk() -> AiDesk:
            return AiDesk(consents, lambda language: Teacher(language, self.ai))

        reading = CourseReading(self.notebook, desk(), lambda: False)
        self.room = StudyRoom(
            self.notebook,
            desk(),
            reading,
            CourseDraft(self.notebook.directory),
            on_open_settings=lambda: None,
        )
        self.window = self.room.window
        self.window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.subject_id = self.notebook.add_course(_SUBJECT, _COURSE, [])

    def is_read(self) -> None:
        """Iris a lu tout le cours."""
        studied = self.notebook.last_course(self.subject_id)
        assert studied is not None
        self.notebook.add_reading(studied.id, _COURSE, CoursePart(1, 3, ""), _THEMES)

    def texts(self) -> list[str]:
        return [
            label.text().replace("\u00a0", " ")
            for label in self.window.findChildren(QLabel)
            if label.text() and label.isVisibleTo(self.window)
        ]

    def names(self) -> list[str]:
        """Noms des boutons, tels qu'ils seraient lus à voix haute."""
        return [b.accessibleName() or b.text() for b in self.buttons()]

    def click(self, name: str) -> None:
        next(b for b in self.buttons() if name in (b.text(), b.accessibleName())).click()

    def wait(self, text: str) -> None:
        wait_for(self._qt_app, lambda: any(text in one for one in [*self.texts(), *self.names()]))

    def is_in_sight(self, name: str) -> bool:
        """Le bouton se voit sans faire défiler la page."""
        button = next(b for b in self.buttons() if name in (b.text(), b.accessibleName()))
        return not button.visibleRegion().isEmpty()

    def buttons(self) -> list[QPushButton]:
        window: QWidget = self.window
        return [b for b in window.findChildren(QPushButton) if b.isVisibleTo(window)]


@pytest.fixture
def scene(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[_Scene]:
    monkeypatch.setattr(flash_card, "animations_enabled", lambda: False)
    monkeypatch.setattr(revision_view, "_NEXT_CARD_MS", 0)
    made = _Scene(tmp_path, qt_app)
    yield made
    made.window.close()


def test_the_window_opens_on_the_plan_once_the_course_is_read(scene: _Scene) -> None:
    scene.room.open()
    assert "Pas encore de fiche" in scene.texts()
    scene.is_read()
    scene.room.open()
    assert {"À faire maintenant", "Apprends un nouveau thème : Bases"} <= set(scene.texts())
    assert "3 idées à savoir  ·  3 à découvrir" in scene.texts()
    # Ouvrir le plan ne demande rien à l'IA.
    assert scene.ai.texts == []


def test_the_plan_of_an_unread_course_offers_to_read_it(scene: _Scene) -> None:
    scene.room.open()
    scene.click("Mon plan")
    assert "Lire mon cours" in scene.names()
    # Un quiz non plus ne peut rien demander avant.
    scene.click("S'entraîner")
    scene.click("Quiz")
    assert "Lire mon cours" in scene.names()
    assert scene.ai.texts == []


def test_a_theme_is_learned_from_the_lesson_to_the_cards(scene: _Scene) -> None:
    scene.is_read()
    scene.room.open()
    scene.ai.answers = [
        lesson(1, 2),
        quiz(quiz_question(1), quiz_question(2)),
        quiz_check("A", "A"),
    ]
    scene.click("Commencer")
    scene.wait("Un prêt, et ce qu'il rapporte.")
    # L'explication, puis ce qu'il faut savoir par cœur, tel que le cours le dit.
    shown = scene.texts()
    assert shown.index("Voici pourquoi, numéro 1.") < shown.index("Les intérêts.")
    assert "[Page 1]" in scene.ai.texts[0] and "[Page 3]" not in scene.ai.texts[0]

    scene.click("Teste-moi sur ce thème")
    scene.wait(_RIGHT)
    scene.click(_WRONG)
    assert {"Pas tout à fait", "Tu confonds le prêteur et le vendeur."} <= set(scene.texts())
    scene.click("Question suivante")
    scene.click("À celui qui prête 2")
    assert "Bravo, c'est juste" in scene.texts()
    scene.click("Question suivante")
    # La question ratée revient, avec sa réponse à retrouver.
    scene.click(_RIGHT)
    scene.click("Question suivante")
    assert "Compris du premier coup : 1 sur 2" in scene.texts()
    assert "Les intérêts." in scene.texts()

    scene.click("Voir la suite de mon plan")
    assert "Revois tes 2 fiches du jour" in scene.texts()
    assert "À revoir : Coupon" in scene.texts()
    assert scene.notebook.mistakes(scene.subject_id) == {
        "coupon": "Tu confonds le prêteur et le vendeur."
    }


def test_the_plan_comes_back_to_the_mistakes(scene: _Scene) -> None:
    scene.is_read()
    scene.notebook.record_answer(
        _SUBJECT, "Actualiser", is_right=False, weak_point="Tu additionnes sans actualiser."
    )
    scene.room.open()
    assert "Corrige tes erreurs : Prix" in scene.texts()
    assert "•  Actualiser : Tu additionnes sans actualiser." in scene.texts()
    scene.ai.answers = [quiz(quiz_question(1)), quiz_check("A")]
    scene.click("Commencer")
    scene.wait(_RIGHT)
    assert "Tu additionnes sans actualiser." in scene.ai.texts[0]
    assert "Coupon" not in scene.ai.texts[0]


def test_a_lesson_is_only_asked_once(scene: _Scene) -> None:
    scene.is_read()
    scene.room.open()
    scene.ai.answers = [lesson(1)]
    scene.click("Comprendre : Prix")
    scene.wait("Voici pourquoi, numéro 1.")
    scene.click("‹  Tous les thèmes")
    assert {"Bases", "Prix"} <= set(scene.names())
    scene.click("Prix")
    assert "Voici pourquoi, numéro 1." in scene.texts()
    assert len(scene.ai.texts) == 1


def test_an_explanation_in_the_middle_of_a_quiz_does_not_lose_it(scene: _Scene) -> None:
    scene.is_read()
    scene.room.open()
    scene.ai.answers = [
        quiz(quiz_question(1), quiz_question(2)),
        quiz_check("A", "A"),
        explanation("Le prêteur attend."),
    ]
    scene.click("Quiz : Bases")
    scene.wait(_RIGHT)
    scene.click(_WRONG)
    scene.click("Je n'ai pas compris, explique-moi")
    scene.wait("Le prêteur attend.")
    assert f"Ma réponse : {_WRONG}\nBonne réponse : {_RIGHT}" in scene.ai.texts[2]
    scene.click("Reprendre le quiz")
    assert "Pas tout à fait" in scene.texts()
    scene.click("Question suivante")
    assert "À celui qui prête 2" in scene.names()
    # Un autre cours : ce quiz n'a plus de sens.
    other = Course("rates.pdf|1", "Les taux", ("Le taux monte.",))
    scene.room.choose_subject(scene.notebook.add_course("Taux", other, []))
    scene.room.choose_mode(StudyMode.EXPLAIN)
    assert "Reprendre le quiz" not in scene.names()


def test_an_idea_always_missed_is_explained_at_the_end(scene: _Scene) -> None:
    scene.is_read()
    scene.room.open()
    scene.ai.answers = [quiz(quiz_question(1)), quiz_check("A")] * 2
    scene.click("Quiz : Prix")
    scene.wait(_RIGHT)
    for _ in range(MAX_TRIES):
        scene.click(_WRONG)
        scene.click("Question suivante")
    assert {"Compris du premier coup : 0 sur 1", "Ramener à aujourd'hui."} <= set(scene.texts())
    # Une seule faute est notée : les suivantes portent sur la même question.
    [notion] = scene.notebook.notions(scene.subject_id)
    assert notion.mastery == pytest.approx(0.35 * 0.6)
    scene.click("Encore des questions")
    scene.wait(_RIGHT)
    assert len(scene.ai.texts) == 4


def test_a_pause_does_not_write_the_quiz_again(scene: _Scene) -> None:
    scene.is_read()
    scene.room.open()
    pause = AiError(AiProblem.LIMIT_REACHED, retry_after_s=0.1)
    scene.ai.answers = [quiz(quiz_question(1)), pause, quiz_check("A")]
    scene.click("Quiz : Prix")
    scene.wait(_RIGHT)
    assert ["Écris un quiz" in rules for rules in scene.ai.rules] == [True, False, False]


def test_the_next_button_is_never_out_of_sight(scene: _Scene, qt_app: QApplication) -> None:
    scene.is_read()
    scene.room.open()
    question = quiz_question(1) | {"question": "Pourquoi le prix baisse-t-il, " * 30 + "ici ?"}
    scene.ai.answers = [quiz(question, quiz_question(1)), quiz_check("A", "A")]
    scene.click("Quiz : Prix")
    scene.wait(_RIGHT)
    scene.click(_WRONG)
    for label in ("Question suivante", _RIGHT):
        wait_for(qt_app, partial(scene.is_in_sight, label))
        scene.click(label)


def test_a_small_screen_keeps_the_room_for_the_work(scene: _Scene, qt_app: QApplication) -> None:
    scene.is_read()
    scene.room.open()
    scene.room.choose_mode(StudyMode.CARDS)
    window = scene.room.window
    for width, is_shown in ((1024, False), (1536, True)):
        window.resize(width, 700)
        qt_app.processEvents()
        side = window.findChild(QWidget, "tutorWeakPoints")
        assert side is not None and side.isVisible() is is_shown


def test_a_quiz_without_a_sure_question_can_be_written_again(scene: _Scene) -> None:
    scene.is_read()
    scene.room.open()
    scene.ai.answers = [quiz(quiz_question(1)), quiz_check("AB")]
    scene.click("Quiz : Prix")
    scene.wait("Réessayer")
    scene.ai.answers = [quiz(quiz_question(1)), quiz_check("A")]
    scene.click("Réessayer")
    scene.wait(_RIGHT)


def test_the_cards_say_their_theme_and_follow_the_course(scene: _Scene) -> None:
    scene.is_read()
    scene.room.open()
    scene.click("Fiches : Prix")
    assert "Question 1 sur 1 · Prix" in scene.texts()
    scene.click("Mon plan")
    scene.click("Fiches : Bases")
    assert "Question 1 sur 2 · Bases" in scene.texts()
    # Toutes les fiches du jour : dans l'ordre du cours, et non celui de leur création.
    scene.click("Réviser")
    assert "Question 1 sur 3 · Bases" in scene.texts()
    for _ in range(3):
        scene.click("Voir la réponse")
        scene.click("Je savais")
        scene.wait("Voir la")
    scene.click("Voir la suite de mon plan")
    assert "À faire maintenant" in scene.texts()


def test_a_practice_is_longer_when_there_are_mistakes(scene: _Scene) -> None:
    scene.is_read()
    for notion in ("Coupon", "Actualiser", "Nominal"):
        scene.notebook.record_answer(_SUBJECT, notion, is_right=False, weak_point=f"Non, {notion}")
    scene.notebook.record_answer(_SUBJECT, "Nominal", is_right=True)
    scene.room.open()
    scene.ai.answers = [
        {"is_right": True, "feedback": "", "questions": ["Et le coupon ?"], "notion": "Coupon"}
    ]
    scene.room.choose_mode(StudyMode.ORAL)
    scene.wait("Et le coupon ?")
    # Cinq questions, plus une par erreur qui n'est pas corrigée.
    assert "Question 1 sur 7" in scene.texts()
    assert "Coupon : Non, Coupon\nActualiser : Non, Actualiser" in scene.ai.texts[0]
    assert "Non, Nominal" not in scene.ai.texts[0]


def test_a_course_known_by_heart_ends_with_an_oral(scene: _Scene) -> None:
    scene.is_read()
    scene.room.open()
    for title in ("Bases", "Prix"):
        scene.click(f"Fiches : {title}")
        scene.click("Mon plan")
    for card in scene.notebook.all_cards(scene.subject_id):
        for _ in range(2):
            [again] = [c for c in scene.notebook.all_cards(scene.subject_id) if c.id == card.id]
            _make_due(scene.notebook, again.id)
            [due] = [c for c in scene.notebook.due_cards(scene.subject_id) if c.id == card.id]
            scene.notebook.grade(due, is_known=True)
    scene.click("Mon plan")
    assert "Passe un oral blanc" in scene.texts()
    assert "3 idées à savoir  ·  3 sues par cœur" in scene.texts()


def _make_due(notebook: Notebook, card_id: int) -> None:
    with notebook._open() as connection:
        connection.execute("UPDATE cards SET due_on = '2000-01-01' WHERE id = ?", (card_id,))


@pytest.fixture
def voices(monkeypatch: pytest.MonkeyPatch) -> type[FakeVoice]:
    """Voix du podcast, installées et muettes."""

    class Voices(FakeVoice):
        pass

    monkeypatch.setattr(podcast_module, "Voice", Voices)
    return Voices


def _ready(scene: _Scene, qt_app: QApplication) -> Listening:
    """Écoute de l'épisode affiché, une fois toutes ses répliques prêtes."""
    heard = scene.room._heard
    assert heard is not None
    wait_for(qt_app, lambda: heard[1].is_complete)
    return heard[1]


def test_an_episode_is_read_while_it_is_heard(
    scene: _Scene, voices: type[FakeVoice], qt_app: QApplication
) -> None:
    del voices
    scene.is_read()
    scene.room.open()
    scene.click("Comprendre")
    scene.click("Podcast")
    # Rien n'est demandé à l'IA avant que l'élève ait choisi.
    assert {"1. Bases", "2. Prix"} <= set(scene.names())
    assert scene.ai.texts == []
    scene.ai.answers = [podcast(1, 2)]
    scene.click("1. Bases")
    scene.wait("Tu loues ton vélo à un voisin.")
    # L'élève cherche la réponse avant de la voir.
    assert "Que paie l'idée 1 ?" in scene.texts()
    assert "L'attente, numéro 1." not in scene.texts()
    scene.click("Voir la réponse")
    assert "L'attente, numéro 1." in scene.texts()
    assert "L'attente, numéro 2." not in scene.texts()
    listening = _ready(scene, qt_app)
    assert "Enregistrer" in scene.names()
    listening.seek(1)
    assert "L'attente, numéro 2." in scene.texts()
    wait_for(qt_app, lambda: scene.is_in_sight("Teste-moi sur ce thème"))


def test_an_episode_is_only_written_once(scene: _Scene, voices: type[FakeVoice]) -> None:
    del voices
    scene.is_read()
    scene.room.open()
    scene.ai.answers = [podcast(1, 2), podcast(1)]
    scene.click("Podcast : Bases")
    scene.wait("Teste-moi sur ce thème")
    first = scene.room._heard
    scene.click("‹  Tous les épisodes")
    scene.click("1. Bases")
    # Il reprend là où l'élève l'avait laissé.
    assert scene.room._heard == first
    scene.click("Épisode suivant")
    scene.wait("Teste-moi sur ce thème")
    assert "Prix" in scene.texts()
    assert "Épisode suivant" not in scene.names()
    assert len(scene.ai.texts) == 2
    scene.ai.answers = [quiz(quiz_question(1)), quiz_check("A")]
    scene.click("Teste-moi sur ce thème")
    scene.wait("À qui sert l'idée numéro 1, et pourquoi ?")


def test_nothing_is_written_without_the_voices(scene: _Scene, voices: type[FakeVoice]) -> None:
    voices.is_installed = False
    scene.is_read()
    scene.room.open()
    scene.click("Podcast : Bases")
    assert "Les voix du podcast ne sont pas installées sur cet ordinateur." in scene.texts()
    assert "1. Bases" not in scene.names()
    assert scene.ai.texts == []


def test_a_podcast_needs_a_course_read_by_iris(scene: _Scene, voices: type[FakeVoice]) -> None:
    del voices
    scene.room.open()
    scene.click("Comprendre")
    scene.click("Podcast")
    assert "Lire mon cours" in scene.names()


def test_the_podcast_goes_quiet_when_the_student_leaves(
    scene: _Scene,
    voices: type[FakeVoice],
    qt_app: QApplication,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del voices
    scene.is_read()
    scene.room.open()
    scene.ai.answers = [podcast(1, 2)]
    scene.click("Podcast : Bases")
    scene.wait("Teste-moi sur ce thème")
    listening = _ready(scene, qt_app)
    monkeypatch.setattr(listening, "_output", _Speakers())
    listening.toggle()
    assert listening.is_playing
    scene.click("Carte mentale")
    assert not listening.is_playing
    scene.room._tell(_THEMES[0])
    listening.toggle()
    scene.window.close()
    assert not listening.is_playing
    # Éteindre le Tutor oublie le son. L'épisode affiché n'a plus rien à commander.
    scene.room.stop()
    assert scene.room._heard is None
    assert "1. Bases" in scene.names()


def test_an_episode_can_be_taken_away(
    scene: _Scene,
    voices: type[FakeVoice],
    qt_app: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del voices
    proposed: list[str] = []
    chosen = [str(tmp_path / "absent" / "a.wav"), "", str(tmp_path / "a.wav")]

    def choose(_parent: QWidget, _title: str, name: str, _kinds: str) -> tuple[str, str]:
        proposed.append(name)
        return chosen.pop(0), ""

    monkeypatch.setattr(podcast_view.QFileDialog, "getSaveFileName", choose)
    scene.is_read()
    scene.room.open()
    scene.ai.answers = [podcast(1, 2)]
    scene.click("Podcast : Bases")
    scene.wait("Teste-moi sur ce thème")
    listening = _ready(scene, qt_app)
    scene.click("Enregistrer")
    assert "Impossible d'enregistrer ici. Choisis un autre dossier." in scene.texts()
    scene.click("Enregistrer")
    assert not list(tmp_path.glob("*.wav"))
    scene.click("Enregistrer")
    assert any(text.startswith("Épisode enregistré.") for text in scene.texts())
    with wave.open(str(tmp_path / "a.wav"), "rb") as file:
        assert file.readframes(file.getnframes()) == listening.sound
    assert Path(proposed[0]).name == "Bases.wav"


def test_a_file_name_has_no_forbidden_sign(qt_app: QApplication) -> None:
    del qt_app
    assert podcast_view.file_name("Solow : base (1/2) ?") == "Solow - base (1-2).wav"
