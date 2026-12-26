"""Tests du plan d'un cours : sa lecture partie par partie, la carte mentale et le guide."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from modules.tutor.ai_desk import AiDesk
from modules.tutor.course import Course, CoursePart
from modules.tutor.course_draft import CourseDraft
from modules.tutor.course_reading import (
    PARTS_PER_READING,
    READING_PAUSES,
    CourseReading,
    ReadingState,
)
from modules.tutor.lesson import StudyMode
from modules.tutor.mind_map import MapChoices, MindMap
from modules.tutor.notebook import Notebook
from modules.tutor.outline import (
    Idea,
    IdeaKind,
    Outline,
    Theme,
    merged,
    themes_from_json,
    themes_to_json,
)
from modules.tutor.outline_view import OutlineActions, OutlineView
from modules.tutor.study_guide import StudyGuide
from modules.tutor.study_room import StudyRoom
from modules.tutor.teacher import Teacher
from shared.ask_ai import AiError, AiProblem
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from tests._tutor_scene import FakeAi, explanation, idea, outline
from tests._writing_coach_scene import wait_for

_SUBJECT = "Obligations"
# Une page remplit presque une partie : chacune est lue à part.
_PAGE = "Le coupon rémunère le prêteur chaque année. " * 150
_COURSE = Course("bonds.pdf|1", "Les obligations", (_PAGE, _PAGE, _PAGE), is_numbered=True)

_COUPON = Idea("Coupon", "Les intérêts.", question="Que verse un coupon ?", page=1)
_PRICE = Idea("Prix", "Il baisse.", IdeaKind.RESULT, "P = C/r ; C : coupon", "Et si r monte ?")
_THEMES = (Theme("Bases", "Expliquer un coupon.", (_COUPON,)), Theme("Prix", "", (_PRICE,)))


# ─── Plan ─────────────────────────────────────────────────────────────────────


def test_a_theme_found_twice_is_only_one_branch() -> None:
    later = Theme("bases", "Autre but.", (Idea("Nominal", "La somme prêtée."), _COUPON))
    [bases, price] = merged([_THEMES, [later]])
    assert (bases.title, bases.goal) == ("Bases", "Expliquer un coupon.")
    # « Coupon » était déjà là : une idée n'apparaît qu'une fois.
    assert [one.title for one in bases.ideas] == ["Coupon", "Nominal"]
    assert price == _THEMES[1]


def test_a_theme_said_in_another_order_is_the_same_branch() -> None:
    first = Theme("Institutions inclusives vs extractives", "", (_COUPON,))
    again = Theme("Institutions extractives vs inclusives", "", (_PRICE,))
    [only] = merged([[first], [again]])
    assert (only.title, only.ideas) == (first.title, (_COUPON, _PRICE))


def test_two_short_themes_stay_apart() -> None:
    themes = (Theme("Test z", "", (_COUPON,)), Theme("Test t", "", (_PRICE,)))
    assert merged([themes]) == themes


def test_a_theme_without_a_new_idea_is_not_shown() -> None:
    assert merged([_THEMES, [Theme("Rappels", "", (_COUPON,))]]) == _THEMES


def test_the_plan_is_written_and_read_back() -> None:
    assert themes_from_json(themes_to_json(_THEMES)) == _THEMES


# ─── Carnet ───────────────────────────────────────────────────────────────────


@pytest.fixture
def notebook(tmp_path: Path) -> Notebook:
    return Notebook(tmp_path / "tutor.db")


def _add_course(notebook: Notebook, course: Course = _COURSE) -> int:
    studied = notebook.last_course(notebook.add_course(_SUBJECT, course, []))
    assert studied is not None
    return studied.id


def test_each_part_that_is_read_is_kept(notebook: Notebook) -> None:
    course_id = _add_course(notebook)
    assert notebook.outline(course_id) == Outline()
    notebook.add_reading(course_id, _COURSE, CoursePart(1, 1, ""), _THEMES[:1])
    notebook.add_reading(course_id, _COURSE, CoursePart(2, 3, ""), _THEMES[1:])
    assert notebook.outline(course_id) == Outline(_THEMES, 3)


def test_a_removed_course_is_not_read_back_to_life(notebook: Notebook) -> None:
    course_id = _add_course(notebook)
    notebook.add_reading(course_id, _COURSE, CoursePart(1, 1, ""), _THEMES)
    notebook.forget_subject(notebook.subjects()[0].id)
    assert notebook.outline(course_id) == Outline()
    notebook.add_reading(course_id, _COURSE, CoursePart(2, 2, ""), _THEMES)
    assert notebook.outline(course_id) == Outline()


def test_the_chosen_course_becomes_the_studied_one(notebook: Notebook) -> None:
    _add_course(notebook)
    other = Course("rates.pdf|1", "Les taux", ("Le taux monte.",))
    subject_id = notebook.add_course(_SUBJECT, other, [])
    assert notebook.course_titles(subject_id) == {_COURSE.key: _COURSE.title, other.key: "Les taux"}
    notebook.choose_course(_COURSE.key)
    studied = notebook.last_course(subject_id)
    assert studied is not None and studied.course.key == _COURSE.key


# ─── Lecture ──────────────────────────────────────────────────────────────────


class _Scene:
    """Lecture d'un cours par une fausse IA."""

    def __init__(self, folder: Path, notebook: Notebook, *, ai_allowed: bool = True) -> None:
        self.ai = FakeAi()
        self.notebook = notebook
        self.is_student_waiting = False
        self.consents = ConsentManager(SqliteConsentRepository(folder / "iris_memory.db"))
        self.consents.set_consent(ConsentFeature.CLOUD_TUTORING, granted=ai_allowed)
        self.reading = CourseReading(
            notebook, self.desk(max_pauses=READING_PAUSES), lambda: self.is_student_waiting
        )

    def desk(self, max_pauses: int = 0) -> AiDesk:
        return AiDesk(
            self.consents, lambda language: Teacher(language, self.ai), max_pauses=max_pauses
        )

    def state(self, course_id: int, course: Course = _COURSE) -> ReadingState:
        return self.reading.state(course_id, course)

    def read(self, qt_app: QApplication, course_id: int) -> None:
        """Lit jusqu'à la prochaine pause."""
        self.reading.start(course_id)
        wait_for(qt_app, lambda: not self.reading._is_running)


