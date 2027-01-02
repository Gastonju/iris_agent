"""Tests du Tutor en entier : carte, pastille, panneau et fenêtre, avec une IA factice."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from functools import partial
from itertools import product
from pathlib import Path
from typing import NoReturn

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPlainTextEdit, QPushButton, QWidget

from modules.tutor import (
    add_course_view,
    ai_desk,
    companion,
    course_documents,
    flash_card,
    revision_view,
    session,
    study_room,
)
from modules.tutor import tutor as tutor_module
from modules.tutor.ai_desk import AiDesk
from modules.tutor.companion import Companion, Showing, Sight
from modules.tutor.course import Course, CoursePart, course_from_pdf, pdf_key
from modules.tutor.course_reading import ReadingState
from modules.tutor.lesson import (
    Exchange,
    Explanation,
    ExplanationStep,
    IdeaLesson,
    Lesson,
    NewCard,
    StudyMode,
)
from modules.tutor.lesson_view import LessonView
from modules.tutor.notebook import Notebook
from modules.tutor.outline import Idea, IdeaKind, Outline, Theme
from modules.tutor.page import FIELD_MARK, Page, PageWindow
from modules.tutor.panel_views import AI_OFF_TEXTS, AnswerBox, WaitingView
from modules.tutor.plan_view import PlanView
from modules.tutor.practice_choice import PracticeChoice
from modules.tutor.progress import IdeaProgress, IdeaState, ThemeProgress
from modules.tutor.quiz import Choice, QuizQuestion, QuizSeries
from modules.tutor.quiz_view import QuizActions, QuizReport, QuizView
from modules.tutor.study_page import Exercise, exercises_of
from modules.tutor.teacher import Teacher
from modules.tutor.tutor import Tutor
from scripts.dev_tutor import demo_ask
from shared import pdf_program
from shared.app_settings import SettingsStore
from shared.ask_ai import AiError, AiProblem
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.module_status import ModuleStatus
from shared.page_corner.page_corner import PageCorner
from shared.pdf_text.pdf_file import PdfError, PdfProblem
from shared.side_panel.parts import text_label
from shared.ui_theme.theme import DEFAULT_THEME_NAME, THEMES, theme_manager
from tests._figure_ai import use_figure_ai
from tests._pdf_files import curve, sentence, write_pdf
from tests._tutor_scene import (
    STATEMENT,
    TITLE,
    WINDOW,
    FakeAi,
    FakeReader,
    FakeSession,
    MakeTutor,
    bond_page,
    card,
    deck,
    exercise_on,
    explanation,
    first_hint,
    right_review,
    wrong_review,
)
from tests._tutor_sound import wait_for_threads
from tests._web_site import diagram_png, use_web_site
from tests._writing_coach_scene import wait_for

_PDF_ADDRESS = "https://cours.test/td-1.pdf"
_QUESTION = {
    "is_right": True,
    "feedback": "",
    "questions": ["Et si le taux monte ?"],
    "notion": "Taux",
}
_FRENCH_WORDS = frozenset(
    "le la les un une des tu te ton ta tes je sur dans pour cette ce ici est reviendra fiche "
    "fiches séance réponse indice exercice matière revoir savais fermer cours explique".split()
)


@pytest.fixture
def make_tutor(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[MakeTutor]:
    """Construit des `Tutor` sans fil de suivi ni Internet, dont rien n'apparaît à l'écran."""
    del qt_app
    made: list[Tutor] = []
    monkeypatch.setattr(flash_card, "animations_enabled", lambda: False)
    monkeypatch.setattr(revision_view, "_NEXT_CARD_MS", 0)

    def _make(ai: FakeAi | None = None, *, ai_allowed: bool | None = True) -> Tutor:
        consents = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
        if ai_allowed is not None:
            consents.set_consent(ConsentFeature.CLOUD_TUTORING, granted=ai_allowed)
        monkeypatch.setattr(ai_desk, "ask_ai", ai or FakeAi())
        tutor = Tutor(
            SettingsStore(tmp_path / "settings.json"),
            consents,
            PageCorner(),
            create_reader=lambda: None,
            notebook=Notebook(tmp_path / "tutor.db"),
        )
        for window in (tutor.corner.card, tutor.corner.pill, tutor.panel.window, tutor.room.window):
            window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        tutor._session = FakeSession()  # type: ignore[assignment]
        tutor._status = ModuleStatus.RUNNING
        made.append(tutor)
        return tutor

    yield _make
    for tutor in made:
        tutor.stop()
        tutor.room.window.close()
    translator.set_language(DEFAULT_LANGUAGE)
    theme_manager.set_theme(DEFAULT_THEME_NAME)


def _see(tutor: Tutor, showing: Showing, page: Page | None = None, attempt: str = "") -> None:
    """Donne une observation au module, comme le ferait sa session en cours."""
    page = page or bond_page()
    sight = Sight(showing, WINDOW, page, exercises_of(page), exercise_on(page), attempt or None)
    tutor._on_sight(tutor._session_id, sight)


def _texts(widget: QWidget) -> list[str]:
    """Textes affichés, avec des espaces ordinaires."""
    return [
        label.text().replace("\u00a0", " ")
        for label in widget.findChildren(QLabel)
        if label.text() and label.isVisibleTo(widget)
    ]


def _buttons(widget: QWidget) -> list[QPushButton]:
    return [b for b in widget.findChildren(QPushButton) if b.isVisibleTo(widget)]


def _click(widget: QWidget, text: str) -> None:
    next(b for b in _buttons(widget) if text in (b.text(), b.accessibleName())).click()


def _choose(widget: QWidget, start: str) -> None:
    """Choisit un exercice de la liste : son bouton peut être coupé, pas son nom complet."""
    next(b for b in _buttons(widget) if b.accessibleName().startswith(start)).click()


def _wait_text(qt_app: QApplication, widget: QWidget, text: str) -> None:
    wait_for(qt_app, lambda: any(text in shown for shown in _texts(widget)))


def _get_first_hint(qt_app: QApplication, tutor: Tutor, page: Page | None = None) -> None:
    _see(tutor, Showing.STUCK, page)
    _click(tutor.corner.card, "Un indice")
    _wait_text(qt_app, tutor.panel.window, "Indice 1")


# ─── Coin de la page ──────────────────────────────────────────────────────────


def test_the_offer_becomes_the_pill(make_tutor: MakeTutor) -> None:
    ai = FakeAi()
    tutor = make_tutor(ai)
    _see(tutor, Showing.OFFER)
    assert "Tu révises « Évaluer une obligation » ?" in _texts(tutor.corner.card)
    _click(tutor.corner.card, "Ici, sur la page")
    assert tutor.corner.pill.isVisible() and not tutor.corner.card.isVisible()
    assert ai.texts == []


def test_a_refused_offer_leaves_nothing(make_tutor: MakeTutor) -> None:
    tutor = make_tutor()
    _see(tutor, Showing.OFFER)
    _click(tutor.corner.card, "Pas maintenant")
    assert not tutor.corner.card.isVisible() and not tutor.corner.pill.isVisible()


def test_the_pill_opens_its_choices_and_closes_them(make_tutor: MakeTutor) -> None:
    tutor = make_tutor()
    _see(tutor, Showing.PILL)
    tutor.corner.pill.clicked.emit()
    assert any("Exercice 1" in text for text in _texts(tutor.corner.card))
    _click(tutor.corner.card, "Fermer")
    assert tutor.corner.pill.isVisible() and not tutor.corner.card.isVisible()


def test_a_lesson_without_exercise_only_offers_cards(make_tutor: MakeTutor) -> None:
    tutor = make_tutor()
    _see(tutor, Showing.PILL, Page(TITLE, "Cours de finance"))
    tutor.corner.pill.clicked.emit()
    labels = {button.text() for button in tutor.corner.card.findChildren(QPushButton)}
    assert "Un indice" not in labels
    assert "Ouvrir le Tutor" in labels


def _sheet(count: int, statement: str = "Quelle probabilité ?") -> Page:
    """Feuille d'exercices en PDF : rien n'y est à remplir."""
    text = "\n".join(f"Exercice {number}\n{statement}" for number in range(1, count + 1))
    return Page("TD 1.pdf", f"TD 1\n{text}", (), (0, 10_000))


def test_each_exercise_of_a_sheet_has_its_own_hint(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    ai = FakeAi(first_hint("Compte les cas."), first_hint("Dessine un arbre."))
    tutor = make_tutor(ai)
    _see(tutor, Showing.PILL, _sheet(3))
    tutor.corner.pill.clicked.emit()
    shown = [button.text() for button in _buttons(tutor.corner.card)]
    assert shown[:4] == ["Exercice 1", "Exercice 2", "Exercice 3", "Ouvrir le Tutor"]
    assert "Un indice" not in shown

    panel = tutor.panel.window
    _click(tutor.corner.card, "Exercice 2")
    _wait_text(qt_app, panel, "Compte les cas.")
    assert "Exercice 2" in ai.texts[0] and "Exercice 3" not in ai.texts[0]
    assert "Exercice 2" in _texts(panel)

    # D'un exercice à l'autre sans fermer le panneau.
    _click(panel, "Un autre exercice")
    assert "Sur quel exercice veux-tu un indice ?" in _texts(panel)
    _choose(panel, "Exercice 3")
    _wait_text(qt_app, panel, "Dessine un arbre.")
    assert "Indice 1" in _texts(panel)

    # De retour sur le premier, sa piste est toujours là.
    _click(panel, "Un autre exercice")
    _choose(panel, "Exercice 2")
    assert "Compte les cas." in _texts(panel)
    assert len(ai.texts) == 2


def test_a_long_sheet_opens_the_list_in_the_panel(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    tutor = make_tutor(FakeAi(first_hint()))
    _see(tutor, Showing.STUCK, _sheet(11))
    shown = [button.text() for button in _buttons(tutor.corner.card)]
    assert shown == ["Choisir l'exercice", "Pas maintenant"]
    _click(tutor.corner.card, "Choisir l'exercice")
    listed = [button.accessibleName() for button in _buttons(tutor.panel.window)]
    assert sum(text.startswith("Exercice ") for text in listed) == 11
    # L'élève regarde un autre document avant de choisir.
    _see(tutor, Showing.PILL, bond_page())
    _choose(tutor.panel.window, "Exercice 11")
    _wait_text(qt_app, tutor.panel.window, "Indice 1")


def test_a_sheet_asks_which_exercise_is_hard(make_tutor: MakeTutor) -> None:
    tutor = make_tutor()
    _see(tutor, Showing.STUCK, _sheet(2))
    card = tutor.corner.card
    assert "Tu bloques sur un exercice ?" in _texts(card)
    assert [b.text() for b in _buttons(card)] == ["Exercice 1", "Exercice 2", "Pas maintenant"]
    _click(card, "Pas maintenant")
    assert tutor.corner.pill.isVisible()


def test_a_list_without_consent_points_to_the_settings(make_tutor: MakeTutor) -> None:
    ai = FakeAi()
    tutor = make_tutor(ai, ai_allowed=False)
    _see(tutor, Showing.STUCK, _sheet(11))
    _click(tutor.corner.card, "Choisir l'exercice")
    assert "L'IA est coupée pour le Tutor" in _texts(tutor.panel.window)
    assert ai.texts == []


def test_an_exercise_goes_on_until_its_last_question(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    ai = FakeAi(first_hint(), right_review(), first_hint("Question b) : pars de K."))
    # La piste suivante n'a ni formule ni matière.
    ai.answers[2] = {name: ai.answers[2][name] for name in ("hint", "points")}  # type: ignore[index]
    tutor = make_tutor(ai)
    _see(tutor, Showing.PILL, _sheet(1, "a) Le capital ?\nb) Le produit ?"))
    tutor.corner.pill.clicked.emit()
    _click(tutor.corner.card, "Un indice")
    panel = tutor.panel.window
    _wait_text(qt_app, panel, "Indice 1")
    box = panel.findChild(AnswerBox)
    assert box is not None
    box.setText("il baisse")
    QTest.keyClick(box, Qt.Key.Key_Return)
    _wait_text(qt_app, panel, "Tu y es")
    qt_app.processEvents()
    assert panel.findChild(AnswerBox) is not None
    _click(panel, "Question suivante")
    _wait_text(qt_app, panel, "Question b) : pars de K.")
    assert "Indice 2" in _texts(panel)
    assert ai.rules[2].count("L'élève en a fini avec la question") == 1


def test_the_statement_comes_from_the_file(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path
) -> None:
    """À l'écran, le navigateur mélange les formules."""
    file = tmp_path / "TD 1.pdf"
    write_pdf(
        file,
        sentence("Exercice 1") + sentence("Calculer le prix exact.", 680),
        sentence("Exercice 2"),
    )
    shown = replace(_sheet(2, "clacluer el pirx"), pdf=file)
    ai = FakeAi(first_hint())
    tutor = make_tutor(ai)
    _see(tutor, Showing.PILL, shown)
    tutor.corner.pill.clicked.emit()
    _click(tutor.corner.card, "Exercice 1")
    _wait_text(qt_app, tutor.panel.window, "Indice 1")
    assert "Calculer le prix exact." in ai.texts[0]
    assert "clacluer" not in ai.texts[0]


def test_the_corner_never_takes_the_focus(make_tutor: MakeTutor) -> None:
    tutor = make_tutor()
    for window in (tutor.corner.card, tutor.corner.pill, tutor.panel.window):
        assert window.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus


# ─── Accord ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("can_listen", "label", "shown"),
    [
        (True, "Écouter la vidéo", "Iris a besoin de son oreille"),
        (False, "Ouvrir le Tutor", "Choisis le fichier de la vidéo"),
    ],
)
def test_a_video_is_listened_to_where_iris_can(
    make_tutor: MakeTutor,
    monkeypatch: pytest.MonkeyPatch,
    can_listen: bool,
    label: str,
    shown: str,
) -> None:
    monkeypatch.setattr(tutor_module, "can_listen_to_computer", lambda: can_listen)
    tutor = make_tutor()
    title = "Obligations : cours complet - YouTube - Google Chrome"
    window = replace(WINDOW, key=(1, title), title=title)
    video = Page(title, "Commentaires", address="https://www.youtube.com/watch?v=x")
    tutor._on_sight(tutor._session_id, Sight(Showing.OFFER, window, video))
    card = tutor.corner.card
    assert [b.text() for b in _buttons(card)] == [label, "Pas maintenant"]
    _click(card, label)
    # L'oreille d'Iris n'est pas installée : la fenêtre s'ouvre pour le proposer.
    assert tutor.room.window.isVisible()
    assert any(shown in text for text in _texts(tutor.room.window))


@pytest.mark.parametrize("answer", [None, False])
def test_without_consent_the_panel_only_points_to_the_settings(
    make_tutor: MakeTutor, answer: bool | None
) -> None:
    """L'accord se donne dans Iris, jamais dans le panneau."""
    ai = FakeAi()
    tutor = make_tutor(ai, ai_allowed=answer)
    requests: list[bool] = []
    tutor.settings_requested.connect(lambda: requests.append(True))
    _see(tutor, Showing.STUCK)
    _click(tutor.corner.card, "Un indice")
    assert "L'IA est coupée pour le Tutor" in _texts(tutor.panel.window)

    _click(tutor.panel.window, "Ouvrir les réglages")
    assert requests == [True]
    assert not tutor.panel.window.isVisible()
    assert not tutor.ai_consent_granted
    assert ai.texts == []