@pytest.fixture
def scene(qt_app: QApplication, tmp_path: Path, notebook: Notebook) -> Iterator[_Scene]:
    del qt_app
    made = _Scene(tmp_path, notebook)
    yield made
    made.reading.stop()


def _plan(name: str, page: int) -> dict[str, object]:
    return outline(**{f"Thème {name}": [idea(f"Idée {name}", page=page)]})


def test_a_course_is_read_part_by_part(qt_app: QApplication, scene: _Scene) -> None:
    course_id = _add_course(scene.notebook)
    assert scene.state(course_id) == ReadingState(progress=0, minutes_left=3)
    scene.ai.answers = [_plan("A", 1), _plan("B", 2), _plan("C", 3)]
    steps: list[tuple[int, bool]] = []
    scene.reading.changed.connect(
        lambda: steps.append(
            (scene.state(course_id).minutes_left, scene.state(course_id).is_running)
        )
    )
    scene.read(qt_app, course_id)
    themes = scene.notebook.outline(course_id).themes
    assert [theme.title for theme in themes] == ["Thème A", "Thème B", "Thème C"]
    assert [one.page for theme in themes for one in theme.ideas] == [1, 2, 3]
    assert scene.state(course_id) == ReadingState(progress=1, minutes_left=0)
    assert steps[0] == (3, True) and steps[-1] == (0, False)
    # Chaque partie connaît les thèmes déjà ouverts, et ne renvoie pas les pages déjà lues.
    assert "Thème A" in scene.ai.texts[1] and "[Page 1]" not in scene.ai.texts[1]


def test_a_reading_that_failed_resumes_where_it_stopped(
    qt_app: QApplication, scene: _Scene
) -> None:
    course_id = _add_course(scene.notebook)
    scene.ai.answers = [_plan("A", 1), AiError(AiProblem.LIMIT_REACHED)]
    scene.read(qt_app, course_id)
    stopped = scene.state(course_id)
    assert (stopped.problem, stopped.minutes_left) == (AiProblem.LIMIT_REACHED, 2)
    scene.ai.answers = [_plan("B", 2), _plan("C", 3)]
    scene.read(qt_app, course_id)
    assert scene.state(course_id).problem is None
    assert len(scene.notebook.outline(course_id).themes) == 3
    assert len(scene.ai.texts) == 4


def test_the_reading_waits_as_often_as_the_ai_asks(qt_app: QApplication, scene: _Scene) -> None:
    course_id = _add_course(scene.notebook)
    busy = [AiError(AiProblem.LIMIT_REACHED, retry_after_s=0.01) for _ in range(READING_PAUSES)]
    scene.ai.answers = [*busy, _plan("A", 1), _plan("B", 2), _plan("C", 3)]
    scene.read(qt_app, course_id)
    assert scene.state(course_id).is_complete