def test_the_hint_comes_once_the_ai_is_switched_on(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    ai = FakeAi(first_hint())
    tutor = make_tutor(ai, ai_allowed=False)
    _see(tutor, Showing.STUCK)
    _click(tutor.corner.card, "Un indice")
    _click(tutor.panel.window, "Ouvrir les réglages")
    tutor.set_ai_consent(True)
    assert ai.texts == []

    _see(tutor, Showing.PILL)
    tutor.corner.pill.clicked.emit()
    _click(tutor.corner.card, "Un indice")
    _wait_text(qt_app, tutor.panel.window, "Indice 1")
    assert STATEMENT in ai.texts[0]


def test_withdrawing_the_consent_closes_the_panel(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    ai = FakeAi(first_hint())
    tutor = make_tutor(ai)
    _get_first_hint(qt_app, tutor)
    tutor.set_ai_consent(False)
    assert not tutor.panel.window.isVisible()
    _see(tutor, Showing.PILL, bond_page("110"), attempt="110")
    assert len(ai.texts) == 1


# ─── Panneau ──────────────────────────────────────────────────────────────────


def test_the_whole_exercise_of_the_video(make_tutor: MakeTutor, qt_app: QApplication) -> None:
    ai = FakeAi(first_hint(), wrong_review(), right_review())
    tutor = make_tutor(ai)
    panel = tutor.panel.window
    _get_first_hint(qt_app, tutor)
    assert not tutor.corner.card.isVisible() and not tutor.corner.pill.isVisible()

    _see(tutor, Showing.PILL, bond_page("110"), attempt="110")
    _wait_text(qt_app, panel, "Indice 2")
    assert any("Tu as additionné 5 et 105" in text for text in _texts(panel))

    _see(tutor, Showing.PILL, bond_page("101,89"), attempt="101,89")
    _wait_text(qt_app, panel, "Tu y es")
    shown = _texts(panel)
    assert "Tu y es : 101,89 €" in shown
    assert "Ajouté à tes révisions" in shown
    assert tutor.due_cards == 1

    _click(panel, "Ouvrir la fenêtre Tutor")
    # L'écran des tests est trop étroit pour les points faibles, à droite.
    tutor.room.window.resize(1536, 816)
    qt_app.processEvents()
    room = _texts(tutor.room.window)
    assert not panel.isVisible() and tutor.room.window.isVisible()
    assert {"Question 1 sur 1", "Actualiser les flux"} <= set(room)
    assert "Tu as additionné les flux sans les actualiser." in room
    # L'exercice est fini : ses réponses ne sont plus relues.
    _see(tutor, Showing.PILL, bond_page("102"), attempt="102")
    assert len(ai.texts) == 3


def test_an_answer_given_before_the_first_hint_is_checked_after(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    tutor = make_tutor(FakeAi(first_hint(), wrong_review()))
    _see(tutor, Showing.STUCK)
    _click(tutor.corner.card, "Un indice")
    _see(tutor, Showing.PILL, bond_page("110"), attempt="110")
    _wait_text(qt_app, tutor.panel.window, "Indice 2")


def test_an_answer_that_arrives_after_closing_is_dropped(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    ai = FakeAi(first_hint())
    tutor = make_tutor(ai)
    _see(tutor, Showing.STUCK)
    _click(tutor.corner.card, "Un indice")
    # Sans rien laisser faire à la fenêtre : la réponse est prête, pas encore reçue.
    deadline = time.monotonic() + 5
    while not ai.texts and time.monotonic() < deadline:
        time.sleep(0.01)
    tutor.panel.close()
    QTest.qWait(50)
    assert len(ai.texts) == 1
    assert not tutor.panel.window.isVisible()
    assert "Indice 1" not in _texts(tutor.panel.window)


def test_a_problem_can_be_retried(make_tutor: MakeTutor, qt_app: QApplication) -> None:
    ai = FakeAi(AiError(AiProblem.OFFLINE), first_hint())
    tutor = make_tutor(ai)
    _see(tutor, Showing.STUCK)
    _click(tutor.corner.card, "Un indice")
    _wait_text(qt_app, tutor.panel.window, "Vérifie ta connexion")
    _click(tutor.panel.window, "Réessayer")
    _wait_text(qt_app, tutor.panel.window, "Indice 1")


def test_an_unexpected_failure_never_logs_the_course(
    make_tutor: MakeTutor, qt_app: QApplication, caplog: pytest.LogCaptureFixture
) -> None:
    tutor = make_tutor(FakeAi(RuntimeError(STATEMENT)))
    _see(tutor, Showing.STUCK)
    _click(tutor.corner.card, "Un indice")
    _wait_text(qt_app, tutor.panel.window, "Réessaie")
    assert "RuntimeError" in caplog.text
    assert "Nominal" not in caplog.text


def test_a_pdf_gets_an_answer_box(make_tutor: MakeTutor, qt_app: QApplication) -> None:
    text = f"TD 1\nExercice 1\n{STATEMENT}"
    pdf = Page("TD 1.pdf", text, (), (0, len(text)))
    tutor = make_tutor(FakeAi(first_hint(), wrong_review(), right_review()))
    _get_first_hint(qt_app, tutor, pdf)
    box = tutor.panel.window.findChild(AnswerBox)
    assert box is not None
    box.setText("110")
    QTest.keyClick(box, Qt.Key.Key_Return)
    _wait_text(qt_app, tutor.panel.window, "Indice 2")
    assert box.text() == "110"
    box.setText("101,89")
    QTest.keyClick(box, Qt.Key.Key_Return)
    _wait_text(qt_app, tutor.panel.window, "Tu y es")
    qt_app.processEvents()
    assert tutor.panel.window.findChild(AnswerBox) is None


def test_an_open_panel_follows_the_theme_and_the_language(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    tutor = make_tutor(FakeAi(first_hint()))
    _get_first_hint(qt_app, tutor)
    theme_manager.set_theme("dark")
    translator.set_language("en")
    shown = _texts(tutor.panel.window)
    assert "Hint 1" in shown
    hint = next(
        label
        for label in tutor.panel.window.findChildren(QLabel)
        if label.text().startswith("Place les flux") and label.isVisibleTo(tutor.panel.window)
    )
    assert THEMES["dark"].slate_900 in hint.styleSheet()


# ─── Fenêtre ──────────────────────────────────────────────────────────────────


def _fill_notebook(tutor: Tutor) -> int:
    cards = [
        NewCard("Que verse un coupon ?", "Des intérêts.", "Coupons"),
        NewCard("Et le nominal ?", "Il est remboursé à la fin.", "Nominal"),
    ]
    return tutor._notebook.add_cards("Obligations", cards)


def test_cards_are_turned_then_graded(make_tutor: MakeTutor, qt_app: QApplication) -> None:
    tutor = make_tutor()
    _fill_notebook(tutor)
    tutor.open_window()
    room = tutor.room.window
    assert "Question 1 sur 2" in _texts(room)
    assert "Des intérêts." not in _texts(room)
    _click(room, "Voir la réponse")
    assert "Des intérêts." in _texts(room)
    before = room._bars["Coupons"]._slide.endValue()
    _click(room, "Je savais")
    assert "Bien. Cette fiche reviendra dans 3 jours." in _texts(room)
    assert room._bars["Coupons"]._slide.endValue() != before
    _wait_text(qt_app, room, "Question 2 sur 2")
    _click(room, "Voir la réponse")
    _click(room, "À revoir")
    # Ratée : elle revient dans la séance. La savoir alors ne repousse pas sa date.
    assert "D'accord. Je te la redemande dans un instant." in _texts(room)
    _wait_text(qt_app, room, "Question 3 sur 3")
    _click(room, "Voir la réponse")
    _click(room, "Je savais")
    assert "Bien. Cette fiche reviendra demain." in _texts(room)
    _wait_text(qt_app, room, "Rien à revoir aujourd'hui")
    assert tutor.due_cards == 0

    _click(room, "Revoir les fiches quand même")
    _wait_text(qt_app, room, "Question 1 sur 2")


def test_a_graded_card_cannot_be_graded_twice(make_tutor: MakeTutor) -> None:
    tutor = make_tutor()
    _fill_notebook(tutor)
    tutor.open_window()
    _click(tutor.room.window, "Voir la réponse")
    _click(tutor.room.window, "Je savais")
    _click(tutor.room.window, "Je savais")
    assert tutor.due_cards == 1


def test_opening_from_a_page_prepares_its_cards_once(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    ai = FakeAi(deck())
    tutor = make_tutor(ai, ai_allowed=None)
    _see(tutor, Showing.OFFER)
    _click(tutor.corner.card, "Ouvrir le Tutor")
    room = tutor.room.window
    assert "L'IA est coupée pour le Tutor" in _texts(room)
    assert ai.texts == []
    # L'accord donné dans Iris suffit : pas besoin de redemander les fiches.
    tutor.set_ai_consent(True)
    _wait_text(qt_app, room, "Que verse un coupon ?")
    assert FIELD_MARK not in ai.texts[0]

    room.close()
    _see(tutor, Showing.PILL)
    tutor.corner.pill.clicked.emit()
    _click(tutor.corner.card, "Ouvrir le Tutor")
    assert "Que verse un coupon ?" in _texts(room)
    assert len(ai.texts) == 1


def test_a_closed_window_sends_nothing_when_the_ai_is_switched_on(make_tutor: MakeTutor) -> None:
    ai = FakeAi()
    tutor = make_tutor(ai, ai_allowed=False)
    _see(tutor, Showing.OFFER)
    _click(tutor.corner.card, "Ouvrir le Tutor")
    tutor.room.window.close()
    tutor.set_ai_consent(True)
    assert "Iris prépare tes fiches…" not in _texts(tutor.room.window)
    assert ai.texts == []


def test_withdrawing_the_consent_during_the_questions_goes_back_to_the_cards(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    tutor = make_tutor(FakeAi(_QUESTION))
    _fill_notebook(tutor)
    tutor.open_window()
    room = tutor.room.window
    tutor.room.choose_mode(StudyMode.PROGRESSIVE)
    _wait_text(qt_app, room, "Et si le taux monte ?")
    tutor.set_ai_consent(False)
    assert "Et si le taux monte ?" not in _texts(room)
    assert any("Question 1 sur" in text for text in _texts(room))


# L'IA demande d'attendre : une seconde est la plus courte pause devant des images.
_BUSY = AiError(AiProblem.LIMIT_REACHED, retry_after_s=1)


def _withdraw_elsewhere(folder: Path) -> None:
    """Retire l'accord sans passer par le module."""
    consents = ConsentManager(SqliteConsentRepository(folder / "iris_memory.db"))
    consents.set_consent(ConsentFeature.CLOUD_TUTORING, granted=False)


def _wait_for_the_ai_threads(qt_app: QApplication) -> None:
    """Laisse finir les demandes en route : ce qui devait partir est parti."""
    wait_for(qt_app, lambda: all(one.name != "tutor-ai" for one in threading.enumerate()))
    qt_app.processEvents()


def test_withdrawing_the_consent_stops_a_new_course(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path
) -> None:
    """Aucune matière n'est encore choisie : la suite du cours partait quand même."""
    ai = FakeAi(AiError(AiProblem.LIMIT_REACHED, retry_after_s=0.3), deck())
    tutor = make_tutor(ai)
    tutor.open_window()
    room = tutor.room.window
    tutor.room._draft.add_files([_pdf(tmp_path)])
    _click(room, "Créer mon cours")
    _wait_text(qt_app, room, "Iris reprend toute seule")
    tutor.set_ai_consent(False)
    # Plus rien à attendre : l'élève retrouve son cours en préparation, et sait pourquoi.
    shown = _texts(room)
    assert "Ajoute ton cours" in shown
    assert any("Rien n'est envoyé" in text for text in shown)
    assert not tutor.room._draft.is_empty
    _wait_for_the_ai_threads(qt_app)
    assert len(ai.texts) == 1
    assert "Ajoute ton cours" in _texts(room)


def test_withdrawing_the_consent_leaves_a_window_never_opened_alone(make_tutor: MakeTutor) -> None:
    tutor = make_tutor()
    tutor.set_ai_consent(False)
    assert not tutor.room._is_adding and not tutor.room.window.isVisible()


def test_nothing_is_sent_after_a_pause_if_the_consent_is_withdrawn(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path
) -> None:
    """Revu juste avant de recommencer, même si personne n'a prévenu le module."""
    ai = FakeAi(AiError(AiProblem.LIMIT_REACHED, retry_after_s=0.3), deck())
    tutor = make_tutor(ai)
    tutor.open_window()
    tutor.room.add_pdf(_pdf(tmp_path))
    _wait_text(qt_app, tutor.room.window, "Iris reprend toute seule")
    _withdraw_elsewhere(tmp_path)
    _wait_for_the_ai_threads(qt_app)
    assert len(ai.texts) == 1


def test_the_consent_is_read_again_just_before_each_text_leaves(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lire un cours ou regarder ses schémas prend du temps : l'accord a pu changer depuis."""
    ai = FakeAi(deck(), deck())
    monkeypatch.setattr(ai_desk, "ask_ai", ai)
    consents = ConsentManager(SqliteConsentRepository(tmp_path / "iris_memory.db"))
    consents.set_consent(ConsentFeature.CLOUD_TUTORING, granted=True)
    desk = AiDesk(consents)
    part = CoursePart(1, 1, "[Page 1]\nLe coupon verse des intérêts.")
    answers: list[object] = []

    def prepare(teacher: Teacher) -> object:
        return teacher.make_cards("Obligations", part, [], [])

    def prepare_too_late(teacher: Teacher) -> object:
        _withdraw_elsewhere(tmp_path)
        return prepare(teacher)

    assert desk.ask(prepare, answers.append, answers.append)
    wait_for(qt_app, lambda: len(answers) == 1)
    assert len(ai.texts) == 1
    assert desk.ask(prepare_too_late, answers.append, answers.append)
    wait_for(qt_app, lambda: len(answers) == 2)
    assert len(ai.texts) == 1


def test_the_figures_of_a_course_stay_here_if_the_consent_is_withdrawn_while_it_is_read(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures = use_figure_ai(monkeypatch)

    def read(key: str, path: Path) -> Course:
        _withdraw_elsewhere(tmp_path)
        return course_from_pdf(key, path)

    monkeypatch.setattr(study_room, "course_from_pdf", read)
    tutor = make_tutor(FakeAi(deck()))
    tutor.open_window()
    page = f"{sentence(_LONG_PAGE)}\n{curve()}"
    tutor.room.add_pdf(write_pdf(tmp_path / "Solow.pdf", page))
    _wait_for_the_ai_threads(qt_app)
    assert figures.asked == []


def test_withdrawing_the_consent_while_a_course_is_read_sends_no_picture_again(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L'IA a demandé d'attendre avant de regarder les schémas : ils repartaient ensuite."""
    figures = use_figure_ai(monkeypatch, _BUSY)
    ai = FakeAi()
    tutor = make_tutor(ai)
    path = write_pdf(tmp_path / "Solow.pdf", f"{sentence(_LONG_PAGE)}\n{curve()}")
    tutor._notebook.add_course("Croissance", course_from_pdf(pdf_key(path), path), [])
    tutor.open_window()
    tutor.room.choose_mode(StudyMode.MAP)
    _click(tutor.room.window, "Lire mon cours")
    wait_for(qt_app, lambda: figures.refused == 1)
    tutor.set_ai_consent(False)
    _wait_for_the_ai_threads(qt_app)
    assert (figures.asked, ai.texts) == ([], [])


def test_giving_the_consent_again_no_longer_says_the_ai_is_off(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures = use_figure_ai(monkeypatch, _BUSY)
    tutor = make_tutor(FakeAi())
    path = write_pdf(tmp_path / "Solow.pdf", f"{sentence(_LONG_PAGE)}\n{curve()}")
    tutor.room.open_with_pdf(path, QApplication.primaryScreen())
    wait_for(qt_app, lambda: figures.refused == 1)
    tutor.set_ai_consent(False)
    assert AI_OFF_TEXTS[1] in _texts(tutor.room.window)
    tutor.set_ai_consent(True)
    assert AI_OFF_TEXTS[1] not in _texts(tutor.room.window)
    assert "Ajoute ton cours" in _texts(tutor.room.window)


def test_withdrawing_the_consent_sends_no_picture_of_a_web_page_again(
    make_tutor: MakeTutor, qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures = use_figure_ai(monkeypatch, _BUSY)
    page, picture = "https://cours.test/solow", "https://cours.test/a.png"
    use_web_site(monkeypatch, {page: b'<img src="/a.png">', picture: diagram_png()})
    ai = FakeAi()
    tutor = make_tutor(ai)
    screen = QApplication.primaryScreen()
    tutor.room.open_with_page("Solow", "Le texte de la page.", page, screen)
    wait_for(qt_app, lambda: figures.refused == 1)
    tutor.set_ai_consent(False)
    _wait_for_the_ai_threads(qt_app)
    assert (figures.asked, ai.texts) == ([], [])


def test_withdrawing_the_consent_sends_no_photo_again(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures = use_figure_ai(monkeypatch, _BUSY)
    monkeypatch.setattr(course_documents, "read_pictures", lambda pictures: [""] * len(pictures))
    ai = FakeAi()
    tutor = make_tutor(ai)
    tutor.open_window()
    photo = tmp_path / "tableau.png"
    photo.write_bytes(diagram_png())
    tutor.room._draft.add_files([photo])
    _click(tutor.room.window, "Créer mon cours")
    wait_for(qt_app, lambda: figures.refused == 1)
    tutor.set_ai_consent(False)
    _wait_for_the_ai_threads(qt_app)
    assert (figures.asked, ai.texts) == ([], [])


def test_withdrawing_the_consent_sends_no_picture_of_a_course_cut_again(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Trop de texte à côté de chaque page : le cours est redécoupé, avec ses schémas."""
    figures = use_figure_ai(monkeypatch, _BUSY)
    ai = FakeAi()
    tutor = make_tutor(ai)
    tutor.open_window()
    path = write_pdf(tmp_path / "Solow.pdf", f"{sentence(_LONG_PAGE)}\n{curve()}")
    tutor.room._draft.add_files([path])
    tutor.room._draft.text = "\n".join([_LONG_PAGE] * 2)
    _click(tutor.room.window, "Créer mon cours")
    wait_for(qt_app, lambda: figures.refused == 1)
    tutor.set_ai_consent(False)
    _wait_for_the_ai_threads(qt_app)
    assert (figures.asked, ai.texts) == ([], [])


def test_a_failed_preparation_can_be_retried_later(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    ai = FakeAi(AiError(AiProblem.OFFLINE), deck())
    tutor = make_tutor(ai)
    _see(tutor, Showing.OFFER)
    _click(tutor.corner.card, "Ouvrir le Tutor")
    _wait_text(qt_app, tutor.room.window, "Vérifie ta connexion")
    tutor.room.window.close()
    _see(tutor, Showing.OFFER)
    _click(tutor.corner.card, "Ouvrir le Tutor")
    _wait_text(qt_app, tutor.room.window, "Que verse un coupon ?")


# ─── Cours ────────────────────────────────────────────────────────────────────

_LONG_PAGE = " ".join(["The coupon rate pays the lender every year."] * 90)


def _pdf(tmp_path: Path, *pages: str) -> Path:
    drawings = [sentence(text) for text in pages or ("The coupon rate pays the lender.",)]
    return write_pdf(tmp_path / "Bonds_chapter4.pdf", *drawings)


def _choose_files(room: QWidget) -> None:
    _click(room, "Choisir des fichiers")


def _paste(room: QWidget, text: str) -> None:
    field = next(field for field in room.findChildren(QPlainTextEdit) if field.isVisibleTo(room))
    field.setPlainText(text)
    _click(room, "Créer mon cours")


def test_the_pdf_open_in_the_browser_becomes_cards_with_their_page(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path
) -> None:
    answer = card("Que verse un coupon ?", "Des intérêts.", "Coupons", 2, "coupon rate")
    ai = FakeAi(deck(main_idea=answer))
    tutor = make_tutor(ai)
    pdf = _pdf(tmp_path, "Bonds", "The coupon rate pays the lender.")
    # Le navigateur ne donne qu'une partie du texte : c'est le fichier qui est lu.
    _see(tutor, Showing.OFFER, Page(TITLE, "Bonds", pdf=pdf))
    _click(tutor.corner.card, "Ouvrir le Tutor")
    room = tutor.room.window
    _wait_text(qt_app, room, "Que verse un coupon ?")
    assert "[Page 2]\nThe coupon rate pays the lender." in ai.texts[0]
    _click(room, "Voir la réponse")
    shown = _texts(room)
    assert "Des intérêts.\n→ coupon rate" in shown
    assert "Réponse · page 2 de ton cours" in shown


def test_a_page_that_cannot_be_read_leads_to_the_file(make_tutor: MakeTutor) -> None:
    """Firefox ne donne pas le texte d'un PDF : l'élève choisit le fichier."""
    ai = FakeAi()
    tutor = make_tutor(ai)
    tutor._on_sight(tutor._session_id, Sight(Showing.OFFER, WINDOW))
    assert [b.text() for b in _buttons(tutor.corner.card)] == ["Ouvrir le Tutor", "Pas maintenant"]
    _click(tutor.corner.card, "Ouvrir le Tutor")
    assert tutor.room.window.isVisible()
    assert "Ajoute ton cours" in _texts(tutor.room.window)
    assert ai.texts == []


def test_a_pdf_is_chosen_from_the_window(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _pdf(tmp_path)
    monkeypatch.setattr(
        add_course_view.QFileDialog, "getOpenFileNames", lambda *_args: ([str(path)], "")
    )
    tutor = make_tutor(FakeAi(deck()))
    tutor.open_window()
    room = tutor.room.window
    assert "Ajoute ton cours" in _texts(room)
    _choose_files(room)
    _click(room, "Créer mon cours")
    _wait_text(qt_app, room, "Que verse un coupon ?")

    # Le même fichier, plus tard : ses fiches sont déjà là, l'IA n'est pas redemandée.
    _click(room, "+ Ajouter un cours")
    _choose_files(room)
    _click(room, "Créer mon cours")
    assert "Que verse un coupon ?" in _texts(room)


def test_a_pasted_course_must_be_long_enough(make_tutor: MakeTutor, qt_app: QApplication) -> None:
    ai = FakeAi(deck())
    tutor = make_tutor(ai)
    tutor.open_window()
    room = tutor.room.window
    _paste(room, "Les obligations")
    assert any("pas encore assez de texte" in text for text in _texts(room))
    assert ai.texts == []
    _paste(room, f"Les obligations\n{STATEMENT}\n{STATEMENT}")
    _wait_text(qt_app, room, "Que verse un coupon ?")
    assert STATEMENT in ai.texts[0]
    _click(room, "Voir la réponse")
    # Un texte collé n'a pas de vraies pages.
    assert not any("de ton cours" in text for text in _texts(room))


@pytest.mark.parametrize(
    ("content", "message"),
    [(b"pas un PDF", "Iris n'arrive pas à ouvrir ce PDF"), (None, "Ce PDF est fait d'images")],
)
def test_a_pdf_without_text_is_explained(
    make_tutor: MakeTutor,
    qt_app: QApplication,
    tmp_path: Path,
    content: bytes | None,
    message: str,
) -> None:
    ai = FakeAi()
    tutor = make_tutor(ai)
    path = write_pdf(tmp_path / "scan.pdf", "") if content is None else tmp_path / "abime.pdf"
    if content is not None:
        path.write_bytes(content)
    tutor.open_window()
    tutor.room.add_pdf(path)
    _wait_text(qt_app, tutor.room.window, message)
    assert ai.texts == []


def test_a_file_that_disappeared_is_explained(make_tutor: MakeTutor, tmp_path: Path) -> None:
    tutor = make_tutor()
    tutor.open_window()
    tutor.room.add_pdf(tmp_path / "parti.pdf")
    assert any("Iris n'arrive pas à ouvrir" in text for text in _texts(tutor.room.window))


def test_the_course_continues_once_its_cards_are_reviewed(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path
) -> None:
    following = deck(main_idea=card("Que devient le prix ?", "La suite.", "Suite", 3))
    ai = FakeAi(deck(), following)
    tutor = make_tutor(ai)
    tutor.open_window()
    room = tutor.room.window
    tutor.room.add_pdf(_pdf(tmp_path, _LONG_PAGE, "Second page.", _LONG_PAGE))
    _wait_text(qt_app, room, "Que verse un coupon ?")
    _click(room, "Voir la réponse")
    _click(room, "Je savais")
    _wait_text(qt_app, room, "Rien à revoir aujourd'hui")
    _click(room, "Continuer le cours : page 3")
    _wait_text(qt_app, room, "Que devient le prix ?")
    assert "[Page 3]" in ai.texts[1] and "[Page 1]" not in ai.texts[1]
    _click(room, "Voir la réponse")
    _click(room, "Je savais")
    _wait_text(qt_app, room, "Rien à revoir aujourd'hui")
    shown = [b.text() for b in room.findChildren(QPushButton) if b.isVisibleTo(room)]
    assert "Ajouter un cours" in shown
    assert not any(label.startswith("Continuer le cours") for label in shown)


def test_the_figures_of_a_course_become_cards(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    figures = use_figure_ai(monkeypatch)
    ai = FakeAi(deck(), deck(main_idea=card("Et la courbe ?", "Elle monte.", "Suite", 3)))
    tutor = make_tutor(ai)
    tutor.open_window()
    room = tutor.room.window
    long_page = f"{sentence(_LONG_PAGE)}\n{curve()}"
    pages = (long_page, sentence("Second page."), long_page)
    tutor.room.add_pdf(write_pdf(tmp_path / "Solow.pdf", *pages))
    _wait_text(qt_app, room, "Que verse un coupon ?")
    assert "⟦Schéma : La courbe 1 monte puis redescend.⟧" in ai.texts[0]
    _click(room, "Voir la réponse")
    _click(room, "Je savais")
    _wait_text(qt_app, room, "Rien à revoir aujourd'hui")
    # La suite du cours, plus tard : seuls ses propres schémas sont regardés.
    _click(room, "Continuer le cours : page 3")
    _wait_text(qt_app, room, "Et la courbe ?")
    assert "⟦Schéma : La courbe 3 monte puis redescend.⟧" in ai.texts[1]
    assert figures.asked == [[1], [3]]


def test_a_card_that_is_not_understood_is_explained(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path
) -> None:
    ai = FakeAi(deck(), explanation(), explanation("Le prêteur veut être payé."))
    tutor = make_tutor(ai)
    tutor.open_window()
    room = tutor.room.window
    tutor.room.add_pdf(_pdf(tmp_path))
    _wait_text(qt_app, room, "Que verse un coupon ?")
    _click(room, "Voir la réponse")
    _click(room, "Je n'ai pas compris, explique-moi")
    _wait_text(qt_app, room, "Un coupon est un loyer.")
    assert "Des intérêts." in ai.texts[1]
    assert "The coupon rate pays the lender." in ai.texts[1]
    assert "Dans ton cours, page 1 : Le coupon rémunère le prêteur." in _texts(room)

    question = next(f for f in room.findChildren(QPlainTextEdit) if f.isVisibleTo(room))
    question.setPlainText("Et pourquoi ?")
    QTest.keyClick(question, Qt.Key.Key_Return)
    _wait_text(qt_app, room, "Le prêteur veut être payé.")
    # Les deux explications restent, la dernière d'abord.
    shown = _texts(room)
    assert shown.index("Le prêteur veut être payé.") < shown.index("Un coupon est un loyer.")
    assert "Un coupon est un loyer." in ai.texts[2]

    _click(room, "Réviser")
    assert "Question 1 sur 1" in _texts(room)


def test_the_pages_being_studied_are_explained(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path
) -> None:
    ai = FakeAi(deck(), explanation())
    tutor = make_tutor(ai)
    tutor.open_window()
    room = tutor.room.window
    tutor.room.add_pdf(_pdf(tmp_path, "The first page of it.", "The second page of it."))
    _wait_text(qt_app, room, "Que verse un coupon ?")
    _click(room, "Comprendre")
    _click(room, "Explications")
    _click(room, "Explique-moi les pages 1 à 2")
    _wait_text(qt_app, room, "Un coupon est un loyer.")
    assert "The second page of it." in ai.texts[1]


def test_an_explanation_without_a_course_says_so(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    tutor = make_tutor(FakeAi(explanation()))
    _fill_notebook(tutor)
    tutor.open_window()
    room = tutor.room.window
    _click(room, "Voir la réponse")
    _click(room, "Je n'ai pas compris, explique-moi")
    _wait_text(qt_app, room, "Ton cours n'en parle pas")


def test_a_subject_is_removed_only_after_a_confirmation(make_tutor: MakeTutor) -> None:
    tutor = make_tutor()
    _fill_notebook(tutor)
    tutor.open_window()
    room = tutor.room.window
    _click(room, "Supprimer cette matière")
    assert "Supprimer « Obligations » ?" in _texts(room)
    _click(room, "Garder")
    assert "Question 1 sur 2" in _texts(room)
    _click(room, "Supprimer cette matière")
    _click(room, "Supprimer")
    assert "Ajoute ton cours" in _texts(room)
    assert tutor.due_cards == 0


def test_iris_waits_when_the_ai_asks_for_a_pause(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path
) -> None:
    ai = FakeAi(AiError(AiProblem.LIMIT_REACHED, retry_after_s=0.3), deck())
    tutor = make_tutor(ai)
    tutor.open_window()
    room = tutor.room.window
    tutor.room.add_pdf(_pdf(tmp_path))
    _wait_text(qt_app, room, "Iris reprend toute seule dans 1 secondes")
    _wait_text(qt_app, room, "Que verse un coupon ?")
    assert len(ai.texts) == 2


def test_the_limit_of_the_day_is_said_at_once(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path
) -> None:
    ai = FakeAi(AiError(AiProblem.LIMIT_REACHED, retry_after_s=1800))
    tutor = make_tutor(ai)
    tutor.open_window()
    tutor.room.add_pdf(_pdf(tmp_path))
    _wait_text(qt_app, tutor.room.window, "La limite d'utilisation de l'IA est atteinte")
    assert len(ai.texts) == 1


# ─── Questions et fermeture ───────────────────────────────────────────────────


@pytest.mark.parametrize("mode", ["Questions progressives", "Oral blanc"])
def test_a_practice_asks_corrects_and_continues(
    make_tutor: MakeTutor, qt_app: QApplication, mode: str
) -> None:
    mistaken = {"is_right": False, "feedback": "Pas tout à fait."}
    second = _QUESTION | mistaken | {"questions": ["Et si le taux baisse ?"]}
    ai = FakeAi(_QUESTION, second)
    tutor = make_tutor(ai)
    subject = _fill_notebook(tutor)
    tutor.open_window()
    room = tutor.room.window
    _click(room, "S'entraîner")
    # Rien n'est demandé à l'IA tant que l'élève n'a pas choisi.
    assert mode in _texts(room)
    assert ai.texts == []
    _click(room, mode)
    _wait_text(qt_app, room, "Et si le taux monte ?")
    assert "Question 1 sur 5" in _texts(room)
    answer = next(field for field in room.findChildren(QPlainTextEdit) if field.isVisibleTo(room))
    answer.setPlainText("Le prix monte")
    QTest.keyClick(answer, Qt.Key.Key_Return)
    _wait_text(qt_app, room, "Et si le taux baisse ?")
    assert {"Pas tout à fait.", "Question 2 sur 5"} <= set(_texts(room))
    assert "Réponse : Le prix monte" in ai.texts[1]
    taux = next(n for n in tutor._notebook.notions(subject) if n.name == "Taux")
    assert taux.mastery < 0.35


def test_going_back_to_the_cards_drops_the_pending_question(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    ai = FakeAi(_QUESTION)
    tutor = make_tutor(ai)
    _fill_notebook(tutor)
    tutor.open_window()
    room = tutor.room.window
    _click(room, "S'entraîner")
    _click(room, "Questions progressives")
    _click(room, "Réviser")
    wait_for(qt_app, lambda: len(ai.texts) == 1)
    QTest.qWait(50)
    assert "Question 1 sur 2" in _texts(room)


def test_escape_closes_the_window(make_tutor: MakeTutor) -> None:
    tutor = make_tutor()
    tutor.open_window()
    QTest.keyClick(tutor.room.window, Qt.Key.Key_Escape)
    assert not tutor.room.window.isVisible()


def test_a_click_on_the_veil_closes_the_window_but_not_a_click_inside(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    tutor = make_tutor()
    tutor.open_window()
    room = tutor.room.window
    qt_app.processEvents()
    assert room._card is not None
    left = Qt.MouseButton.LeftButton
    QTest.mouseClick(room, left, pos=room._card.geometry().center())
    assert room.isVisible()
    # Pas (0, 0), que QTest prend pour « au centre ».
    QTest.mouseClick(room, left, pos=QPoint(5, 5))
    assert not room.isVisible()


# ─── Marche et arrêt ──────────────────────────────────────────────────────────


def test_switching_off_is_remembered(make_tutor: MakeTutor) -> None:
    tutor = make_tutor()
    _see(tutor, Showing.PILL)
    tutor.set_enabled(False)
    assert tutor.status is ModuleStatus.PAUSED
    assert not tutor.corner.pill.isVisible()
    restarted = make_tutor()
    restarted.stop()
    restarted.start()
    assert restarted.status is ModuleStatus.PAUSED


class _EndlessReader:
    """Un PDF piégé : le petit programme n'en finit pas, tant qu'on ne l'arrête pas."""

    def __init__(self) -> None:
        self.started = 0
        self.still_open = 0

    def __call__(self, _question: bytes, _longest_s: float, cancelled: threading.Event) -> bytes:
        if not cancelled.is_set():
            self.started += 1
            self.still_open += 1
            cancelled.wait(20)
            self.still_open -= 1
        raise PdfError(PdfProblem.UNREADABLE)


@pytest.fixture
def endless(monkeypatch: pytest.MonkeyPatch, _pdf_read_here: None) -> _EndlessReader:
    reader = _EndlessReader()
    monkeypatch.setattr(pdf_program, "_run", reader)
    monkeypatch.setattr(session, "_TICK_S", 0.01)
    return reader


def _create_from_a_file(tutor: Tutor, pdf: Path) -> None:
    """La création attend la lecture commencée dès l'ajout du fichier."""
    tutor.room.ask_for_course()
    tutor.room._draft.add_files([pdf])
    tutor.room.create_course()


def _open_from_the_browser(tutor: Tutor, pdf: Path) -> None:
    tutor.room.open_with_pdf(pdf, QApplication.primaryScreen())


def _open_from_a_site(tutor: Tutor, _pdf_of_the_site: Path) -> None:
    tutor.room.open_with_page("TD 1", "Le texte.", _PDF_ADDRESS, QApplication.primaryScreen())


def _ask_for_a_hint(tutor: Tutor, pdf: Path) -> None:
    exercise = Exercise("Exercice 1", "Exercice 1. Calculer.", pdf=pdf)
    tutor.panel.help_with("TD 1", exercise, QApplication.primaryScreen())


def _be_accompanied(tutor: Tutor, pdf: Path) -> None:
    reader = FakeReader()
    reader.page = Page("TD 1.pdf", "Exercice 1. Calculer.", pdf=pdf)
    tutor._create_reader = lambda: reader
    tutor.set_enabled(True)
    tutor._post(Companion.accompany)


@pytest.mark.parametrize(
    "read",
    [
        _create_from_a_file,
        _open_from_the_browser,
        _open_from_a_site,
        _ask_for_a_hint,
        _be_accompanied,
    ],
)
def test_switching_off_stops_the_reading_of_a_pdf(
    make_tutor: MakeTutor,
    qt_app: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    endless: _EndlessReader,
    read: Callable[[Tutor, Path], None],
) -> None:
    """Piégé, il occuperait le PC cinq minutes de plus, Tutor éteint."""
    ai = FakeAi()
    tutor = make_tutor(ai)
    pdf = _pdf(tmp_path)
    use_web_site(monkeypatch, {_PDF_ADDRESS: pdf.read_bytes()})
    read(tutor, pdf)
    wait_for(qt_app, lambda: endless.still_open == 1)
    before = time.monotonic()
    tutor.set_enabled(False)
    assert time.monotonic() - before < 2
    wait_for_threads("tutor-ai", "pdf-ahead", "tutor")
    qt_app.processEvents()
    assert (endless.started, endless.still_open, ai.texts) == (1, 0, [])
    # La fenêtre n'attend plus un cours qui ne viendra pas.
    room = tutor.room.window
    assert not any(view.isVisibleTo(room) for view in room.findChildren(WaitingView))


def test_closing_the_panel_stops_the_reading_of_a_pdf(
    make_tutor: MakeTutor, qt_app: QApplication, tmp_path: Path, endless: _EndlessReader
) -> None:
    """Fermer et recliquer ajoutait à chaque fois un petit programme."""
    ai = FakeAi()
    tutor = make_tutor(ai)
    for clicks in (1, 2):
        _ask_for_a_hint(tutor, _pdf(tmp_path))
        wait_for(qt_app, lambda: endless.still_open == 1)
        # Un second clic sans fermer remplace la première demande.
        _ask_for_a_hint(tutor, _pdf(tmp_path))
        wait_for(qt_app, lambda done=2 * clicks: endless.started == done)
        tutor.panel.close()
        wait_for(qt_app, lambda: endless.still_open == 0)
    wait_for_threads("tutor-ai")
    assert ai.texts == []


def test_a_stopped_session_no_longer_shows_anything(make_tutor: MakeTutor) -> None:
    tutor = make_tutor()
    old = tutor._session_id
    tutor.stop()
    page = bond_page()
    tutor._on_sight(old, Sight(Showing.OFFER, WINDOW, page, exercises_of(page), exercise_on(page)))
    assert not tutor.corner.card.isVisible()


def test_a_system_without_page_reader_is_announced(
    make_tutor: MakeTutor, qt_app: QApplication
) -> None:
    tutor = make_tutor()
    changes: list[bool] = []
    tutor.changed.connect(lambda: changes.append(True))
    tutor.set_enabled(True)
    wait_for(qt_app, lambda: tutor.status is ModuleStatus.UNAVAILABLE)
    assert changes


def test_the_real_thread_goes_from_the_page_to_the_card(
    make_tutor: MakeTutor, qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(session, "_TICK_S", 0.01)
    monkeypatch.setattr(companion, "_OFFER_DELAY_S", 0)
    monkeypatch.setattr(companion, "STUCK_AFTER_S", 0.1)
    tutor = make_tutor()
    tutor._create_reader = FakeReader
    tutor.set_enabled(True)
    wait_for(qt_app, tutor.corner.card.isVisible)
    assert tutor.status is ModuleStatus.RUNNING
    _click(tutor.corner.card, "Ici, sur la page")
    _wait_text(qt_app, tutor.corner.card, "Tu bloques sur cette question ?")
    _click(tutor.corner.card, "Pas maintenant")
    wait_for(qt_app, tutor.corner.pill.isVisible)


def _fail(*_args: object) -> NoReturn:
    raise RuntimeError("Une obligation verse un coupon.")


def test_one_error_does_not_stop_the_following(
    make_tutor: MakeTutor,
    qt_app: QApplication,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Avant, le fil s'arrêtait pour de bon, et l'écran disait toujours « En cours »."""
    monkeypatch.setattr(session, "_TICK_S", 0.01)
    monkeypatch.setattr(session, "_ERROR_PAUSE_S", 0.01)
    monkeypatch.setattr(companion, "_OFFER_DELAY_S", 0)
    reader, tries = FakeReader(), 0

    def _fail_twice() -> PageWindow | None:
        nonlocal tries
        tries += 1
        return _fail() if tries <= 2 else reader.window

    monkeypatch.setattr(reader, "active", _fail_twice)
    tutor = make_tutor()
    tutor._create_reader = lambda: reader
    tutor.set_enabled(True)
    wait_for(qt_app, tutor.corner.card.isVisible)
    assert tutor.status is ModuleStatus.RUNNING
    # Une seule ligne, sans rien de la page.
    assert caplog.text.count("RuntimeError") == 1
    assert "coupon" not in caplog.text


def test_errors_that_go_on_are_announced_until_the_following_works_again(
    make_tutor: MakeTutor, qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(session, "_TICK_S", 0.01)
    monkeypatch.setattr(session, "_ERROR_PAUSE_S", 0.01)
    monkeypatch.setattr(companion, "_OFFER_DELAY_S", 0)
    reader = FakeReader()
    tutor = make_tutor()
    tutor._create_reader = lambda: reader
    tutor.set_enabled(True)
    wait_for(qt_app, tutor.corner.card.isVisible)
    with monkeypatch.context() as broken:
        broken.setattr(reader, "active", _fail)
        wait_for(qt_app, lambda: tutor.status is ModuleStatus.UNAVAILABLE)
        wait_for(qt_app, lambda: not tutor.corner.card.isVisible())
    wait_for(qt_app, lambda: tutor.status is ModuleStatus.RUNNING)
    wait_for(qt_app, tutor.corner.card.isVisible)


def test_an_error_leaves_the_card_open_and_is_not_tried_again_at_full_speed(
    make_tutor: MakeTutor, qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L'élève est peut-être en train de répondre dans la carte."""
    monkeypatch.setattr(session, "_TICK_S", 0.01)
    monkeypatch.setattr(session, "_ERROR_PAUSE_S", 60)
    monkeypatch.setattr(companion, "_OFFER_DELAY_S", 0)
    reader = FakeReader()
    tries: list[None] = []
    tutor = make_tutor()
    tutor._create_reader = lambda: reader
    tutor.set_enabled(True)
    wait_for(qt_app, tutor.corner.card.isVisible)
    monkeypatch.setattr(reader, "active", lambda: _fail(tries.append(None)))
    wait_for(qt_app, lambda: bool(tries))
    time.sleep(0.2)
    qt_app.processEvents()
    assert len(tries) == 1
    assert tutor.corner.card.isVisible()
    assert tutor.status is ModuleStatus.RUNNING
    # Et l'arrêt n'attend pas la fin de la pause.
    following = tutor._session
    assert following is not None
    tutor.stop()
    assert not following._thread.is_alive()


def test_a_failed_start_is_announced(make_tutor: MakeTutor, qt_app: QApplication) -> None:
    tutor = make_tutor()
    tutor._create_reader = _fail
    tutor.set_enabled(True)
    wait_for(qt_app, lambda: tutor.status is ModuleStatus.UNAVAILABLE)


# ─── Langue et mise en forme ──────────────────────────────────────────────────


def test_a_choice_made_while_the_page_is_read_is_never_undone(
    monkeypatch: pytest.MonkeyPatch, qt_app: QApplication
) -> None:
    """Lire un long PDF prend du temps : l'offre refusée ne doit pas clignoter."""
    monkeypatch.setattr(session, "_TICK_S", 0.01)
    monkeypatch.setattr(companion, "_OFFER_DELAY_S", 0)
    sights: list[Sight] = []

    class _RefusedDuringTheReading(FakeReader):
        def read(self, window: PageWindow) -> Page | None:
            if self.reads == 0:
                tracking.post(lambda followed: followed.decline(window))
            return super().read(window)

    tracking = session.TutorSession(
        _RefusedDuringTheReading, on_status=lambda _status: None, on_sight=sights.append
    )
    tracking.start()
    wait_for(qt_app, lambda: bool(sights))
    tracking.stop()
    assert [sight.showing for sight in sights] == [Showing.ON_REQUEST]


def test_the_demo_prepares_cards() -> None:
    part = CoursePart(1, 1, "Une obligation verse un coupon.")
    deck = Teacher("fr", demo_ask).make_cards("Obligations", part, [], [])
    assert len(deck.cards) == 3


def test_a_question_mark_never_starts_a_line(qt_app: QApplication) -> None:
    del qt_app
    label = text_label("Tu révises « Prix » ? 100 € : 5 %", "#000", 13)
    assert label.text() == ("Tu révises «\u00a0Prix\u00a0»\u00a0? 100\u00a0€\u00a0: 5\u00a0%")


def test_no_french_is_left_in_english(make_tutor: MakeTutor, qt_app: QApplication) -> None:
    translator.set_language("en")
    tutor = make_tutor(FakeAi(AiError(AiProblem.LIMIT_REACHED)), ai_allowed=None)
    seen: list[str] = []

    def look(*widgets: QWidget) -> None:
        for widget in widgets:
            seen.extend(_texts(widget))
            seen.extend(b.text() for b in widget.findChildren(QPushButton) if b.text())
            seen.extend(f.placeholderText() for f in widget.findChildren(QPlainTextEdit))

    english = Page("Bonds", "Finance", (), (0, 7))
    for showing in (Showing.OFFER, Showing.STUCK):
        _see(tutor, showing, english)
        look(tutor.corner.card)
    tutor.corner.pill.clicked.emit()
    _see(tutor, Showing.PILL, english)
    look(tutor.corner.card)
    tutor.open_window()
    look(tutor.room.window)
    for problem in PdfProblem:
        tutor.room.ask_for_course(add_course_view.PDF_PROBLEM_MESSAGES[problem])
        look(tutor.room.window)
    course = Course("bonds.pdf|1", "Bonds", ("Coupons " * 600, "Par value"), is_numbered=True)
    question = NewCard("What is a coupon?", "Interest.", "Coupons", page=1)
    tutor._notebook.add_course("Bonds", course, [question])
    tutor.open_window()
    look(tutor.room.window)
    _click(tutor.room.window, "Show the answer")
    look(tutor.room.window)
    _click(tutor.room.window, "I knew it")
    look(tutor.room.window)
    _wait_text(qt_app, tutor.room.window, "Nothing to review today")
    look(tutor.room.window)
    _click(tutor.room.window, "Delete this subject")
    look(tutor.room.window)
    _click(tutor.room.window, "Keep it")
    _look_at_the_outline(tutor, look)
    _look_at_the_learning(look)
    _click(tutor.room.window, "Practise")
    look(tutor.room.window)
    _click(tutor.room.window, "Mock oral")
    look(tutor.room.window)
    tutor.set_ai_consent(True)
    look(tutor.room.window)
    _wait_text(qt_app, tutor.room.window, "The AI usage limit is reached")
    look(tutor.room.window)
    _click(tutor.room.window, "Understand")
    _click(tutor.room.window, "Explanations")
    look(tutor.room.window)
    step = ExplanationStep("Rent", "You lend money.", "The coupon rate.", 1)
    answer = Explanation("A coupon is a rent.", (step,), "Like a flat.", is_in_course=False)
    tutor.room._exchanges.append(Exchange("What is a coupon?", answer))
    tutor.room.choose_mode(StudyMode.EXPLAIN)
    look(tutor.room.window)
    tutor.room._on_paused(20)
    look(tutor.room.window)
    words: set[str] = set()
    for text in seen:
        # Le titre de la page de test est en français.
        words.update(text.replace("Évaluer une obligation", "").lower().split())
    assert not words & _FRENCH_WORDS


def _look_at_the_outline(tutor: Tutor, look: Callable[[QWidget], None]) -> None:
    """Montre la carte et le guide à chaque étape de la lecture."""
    room = tutor.room
    ideas = tuple(Idea(f"Idea {kind}", "A text.", kind, question="Why?") for kind in IdeaKind)
    states = [
        ReadingState(0.4, 2),
        ReadingState(0.4, 2, is_running=True),
        ReadingState(0.4, 2, problem=AiProblem.OFFLINE),
        ReadingState(1, 0),
    ]
    for mode in (StudyMode.PLAN, StudyMode.MAP, StudyMode.GUIDE):
        for outline in (Outline(), Outline((Theme("Bonds", "Explain a coupon.", ideas),), 1)):
            for state in states:
                room.choose_mode(mode)
                assert room._outline_view is not None
                room._outline_view.refresh(outline, state)
                look(room.window)
    room.choose_mode(StudyMode.MAP)
    assert room._outline_view is not None
    room._outline_view.refresh(Outline((Theme("Bonds", "Explain.", ideas),), 1), states[-1])
    for name in ("Bonds", *(idea.title for idea in ideas)):
        _choose(room.window, name)
        look(room.window)
        if name == "Bonds":
            _choose(room.window, name)


def _look_at_the_learning(look: Callable[[QWidget], None]) -> None:
    """Montre le plan dans tous ses états, une leçon, et un quiz du début à la fin."""
    ideas = [Idea("Coupon", "Interest.", formula="C ; C: coupon"), Idea("Par", "The sum.")]
    theme = Theme("Bonds", "Explain a coupon.", tuple(ideas))
    for states in product(IdeaState, repeat=2):
        shown = [IdeaProgress(one, state) for one, state in zip(ideas, states, strict=True)]
        for due_cards in (0, 1, 3):
            plan = PlanView("Bonds", partial(_known_as, shown), due_cards, lambda _step: None)
            plan.show_themes([theme])
            look(plan)
    told = Lesson("A loan.", {"Coupon": IdeaLesson("You lend money.", "A rent.")}, "Like a flat.")
    look(LessonView(theme, told, lambda: None, lambda: None, is_numbered=True))
    look(PracticeChoice(lambda _mode: None))
    actions = QuizActions(*(lambda *_args: None,) * 5)
    right, wrong = Choice("Yes", is_right=True), Choice("No", confusion="You mix them up.")
    for chosen in (right, wrong):
        series = QuizSeries([QuizQuestion(ideas[0], "Why?", (right, wrong), "Because.")])
        look(QuizView(series, "Bonds", actions))
        while series.current is not None:
            series.choose(chosen)
            look(QuizView(series, "Bonds", actions))
            series.advance()
        look(QuizReport(series, "Bonds", actions))


def _known_as(ideas: Sequence[IdeaProgress], themes: Sequence[Theme]) -> list[ThemeProgress]:
    return [ThemeProgress(theme, tuple(ideas)) for theme in themes]


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_every_theme_draws_the_window(
    make_tutor: MakeTutor, qt_app: QApplication, theme: str
) -> None:
    tutor = make_tutor()
    _fill_notebook(tutor)
    tutor.open_window()
    theme_manager.set_theme(theme)
    qt_app.processEvents()
    image = tutor.room.window.grab().toImage()
    ratio = image.devicePixelRatio()
    assert tutor.room.window._card is not None
    middle = tutor.room.window._card.geometry().center()
    drawn = image.pixelColor(round(middle.x() * ratio), round((middle.y() + 100) * ratio))
    assert drawn.name().upper() == THEMES[theme].bg_card.upper()