def test_a_part_that_teaches_nothing_does_not_stop_the_reading(
    qt_app: QApplication, scene: _Scene
) -> None:
    course_id = _add_course(scene.notebook)
    scene.ai.answers = [{"themes": []}, _plan("B", 2), _plan("C", 3)]
    scene.read(qt_app, course_id)
    assert scene.state(course_id).is_complete
    assert len(scene.notebook.outline(course_id).themes) == 2


def test_a_long_book_waits_for_the_student_to_ask_for_more(
    qt_app: QApplication, scene: _Scene
) -> None:
    count = PARTS_PER_READING + 2
    book = Course("livre|1", "Un livre", (_PAGE,) * count, is_numbered=True)
    course_id = _add_course(scene.notebook, book)
    assert scene.state(course_id, book).minutes_left == PARTS_PER_READING
    scene.ai.answers = [_plan(f"numéro {page}", page) for page in range(1, count + 1)]
    scene.read(qt_app, course_id)
    assert len(scene.ai.texts) == PARTS_PER_READING
    assert scene.state(course_id, book).minutes_left == 2
    scene.read(qt_app, course_id)
    assert scene.state(course_id, book).is_complete


def test_the_student_goes_first(
    qt_app: QApplication, scene: _Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene.reading._timer.setInterval(10)
    course_id = _add_course(scene.notebook)
    scene.ai.answers = [_plan("A", 1), _plan("B", 2), _plan("C", 3)]
    scene.is_student_waiting = True
    asked: list[bool] = []
    monkeypatch.setattr(scene.reading, "_is_student_waiting", lambda: _noted(asked, scene))
    scene.reading.start(course_id)
    wait_for(qt_app, lambda: len(asked) > 3)
    assert scene.ai.texts == []
    scene.is_student_waiting = False
    wait_for(qt_app, lambda: scene.state(course_id).is_complete)


def _noted(asked: list[bool], scene: _Scene) -> bool:
    asked.append(True)
    return scene.is_student_waiting


def test_nothing_leaves_without_the_consent(
    qt_app: QApplication, tmp_path: Path, notebook: Notebook
) -> None:
    del qt_app
    scene = _Scene(tmp_path, notebook, ai_allowed=False)
    course_id = _add_course(notebook)
    scene.reading.start(course_id)
    assert not scene.state(course_id).is_running
    assert scene.ai.texts == []


def test_a_stopped_reading_asks_nothing_more(qt_app: QApplication, scene: _Scene) -> None:
    course_id = _add_course(scene.notebook)
    scene.ai.answers = [_plan("A", 1), _plan("B", 2)]
    scene.reading.start(course_id)
    scene.reading.stop()
    assert not scene.state(course_id).is_running
    wait_for(qt_app, lambda: len(scene.ai.texts) == 1)
    for _ in range(20):
        qt_app.processEvents()
    assert len(scene.ai.texts) == 1
    assert scene.notebook.outline(course_id) == Outline()


# ─── Carte et guide ───────────────────────────────────────────────────────────


def _texts(widget: QWidget) -> list[str]:
    labels = [one for one in widget.findChildren(QLabel) if one.isVisibleTo(widget)]
    return [label.text().replace("\u00a0", " ") for label in labels]


def _nodes(widget: QWidget) -> list[str]:
    """Cases de la carte et boutons, par leur nom."""
    buttons = [one for one in widget.findChildren(QPushButton) if one.isVisibleTo(widget)]
    return [button.accessibleName() or button.text() for button in buttons]


def _click(widget: QWidget, name: str) -> None:
    buttons = [one for one in widget.findChildren(QPushButton) if one.isVisibleTo(widget)]
    next(one for one in buttons if name in (one.accessibleName(), one.text())).click()


def _map(
    choices: MapChoices | None = None, on_explain: Callable[[Idea], None] = lambda _idea: None
) -> MindMap:
    view = MindMap("Les obligations", choices or MapChoices(), on_explain, is_numbered=True)
    view.show_themes(_THEMES)
    return view


def test_a_click_on_an_idea_explains_it(qt_app: QApplication) -> None:
    del qt_app
    asked: list[Idea] = []
    view = _map(on_explain=asked.append)
    assert {"Les obligations", "Bases", "Coupon", "Prix"} <= set(_nodes(view))
    _click(view, "Coupon")
    assert {"Définition", "Les intérêts.", "Dans ton cours, page 1"} <= set(_texts(view))
    _click(view, "Explique-moi")
    assert asked == [_COUPON]


def test_a_theme_opens_and_closes(qt_app: QApplication) -> None:
    del qt_app
    view = _map()
    _click(view, "Bases")
    assert "Coupon" not in _nodes(view)
    assert "Expliquer un coupon." in _texts(view)
    _click(view, "Bases")
    assert "Coupon" in _nodes(view)


def test_the_map_keeps_what_the_student_opened(qt_app: QApplication) -> None:
    del qt_app
    choices = MapChoices()
    view = _map(choices)
    _click(view, "Bases")
    # Une partie de plus est lue, puis l'élève revient d'une explication.
    view.show_themes((*_THEMES, Theme("Risques", "", (Idea("Défaut", "Ne pas être payé."),))))
    assert "Coupon" not in _nodes(view)
    assert "Coupon" not in _nodes(_map(choices))
    _click(view, "Tout ouvrir")
    assert {"Coupon", "Défaut"} <= set(_nodes(view))


def test_a_big_course_first_shows_only_its_themes(qt_app: QApplication) -> None:
    del qt_app
    view = _map()
    many = tuple(Idea(f"Idée {number}", "Texte.") for number in range(13))
    view.show_themes((Theme("Tout", "", many),))
    assert "Tout" in _nodes(view) and "Idée 3" not in _nodes(view)


def test_a_long_word_is_never_cut(qt_app: QApplication) -> None:
    del qt_app
    view = _map()
    view.show_themes((Theme("Anticonstitutionnellement électroencéphalographique", "", (_PRICE,)),))
    for node in view._tree._nodes:
        room = QRect(0, 0, node._text_width, 1000)
        needed = node.fontMetrics().boundingRect(room, node._flags, node._label)
        assert needed.width() <= node._text_width
        assert needed.height() <= node.height()


def test_a_text_without_real_pages_shows_no_page(qt_app: QApplication) -> None:
    del qt_app
    view = MindMap("Notes", MapChoices(), lambda _idea: None, is_numbered=False)
    view.show_themes((Theme("Bases", "", (Idea("Coupon", "Oui.", source="La phrase.", page=2),)),))
    _click(view, "Coupon")
    assert "« La phrase. »" in _texts(view)
    assert not any("page 2" in text for text in _texts(view))


def test_the_guide_hides_the_answers_until_asked(qt_app: QApplication) -> None:
    del qt_app
    guide = StudyGuide("Les obligations", is_numbered=True)
    guide.show_themes(_THEMES)
    shown = _texts(guide)
    assert "•  Expliquer un coupon." in shown
    assert "P = C/r\nC : coupon" in shown
    # Une fois dans le guide, jamais dans « Teste-toi ».
    assert shown.count("Les intérêts.") == 1
    _click(guide, "Voir la réponse")
    assert _texts(guide).count("Les intérêts.") == 2
    # Une partie de plus ne referme pas la réponse.
    guide.show_themes((*_THEMES, Theme("Risques", "", (Idea("Défaut", "Ne pas être payé."),))))
    assert _texts(guide).count("Les intérêts.") == 2


@pytest.mark.parametrize(
    ("outline_read", "state", "expected"),
    [
        (Outline(), ReadingState(0, 3), "Lire mon cours"),
        (Outline(), ReadingState(0, 3, is_running=True), "Arrêter"),
        (Outline(), ReadingState(0, 3, problem=AiProblem.OFFLINE), "Réessayer"),
        (Outline(_THEMES, 1), ReadingState(0.3, 2), "Lire la suite"),
        (Outline(_THEMES, 1), ReadingState(0.3, 2, is_running=True), "Arrêter"),
    ],
)
def test_the_view_offers_the_next_step(
    qt_app: QApplication, outline_read: Outline, state: ReadingState, expected: str
) -> None:
    del qt_app
    pressed: list[str] = []
    actions = OutlineActions(
        lambda: pressed.append("lire"), lambda: pressed.append("arrêter"), lambda _key: None
    )
    view = OutlineView(StudyGuide("X", is_numbered=True), actions, {"clé": "X"}, "clé")
    view.refresh(outline_read, state)
    _click(view, expected)
    assert pressed == ["arrêter" if expected == "Arrêter" else "lire"]
    view.refresh(Outline(_THEMES, 3), ReadingState(1, 0))
    assert expected not in _nodes(view)


# ─── Fenêtre ──────────────────────────────────────────────────────────────────


@pytest.fixture
def room(scene: _Scene) -> Iterator[StudyRoom]:
    made = StudyRoom(
        scene.notebook,
        scene.desk(),
        scene.reading,
        CourseDraft(scene.notebook.directory),
        on_open_settings=lambda: None,
    )
    made.window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    yield made
    made.window.close()


def test_the_map_fills_up_while_the_course_is_read(
    qt_app: QApplication, scene: _Scene, room: StudyRoom
) -> None:
    course_id = _add_course(scene.notebook)
    scene.ai.answers = [_plan("A", 1), _plan("B", 2), _plan("C", 3), explanation("Un loyer.")]
    room.open()
    _click(room.window, "Comprendre")
    # Ouvrir la carte n'envoie rien : le bouton, si.
    assert scene.ai.texts == []
    _click(room.window, "Lire mon cours")
    wait_for(qt_app, lambda: scene.state(course_id).is_complete)
    assert {"Idée A", "Idée B", "Idée C"} <= set(_nodes(room.window))
    _click(room.window, "Idée B")
    _click(room.window, "Explique-moi")
    wait_for(qt_app, lambda: "Un loyer." in _texts(room.window))
    assert "[Page 2]" in scene.ai.texts[3]
    assert "Idée B" in scene.ai.texts[3]
    # De retour sur la carte, l'idée choisie l'est encore.
    _click(room.window, "Carte mentale")
    assert "Idée B : ce que ça veut dire." in _texts(room.window)


def test_the_reading_goes_on_while_the_student_reviews(
    qt_app: QApplication, scene: _Scene, room: StudyRoom
) -> None:
    course_id = _add_course(scene.notebook)
    scene.ai.answers = [_plan("A", 1), _plan("B", 2), _plan("C", 3)]
    room.open()
    room.choose_mode(StudyMode.GUIDE)
    _click(room.window, "Lire mon cours")
    _click(room.window, "Réviser")
    room.window.close()
    wait_for(qt_app, lambda: scene.state(course_id).is_complete)
    room.open()
    _click(room.window, "Comprendre")
    assert "Idée C" in _nodes(room.window)


def test_the_map_of_another_course_is_one_click_away(scene: _Scene, room: StudyRoom) -> None:
    course_id = _add_course(scene.notebook)
    scene.notebook.add_reading(course_id, _COURSE, CoursePart(1, 3, ""), _THEMES)
    other = Course("rates.pdf|1", "Les taux", ("Le taux monte quand la banque le décide.",))
    scene.notebook.add_course(_SUBJECT, other, [])
    room.open()
    room.choose_mode(StudyMode.MAP)
    assert "Lire mon cours" in _nodes(room.window)
    room._choose_course(_COURSE.key)
    assert "Coupon" in _nodes(room.window)


def test_a_subject_without_a_course_asks_for_one(scene: _Scene, room: StudyRoom) -> None:
    scene.notebook.record_answer(_SUBJECT, "Coupon", is_right=True)
    room.open()
    _click(room.window, "Comprendre")
    assert any("à partir d'un cours" in text for text in _texts(room.window))


def test_the_map_stays_when_the_subject_changes(scene: _Scene, room: StudyRoom) -> None:
    for number, subject in enumerate(("Taux", "Actions")):
        course = Course(f"{subject}|1", f"Cours {number}", (_PAGE,))
        scene.notebook.add_course(subject, course, [])
    room.open()
    room.choose_mode(StudyMode.MAP)
    _click(room.window, "Taux")
    assert "Lire mon cours" in _nodes(room.window)


def test_without_the_consent_the_reading_waits_for_it(
    qt_app: QApplication, tmp_path: Path, notebook: Notebook
) -> None:
    scene = _Scene(tmp_path, notebook, ai_allowed=False)
    course_id = _add_course(notebook)
    room = StudyRoom(
        notebook,
        scene.desk(),
        scene.reading,
        CourseDraft(notebook.directory),
        on_open_settings=lambda: None,
    )
    room.window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    room.open()
    room.choose_mode(StudyMode.MAP)
    _click(room.window, "Lire mon cours")
    assert "L'IA est coupée pour le Tutor" in _texts(room.window)
    assert scene.ai.texts == []
    scene.ai.answers = [_plan("A", 1), _plan("B", 2), _plan("C", 3)]
    scene.consents.set_consent(ConsentFeature.CLOUD_TUTORING, granted=True)
    room.resume()
    wait_for(qt_app, lambda: scene.state(course_id).is_complete)
    assert "Idée A" in _nodes(room.window)
    room.window.close()
