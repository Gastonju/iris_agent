"""Écran d'Autonomous Actions : demander, relire, confirmer, retrouver et régler."""

from __future__ import annotations

import ast
import inspect
import sys
import time as clock
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date, datetime, time
from itertools import groupby
from pathlib import Path
from typing import Any

import pytest
import shiboken6
from PySide6.QtCore import (
    QCoreApplication,
    QDate,
    QEvent,
    QMimeData,
    QObject,
    QPoint,
    QPointF,
    Qt,
    QTime,
)
from PySide6.QtGui import QFontDatabase, QHideEvent, QMouseEvent, QTextCursor, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTimeEdit,
    QWidget,
)

from modules.autonomous_actions.use_cases.ports import Reading
from shared.action_texts import (
    ALREADY_NOTED,
    CALL_PROBLEMS,
    NOT_UNDERSTOOD,
    NOTHING_TO_CHANGE,
    PARTLY_READ,
    TELL_THE_PLACE,
    title_of,
)
from shared.actions import (
    MAX_CONTACTS,
    MAX_DAYS_AHEAD,
    MAX_REQUEST_CHARS,
    MAX_SHORT_CHARS,
    MAX_TEXT_CHARS,
    Action,
    Booking,
    BookingKind,
    Contact,
    Message,
    NewEvent,
    NewTask,
    PastAction,
    StepProblem,
    StepStatus,
    Way,
    missing_fields,
)
from shared.ask_ai import PROBLEM_MESSAGES, AiProblem
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.iris_memory.entities.consent import ConsentFeature
from shared.launcher import (
    actions_ask_page,
    actions_fields,
    actions_form,
    actions_history_page,
    actions_screen,
    actions_settings_page,
    actions_step_card,
    actions_voice_zone,
)
from shared.launcher.actions_ask_page import (
    ACTIONS_AI_DESCRIPTION,
    ACTIONS_AI_TITLE,
    BLANKS,
    EXAMPLES,
)
from shared.launcher.actions_controls import TalkNeed, VoiceState
from shared.launcher.actions_screen import TABS, ActionsScreen
from shared.launcher.actions_step_card import StepCard
from shared.launcher.ai_uses import AI_USES
from shared.launcher.home_window import (
    SCREEN_ACTIONS_DETAIL,
    SCREEN_MODULES,
    SCREEN_SETTINGS,
    HomeWindow,
)
from shared.launcher.todo_page import DateButton
from shared.launcher.widgets import ToggleSwitch, scroll_area_of
from shared.module_status import ModuleStatus
from shared.task_kind import TaskKind
from shared.ui_theme.theme import DEFAULT_THEME_NAME, THEMES, theme_manager
from tests._actions import ActionsBench, let_ai_finish
from tests._actions_screen import (
    DENTIST,
    FRIDAY,
    JULIE,
    MESSAGE,
    NOW,
    TABLE,
    THOMAS,
    FakeActions,
    FakeHandsFree,
    FakeVoice,
)
from tests._portfolio import shown_button, shown_text

_LEFT = Qt.MouseButton.LeftButton
_CALL = replace(TABLE, way=Way.PHONE, phone="04 76 00 00 00")
_TO_CALL = Message("Thomas", way=Way.PHONE, phone="+33612345678")
_BOOK_BY_EMAIL = replace(TABLE, way=Way.EMAIL, email="table@example.com")
_FILM = Booking(BookingKind.CINEMA, "Dune", day=FRIDAY, time=time(20), people=2)
_EMAIL = replace(MESSAGE, way=Way.EMAIL, email="thomas@example.com")
_COPY = replace(MESSAGE, way=Way.COPY)
_HOMEWORK = NewTask("Rendre le devoir", TaskKind.HOMEWORK, FRIDAY)

Show = Callable[..., ActionsScreen]


@pytest.fixture(autouse=True)
def _no_hidden_error(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Une erreur pendant un clic n'arrête pas Qt : sans ceci, le test la laisserait passer."""
    errors: list[BaseException] = []
    monkeypatch.setattr(sys, "excepthook", lambda _kind, error, _trace: errors.append(error))
    yield
    assert errors == []


@pytest.fixture
def show(qt_app: QApplication) -> Iterator[Show]:
    """Montre l'écran dans une page qui défile, comme dans la fenêtre d'Iris."""
    del qt_app
    areas: list[QScrollArea] = []

    def _show(actions: Any, tab: str = TABS[0], *, width: int = 900) -> ActionsScreen:
        screen = ActionsScreen(theme_manager.current, actions, lambda: None, now=lambda: NOW)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(screen)
        area.resize(width, 600)
        area.show()
        area.activateWindow()
        areas.append(area)
        _settle()
        if tab != TABS[0]:
            _click(screen, tab)
        return screen

    yield _show
    for area in areas:
        area.hide()
        area.deleteLater()
    _settle()
    translator.set_language(DEFAULT_LANGUAGE)
    theme_manager.set_theme(DEFAULT_THEME_NAME)


def _settle() -> None:
    """Laisse Qt finir : morceaux remplacés, hauteurs, ordre de la touche Tab."""
    for _ in range(4):
        QApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _click(root: QWidget, text: str) -> None:
    """Un vrai clic, au milieu du premier bouton affiché qui porte ce texte."""
    QTest.mouseClick(shown_button(root, text), _LEFT)
    _settle()


def _has_button(root: QWidget, text: str) -> bool:
    return text in _button_texts(root)


def _button_texts(root: QWidget) -> list[str]:
    return [one.text() for one in root.findChildren(QPushButton) if one.isVisibleTo(root)]


def _named(root: QWidget, name: str) -> Any:
    """Ce qui est affiché sous ce nom, tel que le dit un lecteur d'écran."""
    return next(
        part
        for part in root.findChildren(QWidget)
        if part.accessibleName() == name and part.isVisibleTo(root)
    )


def _write(field: Any, text: str) -> None:
    """Remplace ce qui est écrit dans un champ, comme au clavier."""
    field.selectAll()
    if isinstance(field, QPlainTextEdit):
        field.insertPlainText(text)
    elif text:
        QTest.keyClicks(field, text)
    else:
        QTest.keyClick(field, Qt.Key.Key_Delete)
    _settle()


def _request(screen: ActionsScreen) -> Any:
    return _named(screen, "Ta demande")


def _ask(screen: ActionsScreen, text: str) -> None:
    _write(_request(screen), text)
    QTest.keyClick(_request(screen), Qt.Key.Key_Return)
    _settle()


def _cards(screen: ActionsScreen) -> list[StepCard]:
    """Les fiches affichées, de haut en bas."""
    found = [card for card in screen.findChildren(StepCard) if card.isVisibleTo(screen)]
    return sorted(found, key=lambda card: card.y())


def _is_in_view(part: QWidget) -> bool:
    """Tout est sous les yeux, ou au moins depuis le haut si l'écran est trop petit."""
    area = scroll_area_of(part)
    assert area is not None
    top, height = part.mapTo(area.viewport(), QPoint()).y(), area.viewport().height()
    return top >= 0 and (top + part.height() <= height or top < 30)


def _press_twice(button: QWidget) -> None:
    """Le second appui d'un double-clic, tombé sur le bouton qui vient de prendre la place."""
    middle = QPointF(button.rect().center())
    for kind in (QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseButtonRelease):
        press = QMouseEvent(
            kind,
            middle,
            QPointF(button.mapToGlobal(middle)),
            _LEFT,
            _LEFT,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(button, press)


def _pasted(text: str) -> QMimeData:
    copied = QMimeData()
    copied.setText(text)
    return copied


def _pick_day(root: QWidget, day: date) -> None:
    calendar = next(one for one in root.findChildren(DateButton) if one.isVisibleTo(root)).calendar
    calendar.setSelectedDate(QDate(day.year, day.month, day.day))
    calendar.clicked.emit(calendar.selectedDate())


# ─── Les onglets ───


def test_each_tab_shows_its_own_page(show: Show) -> None:
    screen = show(FakeActions())
    for title, said in zip(
        TABS, ("Que veux-tu organiser ?", "Rien pour l'instant", "Contacts"), strict=True
    ):
        _click(screen, title)
        assert [tab for tab in TABS if shown_button(screen, tab).isChecked()] == [title]
        assert said in shown_text(screen)


def test_the_open_tab_can_be_clicked_again(show: Show) -> None:
    screen = show(FakeActions())
    _write(_request(screen), "Une table")
    field = _request(screen)
    _click(screen, "Demander")
    assert shown_button(screen, "Demander").isChecked()
    assert _request(screen) is field and field.toPlainText() == "Une table"


def test_a_request_not_sent_yet_survives_the_other_tabs(show: Show) -> None:
    screen = show(FakeActions(TABLE))
    _write(_request(screen), "Et préviens Thomas")
    _click(screen, "Réglages")
    _click(screen, "Demander")
    assert _request(screen).toPlainText() == "Et préviens Thomas"


def test_the_state_of_the_module_is_always_shown(show: Show) -> None:
    actions = FakeActions()
    screen = show(actions, "Historique")
    assert "Actif" in shown_text(screen)
    actions.set_enabled(False)
    assert "En pause" in shown_text(screen) and "Actif" not in shown_text(screen)


def _screen_of(window: HomeWindow) -> ActionsScreen:
    """L'écran affiché en ce moment, et non celui d'avant."""
    _settle()
    (screen,) = window.findChildren(ActionsScreen)
    return screen


def test_it_opens_from_the_window_and_goes_back(qt_app: QApplication) -> None:
    del qt_app
    window = HomeWindow(actions=FakeActions(TABLE))
    window._navigate(SCREEN_MODULES)
    # Seul module à avoir une page dans cette fenêtre : les autres n'ont que des réglages.
    shown_button(window, "Ouvrir").click()
    assert window._active_screen == SCREEN_ACTIONS_DETAIL
    screen = _screen_of(window)
    _write(_request(screen), "Une table")
    # La fenêtre se rafraîchit toute seule : la page et le curseur ne bougent pas.
    window._refresh_live_data()
    assert _screen_of(window) is screen and _request(screen).toPlainText() == "Une table"
    shown_button(screen, "Modules").click()
    assert window._active_screen == SCREEN_MODULES


def test_a_request_waits_while_another_page_is_open(
    qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    del qt_app
    actions = FakeActions()
    window = HomeWindow(actions=actions)
    window.open_module_settings("autonomous_actions")
    _write(_request(_screen_of(window)), "Une table vendredi")
    for screen in (SCREEN_MODULES, SCREEN_SETTINGS):
        window._navigate(screen)
    window.open_module_settings("autonomous_actions")
    assert _request(_screen_of(window)).toPlainText() == "Une table vendredi"
    # Un changement de thème reconstruit la page ouverte.
    monkeypatch.setattr(theme_manager, "_current", THEMES["dark"])
    window._on_theme_changed(THEMES["dark"])
    assert _request(_screen_of(window)).toPlainText() == "Une table vendredi"
    # Envoyée, elle ne revient pas.
    _click(_screen_of(window), "Envoyer")
    actions.answer(TABLE)
    window._navigate(SCREEN_MODULES)
    window.open_module_settings("autonomous_actions")
    assert _request(_screen_of(window)).toPlainText() == ""


def test_the_window_keeps_all_that_is_said_of_the_request(qt_app: QApplication) -> None:
    """La page est refaite : l'avis reste, et une demande corrigée n'y revient pas entière."""
    del qt_app
    voice = FakeVoice()
    actions = FakeActions(voice=voice)
    window = HomeWindow(actions=actions)
    window.show()
    try:
        window.open_module_settings("autonomous_actions")
        actions.ask("Une table vendredi")
        actions.answer(problem=AiProblem.OFFLINE)
        _write(_request(_screen_of(window)), "Une table samedi")
        window._navigate(SCREEN_MODULES)
        window.open_module_settings("autonomous_actions")
        assert _request(_screen_of(window)).toPlainText() == "Une table samedi"
        voice.go(VoiceState.HEARD, "et préviens Thomas")
        _settle()
        window._on_theme_changed(theme_manager.current)
        screen = _screen_of(window)
        assert _request(screen).toPlainText() == "Une table samedi et préviens Thomas"
        assert actions_ask_page.TO_READ_AGAIN in shown_text(screen)
    finally:
        window.hide()
        window.deleteLater()


def test_typing_never_reads_the_summaries_again(
    qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chaque lettre prévient la fenêtre : relire tout l'historique la ferait traîner."""
    del qt_app
    window, reads = HomeWindow(actions=FakeActions(TABLE)), list[bool]()
    summary = window._summary
    monkeypatch.setattr(window, "_fetch_summary", lambda: (reads.append(True), summary)[1])
    window.open_module_settings("autonomous_actions")
    window._refresh_live_data()
    assert reads == []
    # En quittant la page, les bilans se remettent à jour.
    window._navigate(SCREEN_MODULES)
    assert reads == [True]
    window._refresh_live_data()
    assert reads == [True, True]


def test_a_page_opens_from_its_top(qt_app: QApplication) -> None:
    """Sinon le premier champ est hors de l'écran, et la page semble vide ou coupée."""
    del qt_app
    window = HomeWindow(actions=FakeActions(TABLE, DENTIST, MESSAGE))
    window.resize(1000, 640)
    window.show()
    try:
        window._navigate(SCREEN_MODULES)
        _settle()
        area = window._scroll_area
        assert area is not None and area.verticalScrollBar().maximum() > 0
        area.verticalScrollBar().setValue(area.verticalScrollBar().maximum())
        window.open_module_settings("autonomous_actions")
        assert _is_in_view(_request(_screen_of(window)))
        area = window._scroll_area
        assert area is not None and area.verticalScrollBar().value() == 0
        assert area.verticalScrollBar().maximum() > 0
    finally:
        window.hide()
        window.deleteLater()


# ─── Demander ───


def test_enter_sends_and_the_field_empties_once_there_are_cards(show: Show) -> None:
    actions = FakeActions()
    screen = show(actions)
    _ask(screen, "  Une table vendredi  ")
    assert actions.asked == ["Une table vendredi"]
    # Pendant l'attente, la demande reste lisible mais ne se change plus.
    assert "Iris prépare tes fiches…" in shown_text(screen)
    assert _request(screen).isReadOnly() and not shown_button(screen, "Envoyer").isEnabled()
    assert _request(screen).toPlainText() == "  Une table vendredi  "
    QTest.keyClick(_request(screen), Qt.Key.Key_Return)
    assert len(actions.asked) == 1
    actions.answer(TABLE)
    assert _request(screen).toPlainText() == "" and not _request(screen).isReadOnly()
    assert "Ta demande : « Une table vendredi »" in shown_text(screen)
    assert "Iris prépare tes fiches…" not in shown_text(screen)


def test_a_click_sends_too(show: Show) -> None:
    actions = FakeActions()
    screen = show(actions)
    _write(_request(screen), "Une table")
    _click(screen, "Envoyer")
    assert actions.asked == ["Une table"]


def test_a_request_can_take_two_lines(show: Show) -> None:
    actions = FakeActions()
    screen = show(actions)
    _write(_request(screen), "Une table vendredi,")
    QTest.keyClick(_request(screen), Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClicks(_request(screen), "et un message")
    assert actions.asked == []
    QTest.keyClick(_request(screen), Qt.Key.Key_Return)
    assert actions.asked == ["Une table vendredi,\net un message"]
    actions.answer(TABLE)
    assert _request(screen).toPlainText() == ""
    assert "Ta demande : « Une table vendredi, et un message »" in shown_text(screen)


@pytest.mark.parametrize("text", ["", "   ", "\n\n"])
def test_an_empty_request_is_not_sent(show: Show, text: str) -> None:
    actions = FakeActions()
    screen = show(actions)
    _ask(screen, text)
    # Éteint : allumé à côté du micro, il semble être ce qui envoie ce qui se dit.
    assert not shown_button(screen, "Envoyer").isEnabled()
    _click(screen, "Envoyer")
    assert actions.asked == []
    _write(_request(screen), "Une table")
    assert shown_button(screen, "Envoyer").isEnabled()


def test_a_request_never_exceeds_its_limit(show: Show) -> None:
    screen = show(FakeActions())
    field = _request(screen)
    _write(field, "a" * MAX_REQUEST_CHARS)
    field.moveCursor(field.textCursor().MoveOperation.Start)
    QTest.keyClicks(field, "b")
    assert field.toPlainText() == "a" * MAX_REQUEST_CHARS and field.textCursor().position() == 0
    # Un texte collé garde ce qui tient.
    field.selectAll()
    field.insertFromMimeData(_pasted("c" * (MAX_REQUEST_CHARS + 50)))
    assert field.toPlainText() == "c" * MAX_REQUEST_CHARS


def test_a_text_cut_short_is_said(show: Show) -> None:
    """Sans un mot, la personne enverrait un message sans sa fin."""
    screen = show(FakeActions(MESSAGE))
    end = "lettres au plus, la fin n'y est pas"
    assert end not in shown_text(screen)
    request, message = _request(screen), _named(_cards(screen)[0], "Message")
    request.insertFromMimeData(_pasted("c" * (MAX_REQUEST_CHARS + 50)))
    assert f"600 {end}" in shown_text(screen).splitlines()
    _write(request, "Une table")
    assert end not in shown_text(screen)
    message.selectAll()
    message.insertFromMimeData(_pasted("c" * (MAX_TEXT_CHARS + 1)))
    assert f"Message · 2000 {end}" in shown_text(screen).splitlines()
    _write(message, "Salut")
    assert end not in shown_text(screen)
    # Tapée une lettre de trop, elle ne s'écrit pas.
    _write(message, "a" * MAX_TEXT_CHARS)
    QTest.keyClicks(message, "b")
    assert f"Message · 2000 {end}" in shown_text(screen).splitlines()


@pytest.mark.parametrize("last", ["+33 6 12 34 56 78", "0612345678", "thomas@example.com"])
def test_a_number_is_never_pasted_in_part(show: Show, last: str) -> None:
    """Coupé par la limite, son début passerait pour un numéro entier : celui d'un autre."""
    screen = show(FakeActions())
    start = "a" * (MAX_REQUEST_CHARS - 10) + " "
    _request(screen).insertFromMimeData(_pasted(f"{start}{last} merci"))
    assert _request(screen).toPlainText() == start


@pytest.mark.parametrize("piece", ["@", "a@", "a@b ", "0 ", "a", "1@ "])
def test_a_strange_paste_never_freezes_the_window(show: Show, piece: str) -> None:
    """Une page de « @ » a bloqué Iris 47 secondes : il cherchait où finit l'adresse coupée."""
    message = _named(show(FakeActions(MESSAGE)), "Message")
    message.selectAll()
    # La limite tombe après un mot ordinaire : la fin cherchée n'est nulle part avant lui.
    word = " la suite "
    strange = (piece * MAX_TEXT_CHARS)[: MAX_TEXT_CHARS - len(word)]
    start = clock.monotonic()
    message.insertFromMimeData(_pasted(strange + word + piece * 40_000))
    assert clock.monotonic() - start < 5
    assert message.toPlainText() == strange + word


def test_waiting_can_be_stopped(show: Show) -> None:
    actions = FakeActions(TABLE)
    screen = show(actions)
    _ask(screen, "Plutôt à 21 h")
    _click(screen, "Arrêter")
    assert not actions.is_thinking
    # Rien n'en est sorti : la demande est encore là, prête à être corrigée.
    assert _request(screen).toPlainText() == "Plutôt à 21 h" and not _request(screen).isReadOnly()
    # Même effacée, elle ne monte pas au-dessus de fiches qui n'en viennent pas.
    _write(_request(screen), "")
    assert "Ta demande :" not in shown_text(screen)


@pytest.mark.parametrize("problem", list(AiProblem))
def test_a_failure_is_said_and_keeps_the_request(show: Show, problem: AiProblem) -> None:
    actions = FakeActions(TABLE)
    screen = show(actions)
    _ask(screen, "Plutôt à 21 h,\nmerci")
    actions.answer(problem=problem)
    assert PROBLEM_MESSAGES[problem] in shown_text(screen)
    assert _request(screen).toPlainText() == "Plutôt à 21 h,\nmerci"
    # Elle est dans le champ : inutile de la répéter au-dessus des fiches.
    assert "Ta demande :" not in shown_text(screen)
    # Corrigée, elle n'y monte pas non plus : ces fiches n'en viennent pas.
    _write(_request(screen), "Plutôt à 22 h")
    _click(screen, "Table")
    assert "Ta demande :" not in shown_text(screen)


def test_a_request_not_understood_says_what_iris_can_do(show: Show) -> None:
    actions = FakeActions()
    screen = show(actions)
    _ask(screen, "Quel temps fait-il ?")
    actions.answer()
    assert NOT_UNDERSTOOD in shown_text(screen)
    assert _request(screen).toPlainText() == "Quel temps fait-il ?"
    # Effacée exprès, elle ne revient pas toute seule. Et la personne s'en charge elle-même.
    _write(_request(screen), "")
    _click(screen, "Table")
    assert _request(screen).toPlainText() == "" and NOT_UNDERSTOOD not in shown_text(screen)


@pytest.mark.parametrize(
    ("action", "status", "said"),
    [
        (TABLE, StepStatus.DRAFT, NOTHING_TO_CHANGE),
        (MESSAGE, StepStatus.DRAFT, NOTHING_TO_CHANGE),
        (TABLE, StepStatus.OPENED, NOTHING_TO_CHANGE),
        (MESSAGE, StepStatus.OPENED, NOTHING_TO_CHANGE),
        # Parti, ou dans l'agenda : une demande ne le change plus.
        (MESSAGE, StepStatus.DONE, NOT_UNDERSTOOD),
        (TABLE, StepStatus.DONE, NOT_UNDERSTOOD),
        (NewTask("Lire"), StepStatus.DONE, NOT_UNDERSTOOD),
    ],
)
def test_a_request_that_changes_nothing_says_where_to_confirm(
    show: Show, action: Action, status: StepStatus, said: str
) -> None:
    """« Vas-y, confirme » : rien n'agit sans un clic, et il faut dire lequel."""
    actions = FakeActions(action)
    actions.put(1, status=status)
    screen = show(actions)
    _ask(screen, "Vas-y, confirme")
    actions.answer()
    assert [one for one in (NOT_UNDERSTOOD, NOTHING_TO_CHANGE) if one in shown_text(screen)] == [
        said
    ]
    # « Annule la table » : dans l'agenda, elle se retire à la main.
    is_noted = status is StepStatus.DONE and action is not MESSAGE
    assert (ALREADY_NOTED in shown_text(screen)) is is_noted
    assert _request(screen).toPlainText() == "Vas-y, confirme"
    # Le champ montre qu'une demande peut corriger, si c'est vrai.
    example = actions_ask_page.CORRECTION if said is NOTHING_TO_CHANGE else EXAMPLES[0]
    assert _request(screen).placeholderText() == f"Exemple : {example}"


def test_an_answer_read_in_part_says_so(show: Show) -> None:
    """Une fiche peut manquer : la personne croirait que tout est noté."""
    actions = FakeActions()
    screen = show(actions)
    _ask(screen, "Une table et deux places de cinéma")
    actions.answer(TABLE, is_partly_read=True)
    assert PARTLY_READ in shown_text(screen) and len(_cards(screen)) == 1
    assert "Ta demande : « Une table et deux places de cinéma »" in shown_text(screen)
    _come_back(screen)
    assert PARTLY_READ in shown_text(screen)
    assert not _has_button(screen, EXAMPLES[0])
    # « Annule la table, et réserve un voyage » : le dire aussi quand il ne reste aucune fiche.
    _click(screen, "Retirer")
    assert PARTLY_READ in shown_text(screen) and _has_button(screen, EXAMPLES[0])
    _ask(screen, "Et deux places de cinéma")
    assert PARTLY_READ not in shown_text(screen) and not _has_button(screen, EXAMPLES[0])


def test_nothing_is_said_ready_when_a_part_was_not_noted(show: Show) -> None:
    """« Tout est prêt » sous « Iris n'a peut-être pas tout noté » : lequel croire ?"""
    actions = FakeActions()
    screen = show(actions)
    _ask(screen, "Le dentiste et deux places de cinéma")
    actions.answer(DENTIST, is_partly_read=True)
    actions.put(1, status=StepStatus.DONE)
    assert PARTLY_READ in shown_text(screen) and "Tout est prêt" not in shown_text(screen)
    assert _has_button(screen, _HIDE_DONE)
    # Elle remplit elle-même ce qui manquait.
    _click(screen, "Cinéma")
    actions.put(2, status=StepStatus.DONE)
    assert PARTLY_READ not in shown_text(screen) and "Tout est prêt" in shown_text(screen)


def test_an_example_gives_back_what_was_typed(show: Show) -> None:
    """Un clic à côté effaçait toute la demande, sans retour."""
    screen = show(FakeActions())
    field = _request(screen)
    _write(field, "Une table pour mes vingt ans")
    _click(screen, EXAMPLES[1])
    assert field.toPlainText() == EXAMPLES[1] and field.textCursor().atEnd()
    QTest.keyClick(field, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert field.toPlainText() == "Une table pour mes vingt ans"


def test_examples_fill_the_field_without_sending(show: Show) -> None:
    actions = FakeActions()
    screen = show(actions)
    for example in EXAMPLES:
        _click(screen, example)
        assert _request(screen).toPlainText() == example
        assert shown_button(screen, "Envoyer").isEnabled()
    assert actions.asked == [] and screen.window().focusWidget() is _request(screen)
    assert _request(screen).placeholderText() == f"Exemple : {EXAMPLES[0]}"
    actions.add(TABLE)
    assert not _has_button(screen, EXAMPLES[0])
    # Une fiche attend : le champ montre qu'une demande peut aussi la corriger.
    assert _request(screen).placeholderText() == f"Exemple : {actions_ask_page.CORRECTION}"


def test_a_spoken_request_is_shown_while_iris_thinks(show: Show) -> None:
    actions = FakeActions(voice=FakeVoice())
    screen = show(actions)
    actions.ask("Une table vendredi")
    assert _request(screen).toPlainText() == "Une table vendredi"
    assert not shown_button(screen, "Parler").isEnabled()
    actions.answer(TABLE)
    assert _request(screen).toPlainText() == ""
    assert shown_button(screen, "Parler").isEnabled()


def test_a_spoken_request_leaves_what_was_typed(show: Show) -> None:
    actions = FakeActions(voice=FakeVoice())
    screen = show(actions)
    _write(_request(screen), "Et préviens Thomas")
    actions.ask("Une table vendredi")
    actions.answer(TABLE)
    assert _request(screen).toPlainText() == "Et préviens Thomas"


def _come_back(screen: ActionsScreen) -> None:
    """Change d'onglet et revient : la page est détruite, puis reconstruite."""
    _click(screen, "Réglages")
    _click(screen, "Demander")


@pytest.mark.parametrize("problem", [None, AiProblem.OFFLINE])
def test_a_spoken_request_without_an_answer_joins_what_was_typed(
    show: Show, problem: AiProblem | None
) -> None:
    """Dite et non écrite, elle ne serait plus nulle part."""
    actions = FakeActions(voice=FakeVoice())
    screen = show(actions)
    _write(_request(screen), "Et préviens Thomas")
    actions.ask("Une table vendredi")
    assert _request(screen).toPlainText() == "Et préviens Thomas"
    actions.answer(problem=problem)
    both = "Et préviens Thomas Une table vendredi"
    assert _request(screen).toPlainText() == both
    assert not _request(screen).isReadOnly() and shown_button(screen, "Envoyer").isEnabled()
    # Une seule fois, même quand la page est reconstruite, et même corrigée entre-temps.
    for text in (both, "Une table samedi", ""):
        _write(_request(screen), text)
        _come_back(screen)
        assert _request(screen).toPlainText() == text
    # Redite, elle revient encore si elle échoue encore.
    _write(_request(screen), "Et préviens Thomas")
    actions.ask("Une table vendredi")
    actions.answer(problem=problem)
    assert _request(screen).toPlainText() == both


def test_a_request_pasted_with_an_invisible_sign_is_not_written_twice(show: Show) -> None:
    """Le module peut la garder sans ce signe : c'est la même."""
    actions = FakeActions()
    screen = show(actions)
    _write(_request(screen), "Une\u200b table")
    _click(screen, "Envoyer")
    actions.request = "Une table"
    actions.answer(problem=AiProblem.OFFLINE)
    assert _request(screen).toPlainText() == "Une\u200b table"
    _click(screen, "Envoyer")
    actions.request = "Une table"
    actions.answer(TABLE)
    assert _request(screen).toPlainText() == ""


def test_a_spoken_request_that_fails_behind_another_tab_is_not_lost(show: Show) -> None:
    actions = FakeActions(voice=FakeVoice())
    screen = show(actions)
    _write(_request(screen), "Et préviens Thomas")
    actions.ask("Une table vendredi")
    _click(screen, "Réglages")
    actions.answer(problem=AiProblem.OFFLINE)
    _click(screen, "Demander")
    assert _request(screen).toPlainText() == "Et préviens Thomas Une table vendredi"
    _come_back(screen)
    assert _request(screen).toPlainText() == "Et préviens Thomas Une table vendredi"


@pytest.mark.parametrize("typed", ["Et préviens Thomas", "Et préviens Thomas "])
def test_a_spoken_request_that_is_stopped_is_not_lost(show: Show, typed: str) -> None:
    actions = FakeActions(voice=FakeVoice())
    screen = show(actions)
    _write(_request(screen), typed)
    actions.ask("Une table vendredi")
    _click(screen, "Arrêter")
    assert _request(screen).toPlainText() == "Et préviens Thomas Une table vendredi"


@pytest.mark.parametrize(("is_answered", "written"), [(True, ""), (False, "Une table")])
def test_an_answer_that_comes_behind_another_tab(
    show: Show, is_answered: bool, written: str
) -> None:
    actions = FakeActions()
    screen = show(actions)
    _ask(screen, "Une table")
    _click(screen, "Historique")
    if is_answered:
        actions.answer(TABLE)
    _click(screen, "Demander")
    assert _request(screen).toPlainText() == written
    assert _request(screen).isReadOnly() is not is_answered
    assert len(_cards(screen)) == is_answered


# ─── Sans accord, ou en pause ───


def test_without_the_ai_the_cards_still_work(show: Show) -> None:
    actions = FakeActions()
    actions.ai_consent_granted = False
    screen = show(actions)
    assert ACTIONS_AI_TITLE in shown_text(screen) and ACTIONS_AI_DESCRIPTION in shown_text(screen)
    assert not _has_button(screen, "Envoyer")
    _click(screen, "Tâche")
    assert [step.action for step in actions.steps] == [NewTask()]
    _click(screen, "Accepter")
    assert actions.ai_consent_granted and _has_button(screen, "Envoyer")
    assert len(_cards(screen)) == 1


def test_what_leaves_for_the_ai_is_said_exactly() -> None:
    """Le nom écrit dans une fiche part, une réservation ouverte aussi : seule la liste reste."""
    (sends,) = (use.sends for use in AI_USES if use.feature is ConsentFeature.CLOUD_ACTIONS)
    said = "ce que cette personne dit pendant l'appel"
    for told, heard in ((sends, "ce qu'elle entend"), (ACTIONS_AI_DESCRIPTION, said)):
        assert "ni ta liste de contacts" in told and "ni tes contacts" not in told
        assert "les fiches pas encore terminées" in told and told in _EN_TRANSLATIONS
        # Un appel mené par Iris : ce que la personne y a écrit part aussi, et ce qui s'entend.
        assert "Quand Iris téléphone" in told and "« Quoi dire »" in told and heard in told


def test_a_paused_module_offers_to_start_again(show: Show) -> None:
    actions = FakeActions(TABLE)
    screen = show(actions)
    _write(_request(screen), "Et préviens Thomas")
    actions.set_enabled(False)
    assert "Autonomous Actions est en pause" in shown_text(screen)
    assert not _has_button(screen, "Envoyer") and not _has_button(screen, "Table")
    assert _cards(screen) == []
    _click(screen, "Activer")
    assert actions.status is ModuleStatus.RUNNING and len(_cards(screen)) == 1
    assert _request(screen).toPlainText() == "Et préviens Thomas"


def test_a_pause_while_iris_thinks_gives_the_request_back(show: Show) -> None:
    actions = FakeActions()
    screen = show(actions)
    _ask(screen, "Une table vendredi")
    # En pause, le vrai module n'attend plus la réponse, et oublie la demande.
    actions.is_thinking, actions.request = False, ""
    actions.set_enabled(False)
    _click(screen, "Activer")
    assert _request(screen).toPlainText() == "Une table vendredi"


# ─── Les fiches ───


@pytest.mark.parametrize(("name", "blank"), BLANKS)
def test_a_card_can_be_filled_by_hand(show: Show, name: str, blank: Action) -> None:
    actions = FakeActions(TABLE, TABLE, TABLE)
    screen = show(actions)
    _click(screen, name)
    assert actions.steps[-1].action == blank
    card = _cards(screen)[-1]
    # Visible, et le clavier dans son premier champ.
    assert _is_in_view(card)
    focused = screen.window().focusWidget()
    assert focused is not None and card.isAncestorOf(focused)
    # Ce qui manque est demandé, montré, et rien ne se confirme.
    assert "Il me manque" in shown_text(card)
    noted = [label for label in shown_text(card).splitlines() if label.endswith("· à remplir")]
    assert len(noted) == len(missing_fields(blank, NOW))
    main = next(button for button in card.findChildren(QPushButton) if "Confirmer" in button.text())
    assert not main.isEnabled()
    QTest.mouseClick(main, _LEFT)
    assert actions.confirmed == []


def test_the_call_already_prepared_is_shown_instead_of_an_empty_one(show: Show) -> None:
    """« Appel » s'est pris pour le bouton qui appelle : il ouvrait une deuxième fiche, vide."""
    actions = FakeActions(_TO_CALL, TABLE, TABLE, TABLE)
    screen = show(actions)
    _click(screen, "Appel")
    assert [step.action for step in actions.steps] == [_TO_CALL, TABLE, TABLE, TABLE]
    assert _is_in_view(_cards(screen)[0])
    # Celle-là est partie : un autre appel se prépare.
    actions.put(1, status=StepStatus.OPENED)
    _click(screen, "Appel")
    assert actions.steps[-1].action == Message(way=Way.PHONE) and len(actions.steps) == 5


@pytest.mark.parametrize(("name", "blank"), BLANKS)
def test_an_empty_card_is_not_opened_twice(show: Show, name: str, blank: Action) -> None:
    actions = FakeActions()
    screen = show(actions)
    _click(screen, name)
    _click(screen, name)
    assert [step.action for step in actions.steps] == [blank]


@pytest.mark.parametrize(
    ("action", "name", "typed", "expected"),
    [
        (TABLE, "Restaurant", "Chez Ada", replace(TABLE, place="Chez Ada")),
        (TABLE, "Ville", " Lyon ", replace(TABLE, city="Lyon")),
        (TABLE, "Personnes", "12", replace(TABLE, people=12)),
        (TABLE, "Personnes", "", replace(TABLE, people=None)),
        # Hors des limites, le nombre reste affiché, et la fiche dit pourquoi elle attend.
        *((TABLE, "Personnes", str(n), replace(TABLE, people=n)) for n in (0, 60)),
        *(
            (one, "Souhait", "En terrasse", replace(one, what="En terrasse"))
            for one in (TABLE, _CALL, _BOOK_BY_EMAIL)
        ),
        (_CALL, "Numéro de téléphone", "01 42 34 56 78", replace(_CALL, phone="01 42 34 56 78")),
        # Sans un seul chiffre, il n'y a rien à appeler.
        (_CALL, "Numéro de téléphone", "abc", replace(_CALL, phone="")),
        (_BOOK_BY_EMAIL, "Adresse e-mail", " a@b.fr ", replace(_BOOK_BY_EMAIL, email="a@b.fr")),
        (_FILM, "Film", "Alien", replace(_FILM, what="Alien")),
        (_FILM, "Cinéma", "Le Club", replace(_FILM, place="Le Club")),
        (
            Booking(BookingKind.OTHER),
            "Ce que tu réserves",
            "Coupe",
            Booking(BookingKind.OTHER, "Coupe"),
        ),
        (MESSAGE, "Message", "Salut\nà vendredi", replace(MESSAGE, text="Salut\nà vendredi")),
        (
            MESSAGE,
            "Numéro de téléphone",
            "+44 20 7946 0958",
            replace(MESSAGE, phone="+442079460958"),
        ),
        (_TO_CALL, "Quoi dire", "S'il\nvient", replace(_TO_CALL, to_say="S'il vient")),
        (_EMAIL, "Objet", "Vendredi", replace(_EMAIL, subject="Vendredi")),
        (_EMAIL, "Adresse e-mail", "", replace(_EMAIL, email="")),
        # Mal recopié, un numéro reste tel quel : sans sa lettre, il serait celui d'un autre.
        *(
            (MESSAGE, "Numéro de téléphone", typed, replace(MESSAGE, phone=typed))
            for typed in ("+33 6 12 34 56 7O", "O6 12 34 56 78")
        ),
        (DENTIST, "Titre", "Dentiste\nde Julie", replace(DENTIST, title="Dentiste de Julie")),
        (DENTIST, "Lieu", "Lyon", replace(DENTIST, place="Lyon")),
        (_HOMEWORK, "Titre", "Lire", replace(_HOMEWORK, title="Lire")),
    ],
)
def test_each_field_changes_its_own_line(
    show: Show, action: Action, name: str, typed: str, expected: Action
) -> None:
    actions = FakeActions(action)
    screen = show(actions)
    _write(_named(screen, name), typed)
    assert actions.steps[0].action == expected


def test_a_pasted_number_or_address_loses_what_is_not_seen() -> None:
    """WhatsApp et Excel l'entourent de signes invisibles."""
    assert actions_fields.message_phone("\u202a+33 6 12 34 56 78\u202c") == "+33612345678"
    assert actions_fields.message_phone("\u202a+33 6 12 34 56 7O\u202c") == "+33 6 12 34 56 7O"
    assert actions_fields.message_email("\u200bthomas @example.com ") == "thomas@example.com"


def test_a_text_never_exceeds_its_limit(show: Show) -> None:
    actions = FakeActions(TABLE, _EMAIL)
    screen = show(actions)
    table, message = _cards(screen)
    for root, name, limit in (
        (table, "Ville", MAX_SHORT_CHARS),
        (message, "Message", MAX_TEXT_CHARS),
    ):
        field = _named(root, name)
        _write(field, "a" * limit)
        cursor = field.textCursor()
        cursor.setPosition(limit // 2)
        field.setTextCursor(cursor)
        QTest.keyClicks(field, "b")
        assert field.toPlainText() == "a" * limit
        assert field.textCursor().position() == limit // 2


@pytest.mark.parametrize("has_keyboard", [False, True])
def test_a_day_is_chosen_in_a_calendar(show: Show, has_keyboard: bool) -> None:
    actions = FakeActions(Booking(BookingKind.TABLE))
    screen = show(actions)
    button = next(one for one in screen.findChildren(DateButton) if one.isVisibleTo(screen))
    assert button.text() == "Choisir le jour"
    _click(screen, "Choisir le jour")
    button.calendar.setSelectedDate(QDate(2027, 1, 1))
    chosen = button.calendar.activated if has_keyboard else button.calendar.clicked
    chosen.emit(QDate(2027, 1, 1))
    assert actions.steps[0].action == Booking(BookingKind.TABLE, day=FRIDAY)
    assert "2027" in button.text() and not button.calendar.isVisible()
    # Au-delà, le calendrier d'Iris ne garderait pas l'évènement.
    assert button.calendar.maximumDate() == QDate.currentDate().addDays(MAX_DAYS_AHEAD)


@pytest.mark.parametrize(
    ("action", "usual"), [(Booking(BookingKind.TABLE), time(20)), (NewEvent(), time(9))]
)
def test_an_hour_starts_from_a_usual_one(show: Show, action: Any, usual: time) -> None:
    actions = FakeActions(action)
    screen = show(actions)
    _click(screen, "Choisir l'heure")
    assert actions.steps[0].action == replace(action, time=usual)
    clock = screen.window().focusWidget()
    assert clock is _named(screen, "Heure").findChild(type(clock))
    clock.setTime(QTime(21, 15))
    assert actions.steps[0].action == replace(action, time=time(21, 15))


def test_scrolling_over_the_hour_does_not_change_it(show: Show) -> None:
    actions = FakeActions(TABLE)
    screen = show(actions)
    clock = _named(screen, "Heure").findChildren(QWidget)
    turn = QWheelEvent(
        QPointF(5, 5),
        QPointF(5, 5),
        QPoint(),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    for part in clock:
        QApplication.sendEvent(part, turn)
    assert actions.changes == [] and actions.steps[0].action == TABLE


def test_an_event_can_last_all_day(show: Show) -> None:
    actions = FakeActions(DENTIST)
    screen = show(actions)
    assert _has_button(screen, "1 h  ▾")
    menu = shown_button(screen, "1 h  ▾").findChild(QMenu)
    next(one for one in menu.actions() if one.text() == "1 h 30").trigger()
    assert actions.steps[0].action == replace(DENTIST, minutes=90)
    _click(screen, "Toute la journée")
    assert actions.steps[0].action == replace(DENTIST, minutes=90, time=None)
    # Sans heure, une durée n'aurait pas de sens.
    assert not _has_button(screen, "1 h 30  ▾") and _has_button(screen, "Choisir l'heure")


def test_a_task_may_have_no_date(show: Show) -> None:
    actions = FakeActions(NewTask("Rendre le devoir"))
    screen = show(actions)
    assert not _has_button(screen, "Sans date")
    _pick_day(screen, FRIDAY)
    _click(screen, "Examen")
    assert actions.steps[0].action == NewTask("Rendre le devoir", TaskKind.EXAM, FRIDAY)
    _click(screen, "Sans date")
    assert actions.steps[0].action == NewTask("Rendre le devoir", TaskKind.EXAM)


def test_the_number_and_the_address_follow_the_way(show: Show) -> None:
    actions = FakeActions(TABLE)
    screen = show(actions)
    names = ("Numéro de téléphone", "Adresse e-mail")
    for way, shown in (("Par téléphone", names[0]), ("Par e-mail", names[1]), ("En ligne", "")):
        _click(screen, way)
        said = shown_text(_cards(screen)[0])
        assert [name for name in names if name in said] == ([shown] if shown else [])
    assert actions.steps[0].action == TABLE


def test_another_field_never_rewrites_a_text(show: Show) -> None:
    """Un champ de Qt rend une espace ordinaire à la place d'une insécable."""
    text = "Rendez-vous à 20\u202fh\u00a0?"
    actions = FakeActions(replace(MESSAGE, text=text))
    screen = show(actions)
    _click(screen, "À copier")
    assert actions.steps[0].action == replace(MESSAGE, text=text, way=Way.COPY)


@pytest.mark.parametrize(
    ("action", "said"),
    [
        (replace(TABLE, day=date(2026, 12, 28)), "Jour · déjà passé"),
        (replace(TABLE, day=NOW.date(), time=time(17)), "Heure · déjà passée"),
        (replace(TABLE, people=0), "Personnes · de 1 à 50"),
        (replace(TABLE, people=60), "Personnes · de 1 à 50"),
        (replace(_HOMEWORK, due=date(2026, 12, 1)), "Pour le · déjà passé"),
        *(
            (
                replace(MESSAGE, phone=phone),
                "Numéro de téléphone · à vérifier, comme +33 6 12 34 56 78",
            )
            for phone in ("612345678", "+33 6 12 34 56 7O", "+3361234567")
        ),
        # Écrite ainsi, elle partirait sans destinataire.
        *(
            (action, "Adresse e-mail · à vérifier, comme prenom@exemple.fr")
            for action in (
                replace(_EMAIL, email="thomas@exemple"),
                replace(_BOOK_BY_EMAIL, email="table@"),
            )
        ),
    ],
)
def test_a_wrong_value_says_why(show: Show, action: Action, said: str) -> None:
    screen = show(FakeActions(action))
    assert said in shown_text(screen)
    assert not next(
        button for button in screen.findChildren(QPushButton) if "Confirmer" in button.text()
    ).isEnabled()


def test_a_missing_field_stops_being_shown_once_filled(show: Show) -> None:
    actions = FakeActions(replace(TABLE, people=None))
    screen = show(actions)
    assert "Il me manque le nombre de personnes." in shown_text(screen)
    assert _named(screen, "Personnes").property("isMissing") is True
    _write(_named(screen, "Personnes"), "4")
    assert "Il me manque" not in shown_text(screen) and "à remplir" not in shown_text(screen)
    assert _named(screen, "Personnes").property("isMissing") is False
    _click(screen, "Confirmer et ouvrir Google Maps")
    assert actions.confirmed == [replace(TABLE, people=4)]


# ─── Confirmer ───


@pytest.mark.parametrize(
    ("action", "button", "outcome"),
    [
        (
            TABLE,
            "Confirmer et ouvrir Google Maps",
            "Ouvre Google Maps dans ton navigateur. Tu réserves toi-même.",
        ),
        (
            _FILM,
            "Confirmer et ouvrir Google",
            "Ouvre une recherche Google dans ton navigateur. Tu réserves toi-même.",
        ),
        (
            _CALL,
            "Confirmer et voir quoi dire",
            "Montre le numéro et ce qu'il faut dire. C'est toi qui appelles.",
        ),
        (
            _BOOK_BY_EMAIL,
            "Confirmer et ouvrir l'e-mail",
            "Prépare la demande dans ton appli de mail. Tu appuies sur Envoyer.",
        ),
        (
            DENTIST,
            "Confirmer et ajouter à l'agenda",
            "Ajoute l'évènement à l'agenda d'Iris, et à ton compte en ligne s'il est relié.",
        ),
        # Datée, elle part aussi dans le compte en ligne.
        (
            _HOMEWORK,
            "Confirmer et noter la tâche",
            "Ajoute la tâche à « À faire », et à ton agenda en ligne s'il est relié.",
        ),
        (
            replace(_HOMEWORK, due=None),
            "Confirmer et noter la tâche",
            "Ajoute la tâche à « À faire ».",
        ),
        # Le texte est dans l'adresse : il est chez WhatsApp dès ce clic.
        (
            MESSAGE,
            "Confirmer et ouvrir WhatsApp",
            "Ouvre wa.me, le site de WhatsApp, avec ton message déjà écrit. Tu appuies sur "
            "Envoyer.",
        ),
        (
            replace(MESSAGE, phone=""),
            "Confirmer et ouvrir WhatsApp",
            "Ouvre wa.me, le site de WhatsApp, avec ton message déjà écrit. Tu choisis à qui "
            "l'envoyer, puis tu appuies sur Envoyer.",
        ),
        (
            _EMAIL,
            "Confirmer et ouvrir l'e-mail",
            "Prépare le message dans ton appli de mail. Tu appuies sur Envoyer.",
        ),
        (
            replace(_EMAIL, email=""),
            "Confirmer et ouvrir l'e-mail",
            "Prépare le message dans ton appli de mail. Tu choisis à qui l'envoyer, puis tu "
            "appuies sur Envoyer.",
        ),
        (
            _TO_CALL,
            "Confirmer et appeler",
            "Appelle avec ton téléphone, par l'appli d'appels de ton PC, comme « Mobile connecté » "
            "sous Windows. C'est toi qui parles.",
        ),
        (
            replace(_TO_CALL, to_say="Demander s'il vient"),
            "Confirmer : Iris appelle",
            "Iris appelle avec ton téléphone, dit ton nom et que c'est une IA, puis parle à ta "
            "place. Ce qu'elle entend est transformé en texte sur ton PC, puis envoyé à l'IA "
            "(Groq). L'appel n'est pas enregistré. Tu peux reprendre la main à tout moment.",
        ),
        (_COPY, "Confirmer et copier le texte", "Copie le message. Tu le colles où tu veux."),
    ],
)
def test_the_card_says_what_a_click_will_do(
    show: Show, action: Action, button: str, outcome: str
) -> None:
    actions = FakeActions(action)
    screen = show(actions)
    assert outcome in shown_text(screen).splitlines()
    _click(screen, button)
    # Exactement ce qui est affiché.
    assert actions.confirmed == [action]


_IRIS_TALKS = replace(_TO_CALL, to_say="Demander s'il vient")


def test_what_to_say_is_only_asked_for_a_call(show: Show) -> None:
    """Et seulement là où Iris sait parler dans un appel."""
    for action, can_talk, is_shown in (
        (_TO_CALL, True, True),
        (_TO_CALL, False, False),
        (MESSAGE, True, False),
    ):
        actions = FakeActions(action)
        actions.can_talk = can_talk
        shown = shown_text(show(actions)).splitlines()
        assert ("Quoi dire" in shown) is is_shown
    # Ailleurs, un appel reste un appel : la personne parle.
    actions = FakeActions(_IRIS_TALKS)
    actions.can_talk = False
    assert shown_button(show(actions), "Confirmer et appeler").isEnabled()


def test_the_language_of_a_call_is_the_one_of_iris_until_another_is_chosen(show: Show) -> None:
    actions = FakeActions(_IRIS_TALKS)
    screen = show(actions)
    assert shown_button(screen, "Français").isChecked()
    _click(screen, "English")
    assert actions.steps[0].action == replace(_IRIS_TALKS, language="en")
    assert shown_button(screen, "English").isChecked()
    assert not shown_button(screen, "Français").isChecked()
    # Une fiche refaite montre le choix, et non la langue d'Iris.
    assert shown_button(show(actions), "English").isChecked()


def test_the_language_is_only_asked_when_iris_talks(show: Show) -> None:
    screen = show(FakeActions(_TO_CALL))
    assert "Langue de l'appel" not in shown_text(screen)
    _write(_named(screen, "Quoi dire"), "Demander s'il vient")
    assert "Langue de l'appel" in shown_text(screen)
    _write(_named(screen, "Quoi dire"), "")
    assert "Langue de l'appel" not in shown_text(screen)


@pytest.mark.parametrize("need", [TalkNeed.PHONE, TalkNeed.HEADSET, TalkNeed.MICROPHONE])
def test_the_card_sees_what_changes_outside_iris(
    show: Show, monkeypatch: pytest.MonkeyPatch, need: TalkNeed
) -> None:
    """Un casque s'éteint, un micro se rouvre, sans que le module le sache."""
    monkeypatch.setattr(actions_step_card, "_LOOK_AGAIN_MS", 1)
    actions = FakeActions(_IRIS_TALKS)
    actions.need = need
    screen = show(actions)
    button = shown_button(screen, "Confirmer : Iris appelle")
    assert not button.isEnabled()
    actions.need = None
    QTest.qWait(50)
    assert button.isEnabled() and actions_step_card.NEED_TEXTS[need] not in shown_text(screen)


def test_a_headset_connected_just_before_the_click_is_the_only_reason(show: Show) -> None:
    actions = FakeActions(_IRIS_TALKS)
    screen = show(actions)
    button = shown_button(screen, "Confirmer : Iris appelle")
    actions.need = TalkNeed.HEADSET
    button.click()
    text = shown_text(screen)
    assert actions_step_card.NEED_TEXTS[TalkNeed.HEADSET] in text
    assert "venait de changer" not in text


@pytest.mark.parametrize("need", list(TalkNeed))
def test_the_card_says_what_iris_needs_to_talk(show: Show, need: TalkNeed) -> None:
    actions = FakeActions(_IRIS_TALKS)
    actions.need = need
    screen = show(actions)
    assert not shown_button(screen, "Confirmer : Iris appelle").isEnabled()
    text = shown_text(screen)
    assert actions_step_card.NEED_TEXTS[need] in text
    # Une seule chose à lire : ce qu'il faut faire d'abord.
    assert "Tu peux reprendre la main" not in text
    assert ("efface « Quoi dire »" in text) is (need is not TalkNeed.BUSY)
    # Réglé ailleurs : la fiche le remarque sans qu'on y touche.
    actions.need = None
    actions.changed.emit()
    assert shown_button(screen, "Confirmer : Iris appelle").isEnabled()


def test_a_normal_call_only_waits_for_the_line(show: Show) -> None:
    actions = FakeActions(_TO_CALL)
    actions.need = TalkNeed.PHONE
    screen = show(actions)
    assert shown_button(screen, "Confirmer et appeler").isEnabled()
    actions.need = TalkNeed.BUSY
    actions.changed.emit()
    assert not shown_button(screen, "Confirmer et appeler").isEnabled()


@pytest.mark.parametrize("action", [_TO_CALL, _CALL], ids=["appel", "réservation"])
def test_a_second_call_waits_for_the_one_of_iris(show: Show, action: Action) -> None:
    actions = FakeActions(action)
    screen = show(actions)
    actions.put(1, status=StepStatus.OPENED)
    busy = actions_step_card.NEED_TEXTS[TalkNeed.BUSY]
    name = "Appeler à nouveau" if isinstance(action, Message) else "Appeler le 0476000000"
    assert shown_button(screen, name).isEnabled() and busy not in shown_text(screen)
    actions.need = TalkNeed.BUSY
    actions.changed.emit()
    assert not shown_button(screen, name).isEnabled() and busy in shown_text(screen)


def test_the_card_follows_a_call_led_by_iris(show: Show) -> None:
    actions = FakeActions(_IRIS_TALKS)
    screen = show(actions)
    actions.put(1, status=StepStatus.WORKING)
    assert "Iris s'occupe de l'appel." in shown_text(screen)
    actions.put(1, status=StepStatus.DONE, result="Il vient à 20 h.")
    assert "Il vient à 20 h." in shown_text(screen)
    # La personne a repris la main : Iris n'a rien à rapporter.
    actions.put(1, result="")
    assert "C'est fait." in shown_text(screen)


@pytest.mark.parametrize("problem", list(CALL_PROBLEMS))
def test_a_failed_call_says_why_and_can_be_tried_again(show: Show, problem: StepProblem) -> None:
    actions = FakeActions(_IRIS_TALKS)
    screen = show(actions)
    actions.put(1, problem=problem)
    assert CALL_PROBLEMS[problem] in shown_text(screen)
    assert shown_button(screen, "Confirmer : Iris appelle").isEnabled()


def test_nothing_is_promised_before_a_way_is_chosen(show: Show) -> None:
    screen = show(FakeActions(replace(MESSAGE, way=None)))
    assert not shown_button(screen, "Confirmer").isEnabled()
    assert "Il me manque le moyen d'envoi." in shown_text(screen)


def test_a_refusal_is_shown_with_the_card_of_the_module(show: Show) -> None:
    actions = FakeActions(TABLE)
    screen = show(actions)
    # La fiche change pendant le clic : la personne n'a pas vu celle-ci.
    actions.on_confirm = lambda: actions.put(1, action=replace(TABLE, people=9))
    _click(screen, "Confirmer et ouvrir Google Maps")
    assert actions.confirmed == []
    assert "Rien n'a été fait : la fiche venait de changer." in shown_text(screen)
    assert _named(screen, "Personnes").text() == "9"
    actions.on_confirm = lambda: None
    _write(_named(screen, "Personnes"), "8")
    assert "Rien n'a été fait" not in shown_text(screen)
    _click(screen, "Confirmer et ouvrir Google Maps")
    assert actions.confirmed == [replace(TABLE, people=8)]


def test_a_refusal_gives_way_to_what_the_card_says_next(show: Show) -> None:
    actions = FakeActions(TABLE)
    screen = show(actions)
    # Il manque quelque chose : c'est cela qu'il faut lire.
    actions.on_confirm = lambda: actions.put(1, action=replace(TABLE, people=None))
    _click(screen, "Confirmer et ouvrir Google Maps")
    assert "Il me manque le nombre de personnes." in shown_text(screen)
    assert "Rien n'a été fait" not in shown_text(screen)
    # Corrigée depuis par Iris, la fiche n'est plus celle qui a été refusée.
    actions.put(1, action=replace(TABLE, people=4), is_corrected=True)
    assert _CHANGED in shown_text(screen) and "Rien n'a été fait" not in shown_text(screen)


def test_only_what_is_shown_can_be_confirmed(show: Show, monkeypatch: pytest.MonkeyPatch) -> None:
    """Un changement que le module n'a pas pris ne lance pas la fiche d'avant."""
    actions = FakeActions(TABLE)
    screen = show(actions)
    monkeypatch.setattr(actions, "change", lambda *_: None)
    _write(_named(screen, "Personnes"), "9")
    _click(screen, "Confirmer et ouvrir Google Maps")
    assert actions.confirmed == []
    assert "Rien n'a été fait" in shown_text(screen)
    assert _named(screen, "Personnes").text() == "2"


@pytest.mark.parametrize("is_agreed", [True, False])
def test_confirming_may_close_the_screen(show: Show, is_agreed: bool) -> None:
    """Ouvrir une appli laisse passer d'autres évènements, comme un changement de langue."""
    actions = FakeActions(TABLE)
    screen = show(actions)

    def close() -> None:
        if not is_agreed:
            actions.steps = ()
        screen.deleteLater()
        QCoreApplication.sendPostedEvents(screen, QEvent.Type.DeferredDelete)

    actions.on_confirm = close
    QTest.mouseClick(shown_button(screen, "Confirmer et ouvrir Google Maps"), _LEFT)
    assert not shiboken6.isValid(screen)
    assert actions.confirmed == ([TABLE] if is_agreed else [])


@pytest.mark.parametrize(
    ("problem", "said"),
    [
        (StepProblem.NOT_OPENED, "Choisis un autre moyen, ou réessaie."),
        (StepProblem.NOT_SAVED, "Vérifie qu'il reste de la place sur ton disque, puis réessaie."),
    ],
)
def test_an_attempt_that_failed_can_be_tried_again(
    show: Show, problem: StepProblem, said: str
) -> None:
    actions = FakeActions(TABLE)
    screen = show(actions)
    field = _named(screen, "Restaurant")
    actions.put(1, problem=problem)
    assert said in shown_text(screen) and _named(screen, "Restaurant") is field
    assert shown_button(screen, "Confirmer et ouvrir Google Maps").isEnabled()


def test_a_card_can_be_removed(show: Show) -> None:
    actions = FakeActions(TABLE, MESSAGE)
    screen = show(actions)
    _click(_cards(screen)[0], "Retirer")
    assert actions.calls == [("drop", 1)] and actions.confirmed == []
    assert [step.action for step in actions.steps] == [MESSAGE] and len(_cards(screen)) == 1
    # Un doigt glisse : tout ce qui était rempli revient, à sa place.
    assert "Retiré : Table : La Table d'Ada" in shown_text(screen)
    _click(screen, "Remettre")
    assert [step.action for step in actions.steps] == [TABLE, MESSAGE]
    assert "Retiré :" not in shown_text(screen)


@pytest.mark.parametrize(("count", "place"), [(1, 0), (4, 0), (4, 1), (4, 3)])
def test_a_removed_card_comes_back_from_where_it_was(show: Show, count: int, place: int) -> None:
    """Dit tout en bas de la page, personne ne verrait qu'elle peut revenir."""
    actions = FakeActions(*(TABLE, MESSAGE, DENTIST, TABLE)[:count])
    screen = show(actions)
    cards = _cards(screen)
    remove, area = shown_button(cards.pop(place), "Retirer"), scroll_area_of(screen)
    assert area is not None
    # Le bouton touche le haut de l'écran : le début de la fiche est déjà plus haut.
    area.verticalScrollBar().setValue(remove.mapTo(screen, QPoint()).y())
    QTest.mouseClick(remove, _LEFT)
    _settle()
    line = shown_button(screen, "Remettre").parentWidget()
    assert _is_in_view(line)
    parts = [*cards[:place], line, *cards[place:]]
    assert sorted(parts, key=lambda part: part.y()) == parts
    # La touche Tab la trouve au même endroit.
    reached = [part for stop in _tab_through(screen) for part in parts if part.isAncestorOf(stop)]
    assert [part for part, _stops in groupby(reached)] == parts
    # Une page refaite s'ouvre par le haut, et ne redescend pas jusqu'à elle.
    _come_back(screen)
    assert area.verticalScrollBar().value() == 0 and _has_button(screen, "Remettre")
    _click(screen, "Remettre")
    assert [step.id for step in actions.steps] == list(range(1, count + 1))
    assert len(_cards(screen)) == count and not _has_button(screen, "Remettre")


def test_two_removed_cards_are_said_where_the_first_one_was(show: Show) -> None:
    actions = FakeActions(TABLE, MESSAGE, DENTIST, _HOMEWORK)
    screen = show(actions)
    _ask(screen, "Annule la table et le dentiste")
    actions.answer(corrected={1: None, 3: None})
    _settle()
    line, cards = shown_button(screen, "Remettre").parentWidget(), _cards(screen)
    assert line.y() < cards[0].y() < cards[1].y()
    _click(screen, "Remettre")
    assert [step.id for step in actions.steps] == [1, 2, 3, 4]


def test_a_new_card_goes_after_the_others_and_not_after_the_removed_one(show: Show) -> None:
    actions = FakeActions(TABLE, MESSAGE)
    screen = show(actions)
    _ask(screen, "Annule la table, et note le dentiste")
    actions.answer(DENTIST, _HOMEWORK, corrected={1: None})
    _settle()
    titles = [title_of(action) for action in (MESSAGE, DENTIST, _HOMEWORK)]
    assert [card.accessibleName() for card in _cards(screen)] == titles
    assert shown_button(screen, "Remettre").parentWidget().y() < _cards(screen)[0].y()


def test_putting_away_what_is_done_keeps_what_can_come_back(show: Show) -> None:
    actions = FakeActions(TABLE, DENTIST, _HOMEWORK, MESSAGE)
    for step_id in (2, 3):
        actions.put(step_id, status=StepStatus.DONE)
    screen = show(actions)
    _click(_cards(screen)[0], "Retirer")
    for text in ("Masquer", _HIDE_DONE):
        _click(screen, text)
        assert "Retiré : Table : La Table d'Ada" in shown_text(screen)
    _click(screen, "Remettre")
    assert [step.action for step in actions.steps] == [TABLE, MESSAGE]


def test_a_booking_removed_after_its_page_opened_asks_to_tell_the_place(show: Show) -> None:
    """Iris n'annule rien là-bas : la personne croirait la table rendue."""
    actions = FakeActions(TABLE, TABLE, MESSAGE)
    for opened in (2, 3):
        actions.put(opened, status=StepStatus.OPENED)
    screen = show(actions)
    for place, title, is_told in ((2, MESSAGE, False), (0, TABLE, False), (0, TABLE, True)):
        _click(_cards(screen)[place], "Retirer")
        assert f"Retiré : {title_of(title)}" in shown_text(screen)
        assert (TELL_THE_PLACE in shown_text(screen)) is is_told


def test_the_second_press_of_a_double_click_is_ignored(show: Show) -> None:
    """« C'est réservé » prend la place de « Confirmer » sous la souris."""
    actions = FakeActions(TABLE, voice=FakeVoice())
    screen = show(actions)
    _click(screen, "Confirmer et ouvrir Google Maps")
    _press_twice(shown_button(screen, "C'est réservé"))
    assert actions.calls == []
    # « Terminer et envoyer » prend celle de « Parler » : rien ne serait entendu.
    _click(screen, "Parler")
    _press_twice(shown_button(screen, "Terminer et envoyer"))
    assert actions.voice is not None and actions.voice.calls == ["listen"]
    _click(screen, "C'est réservé")
    assert actions.calls == [("finish", 1)]


# ─── Une fois confirmée ───


@pytest.mark.parametrize(
    ("action", "said", "finish"),
    [
        (TABLE, "La page est ouverte dans ton navigateur.", "C'est réservé"),
        (_CALL, "Appelle ce numéro.", "C'est réservé"),
        (_BOOK_BY_EMAIL, "La demande est prête dans ton appli de mail.", "C'est réservé"),
        (MESSAGE, "Le message est prêt dans WhatsApp.", "C'est envoyé"),
        (_EMAIL, "Le message est prêt dans ton appli de mail.", "C'est envoyé"),
        (_TO_CALL, "Ton appli d'appels s'ouvre et l'appel part.", "C'est fait"),
    ],
)
def test_an_opened_action_waits_for_the_person(
    show: Show, action: Action, said: str, finish: str
) -> None:
    actions = FakeActions(action)
    actions.put(1, status=StepStatus.OPENED)
    screen = show(actions)
    assert said in shown_text(screen)
    # Au restaurant, l'appel n'est pas encore parti : le bouton dit quel numéro il compose.
    again = {_CALL: "Appeler le 0476000000", _TO_CALL: "Appeler à nouveau"}
    _click(screen, again.get(action, "Ouvrir à nouveau"))
    assert actions.calls.pop() == ("open_again", 1)
    _click(screen, finish)
    assert actions.calls == [("finish", 1)] and actions.steps[0].status is StepStatus.DONE


def test_a_call_shows_the_number_and_what_to_say(show: Show) -> None:
    actions = FakeActions(_CALL)
    actions.booking_name = "Martin"
    actions.put(1, status=StepStatus.OPENED)
    said = shown_text(show(actions))
    assert "04 76 00 00 00" in said.splitlines()
    assert "Je voudrais réserver une table pour 2 personnes" in said
    assert "La réservation est au nom de Martin." in said


def test_a_number_that_cannot_be_dialed_has_no_button(show: Show) -> None:
    """Deux numéros dans la case : la personne compose elle-même celui qu'elle veut."""
    actions = FakeActions(replace(_CALL, phone="04 76 00 00 00 / 06 12 34 56 78"))
    actions.put(1, status=StepStatus.OPENED)
    screen = show(actions)
    assert _has_button(screen, "C'est réservé")
    assert not [text for text in _button_texts(screen) if text.startswith("Appeler")]


@pytest.mark.parametrize("action", [_CALL, _TO_CALL])
def test_without_an_app_to_call_the_number_stays_on_screen(show: Show, action: Action) -> None:
    actions = FakeActions(action)
    actions.put(1, status=StepStatus.OPENED, problem=StepProblem.NOT_OPENED)
    said = shown_text(show(actions))
    assert "ce PC n'a pas trouvé d'appli pour appeler. Compose le numéro sur ton téléphone." in said
    assert "s'ouvre avec ce numéro" not in said
    assert isinstance(action, Booking | Message) and action.phone in said.splitlines()


def test_nothing_opened_is_said_first(show: Show) -> None:
    actions = FakeActions(MESSAGE)
    actions.put(1, status=StepStatus.OPENED, problem=StepProblem.NOT_OPENED)
    screen = show(actions)
    assert "Rien ne s'est ouvert" in shown_text(screen)
    assert "Le message est prêt" not in shown_text(screen)
    assert _button_texts(_cards(screen)[0]) == ["Ouvrir à nouveau", "C'est envoyé", "Retirer"]


def test_a_page_that_does_not_open_again_is_said(show: Show) -> None:
    actions = FakeActions(TABLE)
    actions.put(1, status=StepStatus.OPENED)
    screen = show(actions)
    actions.put(1, problem=StepProblem.NOT_OPENED)
    assert "Rien ne s'est ouvert" in shown_text(screen)
    actions.put(1, problem=None)
    assert "Rien ne s'est ouvert" not in shown_text(screen)
    assert "La page est ouverte dans ton navigateur." in shown_text(screen)


def test_the_booked_hour_can_be_corrected(show: Show) -> None:
    """Le restaurant n'avait plus de place à 20 h : l'agenda ne doit pas garder 20 h."""
    actions = FakeActions(_CALL)
    actions.put(1, status=StepStatus.OPENED)
    screen = show(actions)
    (card,) = _cards(screen)
    assert "corrige la fiche, puis clique sur « C'est réservé »" in shown_text(card)
    assert "vendredi 1er janvier 2027 à 20:00" in shown_text(card)
    hour = _named(card, "Heure").findChild(QTimeEdit)
    hour.setTime(QTime(21, 15))
    _pick_day(card, date(2027, 1, 2))
    _settle()
    assert actions.steps[0].action == replace(_CALL, day=date(2027, 1, 2), time=time(21, 15))
    # Le même champ sous les doigts, et ce qu'il faut dire suit.
    assert _named(card, "Heure").findChild(QTimeEdit) is hour
    said = shown_text(card)
    assert "20:00" not in said and "Je voudrais réserver une table pour 2 personnes" in said
    assert said.count("samedi 2 janvier 2027 à 21:15") == 2
    _click(card, "C'est réservé")
    assert actions.calls == [("finish", 1)]


def _cell_names(card: QWidget) -> list[str]:
    """Les champs affichés, de haut en bas puis de gauche à droite."""
    cells = [cell for cell in card.findChildren(actions_fields.Cell) if cell.isVisibleTo(card)]
    cells.sort(key=lambda cell: (cell.mapTo(card, QPoint()).y(), cell.x()))
    return [cell.field.accessibleName() for cell in cells]


@pytest.mark.parametrize(
    ("action", "names", "changes"),
    [
        (
            Booking(BookingKind.CINEMA, day=FRIDAY, people=2),
            ["Film", "Cinéma", "Jour", "Heure"],
            {"Film": ("what", "Dune"), "Cinéma": ("place", "Le Club")},
        ),
        (
            replace(TABLE, what="En terrasse"),
            ["Restaurant", "Jour", "Heure"],
            {"Restaurant": ("place", "Chez Zoe")},
        ),
        (
            Booking(BookingKind.OTHER, "Coupe", day=FRIDAY, time=time(9)),
            ["Lieu", "Jour", "Heure"],
            {"Lieu": ("place", "Lyon")},
        ),
    ],
)
def test_what_was_agreed_is_filled_in_once_booked(
    show: Show, action: Booking, names: list[str], changes: dict[str, tuple[str, str]]
) -> None:
    """Le film et la séance se choisissent sur la page ouverte. Le reste est déjà parti."""
    actions = FakeActions(action)
    actions.put(1, status=StepStatus.OPENED)
    (card,) = _cards(show(actions))
    assert _cell_names(card) == names and "Il me manque" not in shown_text(card)
    for name, (field, text) in changes.items():
        box = _named(card, name)
        box.setFocus()
        _write(box, text)
        action = replace(action, **{field: text})  # type: ignore[arg-type]
        assert actions.steps[0].action == action
        # Le même champ sous les doigts, et le titre suit.
        assert _named(card, name) is box and QApplication.focusWidget() is box
        assert title_of(action) in shown_text(card).splitlines()


def test_what_the_agenda_would_not_say_is_marked(show: Show) -> None:
    """« Cinéma, toute la journée » : la personne a choisi le film et la séance sur la page."""
    actions = FakeActions(Booking(BookingKind.CINEMA, day=FRIDAY, people=2))
    screen = show(actions)
    marks = ["Film · à remplir", "Heure · à remplir"]

    def _marked() -> list[str]:
        return [line for line in shown_text(screen).splitlines() if line.endswith("à remplir")]

    # Avant d'ouvrir la page, elle ne peut pas encore les connaître.
    assert _marked() == []
    _click(screen, "Confirmer et ouvrir Google")
    (card,) = _cards(screen)
    assert _marked() == marks and shown_button(card, "C'est réservé").isEnabled()
    _write(_named(card, "Film"), "Dune")
    assert _marked() == marks[1:]
    _named(card, "Heure").findChild(QTimeEdit).setTime(QTime(20, 30))
    _settle()
    assert _marked() == []
    # Rien ne l'exige : la personne finit quand elle veut.
    _write(_named(card, "Film"), "")
    _click(card, "C'est réservé")
    assert actions.steps[0].status is StepStatus.DONE


def test_a_wish_is_optional(show: Show) -> None:
    screen = show(FakeActions(TABLE))
    wish = _named(screen, "Souhait")
    assert wish.placeholderText() == "Facultatif : en terrasse, une chaise haute…"
    assert shown_button(screen, "Confirmer et ouvrir Google Maps").isEnabled()


_CHANGED = "Iris vient de changer cette fiche : relis-la."


@pytest.mark.parametrize("status", [StepStatus.DRAFT, StepStatus.OPENED])
def test_a_card_iris_has_just_changed_says_so(show: Show, status: StepStatus) -> None:
    """Relue avant la demande, elle ne dit plus la même chose."""
    actions = FakeActions(TABLE, replace(TABLE, place="Chez Zoe"))
    actions.put(1, status=status)
    screen = show(actions)
    _ask(screen, "Plutôt à 21 h")
    actions.answer(corrected={1: replace(TABLE, time=time(21))})
    _settle()
    changed, other = _cards(screen)
    assert _CHANGED in shown_text(changed) and _CHANGED not in shown_text(other)
    assert _is_in_view(changed)
    # La personne la reprend : l'avis s'en va, et le champ reste sous ses doigts.
    place = _named(changed, "Restaurant")
    place.setFocus()
    QTest.keyClicks(place, "a")
    assert _CHANGED not in shown_text(changed)
    assert _named(changed, "Restaurant") is place and QApplication.focusWidget() is place


@pytest.mark.parametrize("status", [StepStatus.DRAFT, StepStatus.OPENED])
def test_a_card_is_no_longer_said_changed_without_being_built_again(
    show: Show, status: StepStatus
) -> None:
    actions = FakeActions(TABLE)
    actions.put(1, status=status, is_corrected=True)
    screen = show(actions)
    (card,) = _cards(screen)
    place = _named(card, "Restaurant")
    assert _CHANGED in shown_text(card)
    actions.put(1, is_corrected=False)
    assert _CHANGED not in shown_text(card) and _named(card, "Restaurant") is place
    actions.put(1, is_corrected=True)
    assert _CHANGED in shown_text(card) and _named(card, "Restaurant") is place
    # Finie, il n'y a plus rien à relire.
    actions.put(1, status=StepStatus.DONE)
    assert _CHANGED not in shown_text(card)


def test_a_text_too_long_for_its_link_is_to_paste(show: Show) -> None:
    """Dit avant le clic, puis après : sinon la personne enverrait un message vide."""
    actions = FakeActions(MESSAGE)
    actions.is_text_too_long = True
    screen = show(actions)
    assert "Ton texte est trop long pour y être mis d'avance : Iris le copie." in shown_text(screen)
    assert "avec ton message déjà écrit" not in shown_text(screen)
    actions.put(1, status=StepStatus.OPENED, is_text_copied=True)
    said = shown_text(screen)
    assert "ton texte est trop long pour y être déjà : Iris l'a copié. Colle-le," in said
    assert "Le message est prêt" not in said and "clique ici sur « C'est envoyé »." in said


def test_an_event_on_its_way_offers_no_button(show: Show) -> None:
    actions = FakeActions(DENTIST)
    actions.put(1, status=StepStatus.WORKING)
    screen = show(actions)
    assert "Iris l'ajoute à ton agenda…" in shown_text(screen)
    assert _button_texts(_cards(screen)[0]) == []


@pytest.mark.parametrize(
    ("action", "is_only_here", "said"),
    [
        (TABLE, False, "C'est dans ton agenda."),
        (DENTIST, True, "C'est dans l'agenda d'Iris, mais pas dans ton compte en ligne"),
        (_HOMEWORK, False, "C'est dans « À faire »."),
        (MESSAGE, False, "C'est envoyé."),
        (_TO_CALL, False, "C'est fait."),
        (_COPY, False, "Le message est copié. Colle-le où tu veux."),
    ],
)
def test_a_finished_action_says_where_it_is(
    show: Show, action: Action, is_only_here: bool, said: str
) -> None:
    actions = FakeActions(action, TABLE)
    actions.put(1, status=StepStatus.DONE, is_only_on_this_pc=is_only_here)
    screen = show(actions)
    assert said in shown_text(screen) and "Tout est prêt" not in shown_text(screen)
    card = _cards(screen)[0]
    assert _button_texts(card) == [*(["Copier à nouveau"] if action == _COPY else []), "Masquer"]
    if action == _COPY:
        _click(card, "Copier à nouveau")
        assert actions.calls.pop() == ("open_again", 1)
    _click(card, "Masquer")
    assert actions.calls == [("drop", 1)] and len(_cards(screen)) == 1


def test_everything_ready_is_said_once(show: Show) -> None:
    actions = FakeActions(TABLE, DENTIST)
    screen = show(actions)
    for step_id, is_over in ((1, False), (2, True)):
        actions.put(step_id, status=StepStatus.DONE)
        assert ("Tout est prêt" in shown_text(screen)) is is_over
    _ask(screen, "Et préviens Thomas")
    assert "Tout est prêt" not in shown_text(screen)


def test_a_request_read_in_part_stays_in_sight_without_any_card(show: Show) -> None:
    """« Compare avec ta demande » : dite à voix haute, elle ne serait plus nulle part."""
    actions = FakeActions(TABLE)
    screen = show(actions)
    said = "Annule la table, et réserve un voyage"
    _ask(screen, said)
    actions.answer(corrected={1: None}, is_partly_read=True)
    assert said in shown_text(screen)
    _ask(screen, "Le dentiste, et un voyage")
    actions.answer(DENTIST, is_partly_read=True)
    actions.put(2, status=StepStatus.DONE)
    _click(screen, _HIDE_DONE)
    assert "Le dentiste, et un voyage" in shown_text(screen)


@pytest.mark.parametrize("corrected", [2, 3])
def test_a_card_removed_above_a_corrected_one_is_in_sight(show: Show, corrected: int) -> None:
    """La page va à la fiche corrigée : « Retiré … Remettre » resterait au-dessus de l'écran."""
    actions = FakeActions(TABLE, MESSAGE, DENTIST)
    screen = show(actions)
    _ask(screen, "Annule la table, et change le reste")
    later = {2: replace(MESSAGE, text="À 21 h ?"), 3: replace(DENTIST, time=time(11))}
    actions.answer(corrected={1: None, corrected: later[corrected]})
    _settle()
    assert _is_in_view(shown_button(screen, "Remettre").parentWidget())


@pytest.mark.parametrize("status", [StepStatus.DRAFT, StepStatus.OPENED, StepStatus.DONE])
def test_a_wish_in_one_long_word_does_not_widen_the_page(show: Show, status: StepStatus) -> None:
    actions = FakeActions(replace(TABLE, what="a" * MAX_SHORT_CHARS))
    actions.put(1, status=status)
    screen = show(actions, width=_NARROWEST_PX)
    area = scroll_area_of(screen)
    assert area is not None and screen.width() == area.viewport().width()
    assert _cut(screen) == []


def test_the_note_about_a_text_too_long_goes_away_with_it(show: Show) -> None:
    screen = show(FakeActions(DENTIST))
    title = _named(screen, "Titre")
    title.selectAll()
    title.insertFromMimeData(_pasted("Dentiste " * 20))
    _settle()
    assert "Titre · 120 lettres au plus" in shown_text(screen)
    _write(title, "Dentiste")
    assert "lettres au plus" not in shown_text(screen)
    _write(title, "")
    assert "Titre · à remplir" in shown_text(screen)


def test_the_second_click_never_changes_the_card_that_takes_the_place(show: Show) -> None:
    """« C'est réservé » cliqué deux fois : la fiche se ferme, celle d'en dessous monte."""
    actions = FakeActions(_EMAIL)
    screen = show(actions)
    _press_twice(shown_button(screen, "WhatsApp"))
    assert actions.changes == [] and actions.steps[0].action == _EMAIL
    _click(screen, "WhatsApp")
    assert len(actions.changes) == 1


@pytest.mark.parametrize("problem", [None, AiProblem.OFFLINE])
def test_nothing_is_said_ready_when_the_last_request_gave_nothing(
    show: Show, problem: AiProblem | None
) -> None:
    """« Et préviens Thomas » est encore dans le champ."""
    actions = FakeActions(TABLE)
    screen = show(actions)
    _ask(screen, "Et préviens Thomas")
    actions.answer(problem=problem)
    actions.put(1, status=StepStatus.DONE)
    assert "Tout est prêt" not in shown_text(screen) and _has_button(screen, _HIDE_DONE)
    _ask(screen, "Et préviens Thomas")
    actions.answer(MESSAGE)
    actions.put(2, status=StepStatus.DONE)
    assert "Tout est prêt" in shown_text(screen)


def test_finished_cards_are_put_away_together(show: Show) -> None:
    actions = FakeActions(TABLE, DENTIST, _HOMEWORK)
    for step_id in (1, 2, 3):
        actions.put(step_id, status=StepStatus.DONE)
    screen = show(actions)
    shown_button(screen, "Tout masquer").setFocus()
    _click(screen, "Tout masquer")
    assert actions.steps == () and _cards(screen) == []
    assert not _has_button(screen, "Tout masquer") and not _has_button(screen, "Remettre")
    assert _has_button(screen, EXAMPLES[0]) and QApplication.focusWidget() is screen._page


_HIDE_DONE = "Masquer ce qui est fini"


def test_only_finished_cards_are_put_away(show: Show) -> None:
    """Une réservation reste ouverte des jours : les autres fiches n'attendent pas la sienne."""
    actions = FakeActions(TABLE, DENTIST, MESSAGE, _HOMEWORK)
    screen = show(actions)
    assert not _has_button(screen, _HIDE_DONE)
    actions.put(3, status=StepStatus.OPENED)
    assert not _has_button(screen, _HIDE_DONE)
    for step_id in (2, 4):
        actions.put(step_id, status=StepStatus.DONE)
        assert _has_button(screen, _HIDE_DONE) and not _has_button(screen, "Tout masquer")
    table, _dentist, message, _homework = _cards(screen)
    shown_button(screen, _HIDE_DONE).setFocus()
    _click(screen, _HIDE_DONE)
    assert actions.calls == [("drop", 2), ("drop", 4)]
    assert [step.id for step in actions.steps] == [1, 3] and _cards(screen) == [table, message]
    # Le bouton a disparu : le clavier ne passe pas à une fiche, qui ferait défiler la page.
    assert not _has_button(screen, _HIDE_DONE) and QApplication.focusWidget() is screen._page


def test_hiding_what_is_done_waits_like_the_rest(show: Show) -> None:
    actions = FakeActions(TABLE, DENTIST)
    actions.put(2, status=StepStatus.DONE)
    screen = show(actions)
    actions.set_enabled(False)
    assert not _has_button(screen, _HIDE_DONE)
    actions.set_enabled(True)
    assert _has_button(screen, _HIDE_DONE)
    _ask(screen, "Plutôt à 21 h")
    assert not _has_button(screen, _HIDE_DONE)
    # Toutes finies, le mot de la fin suffit.
    actions.answer(corrected={1: None})
    assert _has_button(screen, "Tout masquer") and not _has_button(screen, _HIDE_DONE)


# ─── Rien ne bouge sous les doigts ───


def test_typing_keeps_the_field_and_the_cursor(show: Show) -> None:
    actions = FakeActions(TABLE)
    screen = show(actions)
    field = _named(screen, "Restaurant")
    field.setFocus()
    cursor = field.textCursor()
    cursor.setPosition(3)
    field.setTextCursor(cursor)
    QTest.keyClicks(field, "Vraie ")
    _settle()
    assert actions.steps[0].action == replace(TABLE, place="La Vraie Table d'Ada")
    assert "Table : La Vraie Table d'Ada" in shown_text(screen)
    assert _named(screen, "Restaurant") is field and field.textCursor().position() == 9
    assert screen.window().focusWidget() is field


def test_the_page_follows_what_is_typed(show: Show) -> None:
    """En grandissant, le champ pousse sa dernière ligne sous le bord de l'écran."""
    screen = show(FakeActions(replace(MESSAGE, text="")))
    message = _named(_cards(screen)[0], "Message")
    message.setFocus()
    _write(message, "On dîne vendredi ?\n" * 24)
    area = scroll_area_of(screen)
    assert area is not None and area.verticalScrollBar().maximum() > 0
    cursor = message.viewport().mapTo(area.viewport(), message.cursorRect().bottomLeft()).y()
    assert 0 < cursor <= area.viewport().height()


class _Layouts(QObject):
    """Note chaque mise en page complète : elle coûte d'autant plus qu'il y a de fiches."""

    def __init__(self, page: QWidget, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__(page)
        self.seen: list[str] = []
        page.installEventFilter(self)
        finish = actions_fields.finish_layout
        monkeypatch.setattr(
            actions_fields, "finish_layout", lambda part: (self.seen.append("now"), finish(part))
        )

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.LayoutRequest:
            self.seen.append("later")
        return False


def test_typing_lays_out_the_page_only_when_it_must(
    show: Show, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Avec vingt fiches, le faire à chaque lettre rend la frappe lente."""
    screen = show(FakeActions(replace(MESSAGE, text="Salut"), TABLE, DENTIST))
    message, area = _named(_cards(screen)[0], "Message"), scroll_area_of(screen)
    assert area is not None
    area.ensureWidgetVisible(message)
    message.setFocus()
    message.moveCursor(QTextCursor.MoveOperation.End)
    # Au repos : l'ouverture de la page a fini de se mettre en forme.
    actions_fields.finish_layout(message)
    _settle()
    layouts = _Layouts(screen, monkeypatch)
    for letter in " Thomas":
        QTest.keyClicks(message, letter)
        _settle()
    assert message.toPlainText() == "Salut Thomas" and layouts.seen == []
    # Une ligne de plus pousse la suite de la page.
    QTest.keyClick(message, Qt.Key.Key_Return)
    assert "now" in layouts.seen
    # La personne a fait défiler la page, puis reprend sa phrase.
    bar = area.verticalScrollBar()
    for away in (bar.maximum(), 0):
        bar.setValue(away)
        assert not _shows_cursor(message)
        QTest.keyClicks(message, "a")
        assert _shows_cursor(message)


def _shows_cursor(field: Any) -> bool:
    """La ligne où la personne écrit est sous les yeux, dans le champ et dans la page."""
    area, line = scroll_area_of(field), field.cursorRect()
    assert area is not None
    bottom = field.viewport().mapTo(area.viewport(), line.bottomLeft()).y()
    is_in_field = 0 <= line.top() and line.bottom() <= field.viewport().height()
    return is_in_field and line.height() <= bottom <= area.viewport().height()


def _shown_px(part: QWidget) -> int:
    """Hauteur visible dans la page."""
    area = scroll_area_of(part)
    assert area is not None
    top = part.mapTo(area.viewport(), QPoint()).y()
    return min(top + part.height(), area.viewport().height()) - max(top, 0)


def _paste(field: Any, text: str) -> None:
    """Comme Ctrl+V : une fois le texte collé, Qt fait défiler le champ jusqu'au curseur."""
    field.setFocus()
    field.insertFromMimeData(_pasted(text))
    field.ensureCursorVisible()
    _settle()


_LINE = "On se retrouve devant le restaurant.\n"


@pytest.mark.parametrize(
    "text",
    [_LINE * 25, _LINE * 50, "a b " * 499, _LINE * 200],
    ids=["25 lines", "50 lines", "one line", "too long"],
)
@pytest.mark.parametrize("before", [0, 2])
def test_a_long_paste_stays_in_view(show: Show, text: str, before: int) -> None:
    """Calculée avant que le champ ait défilé, la place du curseur était loin sous le champ."""
    screen = show(FakeActions(*(TABLE, DENTIST)[:before], replace(MESSAGE, text=""), TABLE))
    message = _named(_cards(screen)[before], "Message")
    area = scroll_area_of(screen)
    assert area is not None
    area.ensureWidgetVisible(message)
    _paste(message, text)
    assert _shows_cursor(message) and _shown_px(message) == message.height()
    # Le nom du champ, et l'avis à côté si la fin n'y est pas.
    (label,) = (one for one in _cards(screen)[before].findChildren(QLabel) if _says(one, "Message"))
    assert ("lettres au plus" in label.text()) is (len(text) > MAX_TEXT_CHARS)
    assert _shown_px(label) == label.height()


def _says(label: QLabel, name: str) -> bool:
    return label.isVisible() and (label.text() == name or label.text().startswith(f"{name} · "))


def test_a_paste_in_the_middle_shows_the_whole_field(show: Show) -> None:
    screen = show(FakeActions(TABLE, replace(MESSAGE, text=_LINE * 5), TABLE))
    message = _named(_cards(screen)[1], "Message")
    area = scroll_area_of(screen)
    assert area is not None
    area.ensureWidgetVisible(message)
    message.moveCursor(QTextCursor.MoveOperation.Start)
    _paste(message, _LINE * 12)
    assert _shows_cursor(message) and _shown_px(message) == message.height()


def test_a_letter_too_many_says_so_where_it_is_typed(show: Show) -> None:
    """Rien ne s'écrit : sans l'avis sous les yeux, le clavier semble cassé."""
    text = ("mot " * 500)[:MAX_TEXT_CHARS]
    screen = show(FakeActions(TABLE, replace(MESSAGE, text=text), TABLE))
    card = _cards(screen)[1]
    message = _named(card, "Message")
    message.setFocus()
    message.moveCursor(QTextCursor.MoveOperation.End)
    area = scroll_area_of(screen)
    assert area is not None
    # Le haut du champ, avec son nom, a défilé hors de l'écran.
    bar = area.verticalScrollBar()
    bar.setValue(message.mapTo(screen, QPoint()).y() + message.height() // 2)
    QTest.keyClicks(message, "b")
    (label,) = (one for one in card.findChildren(QLabel) if _says(one, "Message"))
    assert "lettres au plus" in label.text() and _shown_px(label) == label.height()
    assert _shows_cursor(message)


def test_a_request_cut_short_shows_why(show: Show) -> None:
    screen = show(FakeActions(TABLE))
    request = _request(screen)
    _paste(request, "Une table.\n" * 80)
    (notice,) = (
        one
        for one in screen.findChildren(QLabel)
        if one.isVisible() and one.text() == "600 lettres au plus, la fin n'y est pas"
    )
    assert _shown_px(notice) == notice.height() and _shows_cursor(request)
    assert _shown_px(request) == request.height()


def test_only_the_card_that_changed_is_built_again(show: Show) -> None:
    actions = FakeActions(TABLE, MESSAGE, DENTIST)
    screen = show(actions)
    before = _cards(screen)
    fields = [_named(before[0], "Restaurant"), _named(before[2], "Titre")]
    request = _request(screen)
    _write(request, "Une demande à moitié")
    actions.put(2, status=StepStatus.OPENED)
    actions.changed.emit()
    _settle()
    assert "C'est envoyé" in _button_texts(before[1])
    assert _cards(screen) == before
    assert [_named(before[0], "Restaurant"), _named(before[2], "Titre")] == fields
    assert _request(screen) is request and request.toPlainText() == "Une demande à moitié"


def test_a_change_does_not_move_the_page(show: Show) -> None:
    actions = FakeActions(TABLE, MESSAGE, DENTIST, TABLE)
    area = scroll_area_of(show(actions))
    assert area is not None
    bar = area.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    before = bar.value()
    assert before > 0
    for act in (
        actions.changed.emit,
        lambda: actions.put(4, action=replace(TABLE, people=4)),
        lambda: actions.set_booking_name("Martin"),
    ):
        act()
        _settle()
        assert bar.value() == before


def test_a_correction_is_shown_in_its_card(show: Show) -> None:
    actions = FakeActions(TABLE, MESSAGE, DENTIST, NewTask("Rendre le devoir"))
    screen = show(actions)
    before = _cards(screen)
    untouched = _named(before[2], "Titre")
    _ask(screen, "La table à 21 h, sans prévenir Thomas, et note du pain")
    actions.answer(NewTask("Pain"), corrected={1: replace(TABLE, time=time(21)), 2: None})
    _settle()
    table, dentist, homework, bread = _cards(screen)
    assert [table, dentist, homework] == [before[0], before[2], before[3]]
    assert _named(table, "Heure").findChildren(QWidget)
    assert "21:00" in shown_text(table)
    assert _named(dentist, "Titre") is untouched
    assert _named(bread, "Titre").toPlainText() == "Pain"
    # La première fiche dont Iris a parlé est sous les yeux, et non la nouvelle, tout en bas.
    assert _is_in_view(table)


@pytest.mark.parametrize("before", [0, 1, 3])
def test_the_page_goes_to_a_new_card(show: Show, before: int) -> None:
    actions = FakeActions(*(TABLE, MESSAGE, DENTIST)[:before])
    screen = show(actions)
    _ask(screen, "Et une table chez Ada")
    actions.answer(TABLE)
    _settle()
    assert _is_in_view(_cards(screen)[-1])


def test_the_page_goes_to_the_card_that_was_corrected(show: Show) -> None:
    actions = FakeActions(TABLE, MESSAGE, TABLE, DENTIST)
    screen = show(actions)
    _ask(screen, "Le dentiste plutôt à 10 h")
    actions.answer(corrected={4: replace(DENTIST, time=time(10))})
    _settle()
    area = scroll_area_of(screen)
    assert area is not None and area.verticalScrollBar().value() > 0
    assert _is_in_view(_cards(screen)[3])


def test_cards_cannot_be_touched_while_iris_thinks(show: Show) -> None:
    actions = FakeActions(TABLE)
    screen = show(actions)
    _ask(screen, "Plutôt à 21 h")
    # Encore dans le champ : les fiches affichées ne viennent pas de cette demande.
    assert "Ta demande : «" not in shown_text(screen)
    for text in ("Table", "Retirer", "Confirmer et ouvrir Google Maps"):
        assert not shown_button(screen, text).isEnabled()
        _click(screen, text)
    assert not _named(screen, "Restaurant").isEnabled()
    assert actions.calls == [] and actions.confirmed == [] and len(actions.steps) == 1
    actions.answer(corrected={1: replace(TABLE, time=time(21))})
    assert shown_button(screen, "Table").isEnabled() and _named(screen, "Restaurant").isEnabled()
    assert "Ta demande : « Plutôt à 21 h »" in shown_text(screen)


def test_a_card_the_ai_dropped_can_be_put_back(show: Show) -> None:
    """L'IA a pu mal comprendre : ce qui était rempli n'est pas à refaire."""
    actions = FakeActions(TABLE, MESSAGE, _HOMEWORK)
    screen = show(actions)
    assert "Retiré :" not in shown_text(screen) and not _has_button(screen, "Remettre")
    _ask(screen, "Annule la table et le devoir")
    actions.answer(corrected={1: None, 3: None})
    _settle()
    assert "Retiré : Table : La Table d'Ada, Rendre le devoir" in shown_text(screen)
    assert [card.accessibleName() for card in _cards(screen)] == [title_of(MESSAGE)]
    # En pause, les fiches sont cachées : celles-ci aussi.
    actions.set_enabled(False)
    assert "Retiré :" not in shown_text(screen) and not _has_button(screen, "Remettre")
    actions.set_enabled(True)
    shown_button(screen, "Remettre").setFocus()
    _click(screen, "Remettre")
    assert ("take_back", 0) in actions.calls and "Retiré :" not in shown_text(screen)
    titles = [title_of(action) for action in (TABLE, MESSAGE, _HOMEWORK)]
    assert [card.accessibleName() for card in _cards(screen)] == titles
    # Le bouton a disparu : le clavier ne passe pas à une fiche, qui ferait défiler la page.
    assert not any(card.isAncestorOf(screen.window().focusWidget()) for card in _cards(screen))


class _Openings(QObject):
    """Note les fenêtres qui s'ouvrent, même un instant."""

    def __init__(self) -> None:
        super().__init__()
        self.seen: list[str] = []

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show and isinstance(watched, QWidget):
            if watched.isWindow():
                self.seen.append(type(watched).__name__)
        return False


def test_no_piece_opens_as_a_window(show: Show, qt_app: QApplication) -> None:
    """Montré avant d'être rangé dans la page, un texte clignoterait à côté d'Iris."""
    actions = _full_module()
    screen = show(actions)
    openings = _Openings()
    qt_app.installEventFilter(openings)
    try:
        for blank in BLANKS:
            _click(screen, blank[0])
        actions.ask("Plutôt à 21 h")
        actions.answer(TABLE, MESSAGE, DENTIST, _HOMEWORK)
        for step in actions.steps[-4:]:
            for status in StepStatus:
                actions.put(step.id, status=status, problem=StepProblem.NOT_OPENED)
        for state in VoiceState:
            actions.voice.go(state, "Une table")
        for tab in (*TABS, TABS[0]):
            _click(screen, tab)
        actions.set_enabled(False)
        actions.set_enabled(True)
        actions.set_ai_consent(False)
        _settle()
    finally:
        qt_app.removeEventFilter(openings)
    assert openings.seen == []


def _press_space(button: QWidget) -> None:
    button.setFocus()
    QTest.keyClick(button, Qt.Key.Key_Space)
    _settle()


def test_the_keyboard_stays_where_the_card_was(show: Show) -> None:
    """Un bouton qui disparaît donnerait le clavier au suivant, et la page y défilerait."""
    actions = FakeActions(TABLE, MESSAGE, DENTIST, TABLE)
    screen = show(actions)
    area = scroll_area_of(screen)
    assert area is not None
    card = _cards(screen)[1]
    _press_space(shown_button(card, "Confirmer et ouvrir WhatsApp"))
    assert actions.confirmed == [MESSAGE] and QApplication.focusWidget() is card
    # La touche Tab repart de la carte, sur ce qu'il reste à faire.
    QTest.keyClick(card, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is shown_button(card, "C'est envoyé")
    before = area.verticalScrollBar().value()
    _press_space(shown_button(card, "Retirer"))
    assert QApplication.focusWidget() is screen._page
    assert area.verticalScrollBar().value() == before


def test_the_keyboard_waits_in_the_request(show: Show) -> None:
    actions = FakeActions(TABLE, voice=FakeVoice())
    screen = show(actions)
    _named(screen, "Restaurant").setFocus()
    # Dite à voix haute : la fiche s'éteint sous le clavier.
    actions.ask("Plutôt à 21 h")
    _settle()
    assert QApplication.focusWidget() is _request(screen)
    _press_space(shown_button(screen, "Arrêter"))
    assert not actions.is_thinking and QApplication.focusWidget() is _request(screen)


# ─── Contacts dans un message ───


def test_the_number_follows_the_name(show: Show) -> None:
    actions = FakeActions(Message(text="Salut", way=Way.WHATSAPP))
    actions.contacts = (JULIE, THOMAS)
    screen = show(actions)
    _write(_named(screen, "À qui"), "thomas")
    known = actions.steps[0].action
    assert known == Message("thomas", "Salut", "", Way.WHATSAPP, THOMAS.phone, THOMAS.email)
    assert _named(screen, "Numéro de téléphone").text() == THOMAS.phone
    # Le numéro de Thomas ne reste pas sous le nom d'un autre.
    _write(_named(screen, "À qui"), "Lea")
    assert actions.steps[0].action == Message("Lea", "Salut", way=Way.WHATSAPP)
    assert _named(screen, "Numéro de téléphone").text() == ""


def test_the_number_iris_found_never_stays_under_another_name(show: Show) -> None:
    """L'IA dit « Thomas », le carnet « Thomas Martin » : le message partait au mauvais numéro."""
    martin = replace(THOMAS, name="Thomas Martin")
    lea = Contact("Lea Petit", "+33687654321", "lea@example.com")
    filled = replace(MESSAGE, email=martin.email)
    actions = FakeActions(filled)
    actions.contacts = (lea, martin)
    screen = show(actions)
    to, phone = _named(screen, "À qui"), _named(screen, "Numéro de téléphone")
    _write(to, "Lea Petit")
    assert actions.steps[0].action == replace(
        filled, recipient=lea.name, phone=lea.phone, email=lea.email
    )
    assert phone.text() == lea.phone
    # Personne de ce nom : plus aucun numéro. Revenir au premier rend le sien.
    _write(to, "Zoe")
    assert actions.steps[0].action == replace(filled, recipient="Zoe", phone="", email="")
    assert phone.text() == ""
    _write(to, "Thomas")
    assert actions.steps[0].action == filled and phone.text() == martin.phone


def test_a_number_typed_by_hand_stays(show: Show) -> None:
    actions = FakeActions(Message(text="Salut", way=Way.WHATSAPP))
    actions.contacts = (JULIE, THOMAS)
    screen = show(actions)
    phone = _named(screen, "Numéro de téléphone")
    _write(phone, "+33611111111")
    _write(_named(screen, "À qui"), "Thomas")
    typed = Message("Thomas", "Salut", "", Way.WHATSAPP, "+33611111111", THOMAS.email)
    assert actions.steps[0].action == typed
    # Effacé, il suit de nouveau le nom.
    _write(phone, "")
    _write(_named(screen, "À qui"), "Julie")
    assert actions.steps[0].action == Message("Julie", "Salut", "", Way.WHATSAPP, JULIE.phone)


_LEA = Contact("Lea Petit", "+33687654321", "lea@example.com")


@pytest.mark.parametrize(
    ("way", "label", "typed"),
    [
        (Way.WHATSAPP, "Numéro de téléphone", "+33611111111"),
        (Way.EMAIL, "Adresse e-mail", "zoe@example.com"),
    ],
)
def test_what_was_typed_for_someone_else_does_not_reach_them(
    show: Show, way: Way, label: str, typed: str
) -> None:
    """Zoé, puis Léa écrite à sa place : le message de Léa partait chez Zoé."""
    actions = FakeActions(Message("Zoe", "Salut", way=way))
    actions.contacts = (JULIE, _LEA)
    screen = show(actions)
    to = _named(screen, "À qui")

    def reached() -> str:
        message = actions.steps[0].action
        assert isinstance(message, Message)
        return message.phone if way is Way.WHATSAPP else message.email

    def shown() -> str:
        field = _named(screen, label)
        return str(field.toPlainText() if way is Way.EMAIL else field.text())

    _write(_named(screen, label), typed)
    # Personne de ce nom dans les contacts : ce qui est tapé reste.
    _write(to, "Zoe Martin")
    assert reached() == shown() == typed
    _write(to, "lea petit")
    assert reached() == shown() == (_LEA.phone if way is Way.WHATSAPP else _LEA.email)
    # Passer par « Lea Petit » en tapant un autre nom ne perd rien.
    _write(to, "Lea Petitjean")
    assert reached() == shown() == typed
    # Une personne connue, mais sans ce moyen : à choisir dans l'appli, plutôt que chez Zoé.
    _write(to, "Julie")
    assert reached() == shown() == (JULIE.phone if way is Way.WHATSAPP else "")


def test_a_number_typed_before_the_name_goes_with_that_name(show: Show) -> None:
    actions = FakeActions(Message(text="Salut", way=Way.WHATSAPP))
    actions.contacts = (JULIE, _LEA)
    screen = show(actions)
    to = _named(screen, "À qui")
    _write(_named(screen, "Numéro de téléphone"), "+33611111111")
    _write(to, "Julie")
    assert actions.steps[0].action.phone == "+33611111111"  # type: ignore[union-attr]
    # Une fois ce nom écrit, le numéro est à Julie : il ne suit pas chez Léa.
    QTest.keyClick(to, Qt.Key.Key_Return)
    assert actions.steps[0].action.phone == "+33611111111"  # type: ignore[union-attr]
    # Même une fois ce nom-là écrit, et même en revenant en arrière.
    for name, phone in (("Lea Petit", _LEA.phone), ("Julie", "+33611111111")):
        _write(to, name)
        QTest.keyClick(to, Qt.Key.Key_Return)
        assert actions.steps[0].action.phone == phone  # type: ignore[union-attr]


@pytest.mark.parametrize(
    "given",
    [
        replace(MESSAGE, phone="", way=Way.EMAIL, email="thomas@travail.example"),
        replace(MESSAGE, phone="+33611111111"),
    ],
)
def test_what_the_request_gave_comes_back_with_the_name(show: Show, given: Message) -> None:
    """« Écris à Thomas au 06 11… » : ce numéro-là, même si le carnet en connaît un autre."""
    actions = FakeActions(given)
    actions.contacts = (JULIE, THOMAS)
    screen = show(actions)
    _write(_named(screen, "À qui"), "Thoma")
    assert actions.steps[0].action == replace(given, recipient="Thoma", phone="", email="")
    _write(_named(screen, "À qui"), "Thomas")
    assert actions.steps[0].action == given


def test_a_number_corrected_for_a_contact_stays_hers(show: Show) -> None:
    actions = FakeActions(Message(_LEA.name, "Salut", way=Way.WHATSAPP, phone=_LEA.phone))
    actions.contacts = (JULIE, _LEA)
    screen = show(actions)
    to = _named(screen, "À qui")
    _write(_named(screen, "Numéro de téléphone"), "+33611111111")
    # Une lettre effacée, puis remise.
    for name in ("Lea Peti", "Lea Petit"):
        _write(to, name)
        assert actions.steps[0].action.phone == "+33611111111"  # type: ignore[union-attr]


def test_a_number_given_without_a_name_stays(show: Show) -> None:
    """« Écris au +33… » : le nom ajouté ensuite est celui de cette personne."""
    actions = FakeActions(replace(MESSAGE, recipient=""))
    actions.contacts = (JULIE,)
    screen = show(actions)
    _write(_named(screen, "À qui"), "Julie")
    assert actions.steps[0].action == replace(MESSAGE, recipient="Julie")


def test_the_list_of_contacts_hides_no_name(show: Show) -> None:
    actions = FakeActions(MESSAGE)
    actions.contacts = tuple(Contact(f"Ami {n}", THOMAS.phone) for n in range(6))
    completer = _named(show(actions), "À qui").completer()
    completer.setCompletionPrefix("ami")
    completer.complete()
    _settle()
    popup = completer.popup()
    try:
        assert completer.completionCount() == 6 and popup.verticalScrollBar().maximum() == 0
    finally:
        popup.hide()


def test_a_contact_chosen_in_the_list_replaces_the_former(show: Show) -> None:
    thomas = replace(THOMAS, phone="+33699999999")
    actions = FakeActions(MESSAGE)
    actions.contacts = (JULIE, thomas)
    screen = show(actions)
    choose = _named(screen, "À qui").completer().activated[str].emit
    known = replace(MESSAGE, phone=thomas.phone, email=thomas.email)
    # Celui de la liste l'emporte sur ce qu'Iris avait trouvé sous le même nom.
    choose("Thomas")
    assert actions.steps[0].action == known
    choose("Julie")
    assert actions.steps[0].action == replace(MESSAGE, recipient="Julie", phone=JULIE.phone)
    assert _named(screen, "À qui").text() == "Julie"
    # Et sur ce qui était tapé à la main, pour quelqu'un d'autre ou pour lui.
    for _ in range(2):
        _write(_named(screen, "Numéro de téléphone"), "+33611111111")
        choose("Thomas")
        assert actions.steps[0].action == known


# ─── Plusieurs contacts pour un prénom ───

_DURAND = Contact("Martial Durand", "+33611111111")
_PETIT = Contact("Martial Petit", "", "petit@example.com", "icloud")
_CALL_MARTIAL = Message("Martial", way=Way.PHONE)


def _proposed(screen: ActionsScreen) -> list[str]:
    """Les contacts proposés sous « À qui », de haut en bas."""
    return [text for text in _button_texts(screen) if " · " in text]


def test_a_first_name_shared_by_several_contacts_proposes_them(show: Show) -> None:
    """« Appelle Martial » : Iris n'en choisissait aucun, et ne le disait pas."""
    actions = FakeActions(_CALL_MARTIAL)
    actions.contacts = (JULIE, _DURAND, _PETIT)
    screen = show(actions)
    assert actions_form.WHICH_ONE in shown_text(screen)
    assert _proposed(screen) == [
        "Martial Durand · +33611111111",
        "Martial Petit · petit@example.com",
    ]
    # Aucun n'est choisi tout seul.
    assert actions.changes == [] and actions.steps[0].action == _CALL_MARTIAL
    assert not shown_button(screen, "Confirmer et appeler").isEnabled()
    _click(screen, "Martial Durand · +33611111111")
    chosen = replace(_CALL_MARTIAL, recipient=_DURAND.name, phone=_DURAND.phone)
    assert actions.steps[0].action == chosen
    assert _named(screen, "À qui").text() == "Martial Durand"
    assert _proposed(screen) == [] and actions_form.WHICH_ONE not in shown_text(screen)
    # Le clavier reste sur « À qui », et rien n'est appelé.
    assert screen.window().focusWidget() is _named(screen, "À qui") and actions.confirmed == []
    assert shown_button(screen, "Confirmer et appeler").isEnabled()


def test_two_people_of_the_same_name_are_told_apart_by_their_number(show: Show) -> None:
    """Un compte en a souvent deux. Le nom seul en choisissait un au hasard."""
    one, two = (Contact("Zoe", f"+3360000000{n}", source="google") for n in (1, 2))
    actions = FakeActions(Message(way=Way.PHONE))
    actions.contacts = (one, two)
    screen = show(actions)
    assert _proposed(screen) == []
    _write(_named(screen, "À qui"), "Zoe")
    assert actions.steps[0].action == Message("Zoe", way=Way.PHONE)
    _click(screen, "Zoe · +33600000002")
    chosen = Message("Zoe", way=Way.PHONE, phone=two.phone)
    assert actions.steps[0].action == chosen
    # Une lettre effacée, puis remise : toujours elle.
    for name in ("Zo", "Zoe"):
        _write(_named(screen, "À qui"), name)
    assert actions.steps[0].action == chosen
    # Choisie dans la liste du champ, qui ne connaît que les noms : à préciser.
    _named(screen, "À qui").completer().activated[str].emit("Zoe")
    assert actions.steps[0].action == Message("Zoe", way=Way.PHONE)
    assert len(_proposed(screen)) == 2


def test_only_five_people_are_proposed(show: Show) -> None:
    actions = FakeActions(_CALL_MARTIAL)
    actions.contacts = tuple(Contact(f"Martial {n}", f"+3360000000{n}") for n in range(8))
    screen = show(actions)
    assert _proposed(screen) == [f"Martial {n} · +3360000000{n}" for n in range(5)]
    assert "Il y en a 3 de plus" in shown_text(screen)
    _write(_named(screen, "À qui"), "Martial 7")
    assert _proposed(screen) == []


@pytest.mark.parametrize(
    "message",
    [
        # Un numéro est déjà là, ou ne sert pas.
        replace(_CALL_MARTIAL, phone="+33699999999"),
        replace(_CALL_MARTIAL, email="martial@example.com"),
        replace(_CALL_MARTIAL, way=Way.COPY),
        replace(_CALL_MARTIAL, recipient=""),
        replace(_CALL_MARTIAL, recipient="Inconnu"),
    ],
)
def test_nobody_is_proposed_without_a_reason(show: Show, message: Message) -> None:
    actions = FakeActions(message)
    actions.contacts = (_DURAND, _PETIT)
    screen = show(actions)
    assert _proposed(screen) == [] and actions_form.WHICH_ONE not in shown_text(screen)


@pytest.mark.parametrize("language", ["fr", "en"])
def test_the_people_proposed_fit_in_the_smallest_window(show: Show, language: str) -> None:
    if "Segoe UI" not in QFontDatabase.families():
        pytest.skip("largeurs vérifiables seulement avec la vraie police de l'app")
    translator.set_language(language)
    actions = FakeActions(replace(_CALL_MARTIAL, recipient="W" * 40))
    wide = "W" * 40 + " " + "W" * 70
    actions.contacts = (
        *(Contact(f"{wide}{n}", email="w" * 90 + "@example.com") for n in range(6)),
        Contact("W" * 40 + " & Fils", "+33611111111"),
    )
    screen = show(actions, width=_NARROWEST_PX)
    assert len(_proposed(screen)) == 5 and _cut(screen) == []


def test_a_sign_of_a_name_is_shown_as_it_is(show: Show) -> None:
    """Qt prend un « & » seul pour un raccourci, et ne le montre pas."""
    actions = FakeActions(_CALL_MARTIAL)
    actions.contacts = (Contact("Martial & Fils", _DURAND.phone), _DURAND)
    screen = show(actions)
    assert _proposed(screen)[0] == "Martial && Fils · +33611111111"
    _named(screen, "Martial & Fils · +33611111111").click()
    assert actions.steps[0].action == replace(
        _CALL_MARTIAL, recipient="Martial & Fils", phone=_DURAND.phone
    )


# ─── À la voix ───

_VOICE_SAYS = {
    VoiceState.NOT_INSTALLED: (
        "il faut télécharger son oreille, qui écrit ce que tu dis : 670 Mo, une seule fois.",
        ["Télécharger"],
    ),
    VoiceState.DOWNLOADING: ("Téléchargement de son oreille", ["Annuler"]),
    VoiceState.READY: ("", ["Parler"]),
    VoiceState.LISTENING: ("J'écoute…", ["Terminer et envoyer", "Annuler"]),
    VoiceState.WRITING: ("J'écris ce que tu as dit…", ["Terminer et envoyer", "Annuler"]),
    VoiceState.HEARD: ("", ["Parler"]),
    VoiceState.NO_MICROPHONE: ("Aucun micro ne répond.", ["Réessayer"]),
    VoiceState.FAILED: ("Ça n'a pas marché.", ["Réessayer"]),
}
_VOICE_CALLS = {
    "Télécharger": "download",
    "Parler": "listen",
    "Terminer et envoyer": "finish",
    "Annuler": "cancel",
    "Réessayer": "listen",
}


@pytest.mark.parametrize("state", list(VoiceState))
def test_every_state_of_the_microphone(show: Show, state: VoiceState) -> None:
    said, buttons = _VOICE_SAYS[state]
    voice = FakeVoice(state)
    screen = show(FakeActions(voice=voice))
    assert said in shown_text(screen)
    shown = [text for text in _button_texts(screen) if text in _VOICE_CALLS]
    assert shown == buttons
    for text in buttons:
        voice.go(state)
        voice.calls.clear()
        _click(screen, text)
        # Déjà terminé : le bouton garde sa place, éteint.
        is_off = state is VoiceState.WRITING and text == "Terminer et envoyer"
        assert voice.calls == ([] if is_off else [_VOICE_CALLS[text]])


@pytest.mark.parametrize("has_keyboard", [False, True])
def test_a_late_click_does_not_lose_what_was_said(show: Show, has_keyboard: bool) -> None:
    """Les 30 secondes finissent sous la souris : « Annuler » ne vient pas à sa place."""
    voice = FakeVoice()
    screen = show(FakeActions(voice=voice))
    _click(screen, "Parler")
    voice.go(VoiceState.LISTENING, "Une table vendredi")
    _settle()
    finish = shown_button(screen, "Terminer et envoyer")
    place = finish.mapTo(screen, finish.rect().center())
    finish.setFocus()
    voice.go(VoiceState.WRITING, "Une table vendredi")
    _settle()
    assert "Une table vendredi" in shown_text(screen).splitlines()
    if has_keyboard:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Space)
    else:
        under_the_mouse = screen.childAt(place)
        assert under_the_mouse is shown_button(screen, "Terminer et envoyer")
        QTest.mouseClick(under_the_mouse, _LEFT)
    assert voice.calls == ["listen"] and voice.state is VoiceState.WRITING
    # « Annuler » reste possible, à sa place à lui.
    if has_keyboard:
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Space)
    else:
        _click(screen, "Annuler")
    assert voice.calls == ["listen", "cancel"]


def test_without_a_voice_there_is_no_microphone(show: Show) -> None:
    screen = show(FakeActions(voice=None))
    assert not set(_button_texts(screen)) & set(_VOICE_CALLS)


def test_listening_redraws_only_its_own_corner(show: Show) -> None:
    voice = FakeVoice()
    actions = FakeActions(TABLE, voice=voice)
    screen = show(actions)
    kept = [_request(screen), shown_button(screen, "Envoyer"), *_cards(screen)]
    _write(_request(screen), "Déjà tapé")
    _click(screen, "Parler")
    finish = shown_button(screen, "Terminer et envoyer")
    for heard in ("Réserve", "Réserve une table"):
        voice.go(VoiceState.LISTENING, heard)
        assert heard in shown_text(screen).splitlines()
        # Reconstruit à chaque mot, il perdrait le clic en cours.
        assert shown_button(screen, "Terminer et envoyer") is finish
    _click(screen, "Terminer et envoyer")
    assert "J'écris ce que tu as dit…" in shown_text(screen)
    assert [_request(screen), shown_button(screen, "Envoyer"), *_cards(screen)] == kept
    assert _request(screen).toPlainText() == "Déjà tapé"


def test_what_is_typed_cannot_be_sent_in_place_of_what_is_said(show: Show) -> None:
    """Coloré, « Envoyer » prendrait le clic de « Terminer et envoyer »."""
    voice = FakeVoice()
    actions = FakeActions(voice=voice)
    screen = show(actions)
    _write(_request(screen), "Pour mon anniversaire")
    for button, is_on in (("Parler", False), ("Annuler", True), ("Parler", False)):
        _click(screen, button)
        assert shown_button(screen, "Envoyer").isEnabled() is is_on
    _write(_request(screen), "Pour mes vingt ans")
    _click(screen, "Envoyer")
    QTest.keyClick(_request(screen), Qt.Key.Key_Return)
    assert voice.state is VoiceState.LISTENING
    _click(screen, "Terminer et envoyer")
    QTest.keyClick(_request(screen), Qt.Key.Key_Return)
    assert not shown_button(screen, "Envoyer").isEnabled() and actions.asked == []
    voice.go(VoiceState.READY)
    assert shown_button(screen, "Envoyer").isEnabled()


_STOPPED = "Iris a arrêté d'écouter. Relis ta demande, puis envoie-la."


def _let_iris_stop(voice: FakeVoice, heard: str) -> None:
    """La demi-minute est passée, ou le micro s'est débranché : personne n'a rien cliqué."""
    voice.go(VoiceState.WRITING, heard)
    voice.go(VoiceState.HEARD, heard)
    _settle()


def test_what_iris_stopped_hearing_by_herself_is_read_before_it_leaves(show: Show) -> None:
    voice = FakeVoice()
    actions = FakeActions(TABLE, voice=voice)
    screen = show(actions)
    _write(_request(screen), "Une table vendredi")
    _click(screen, "Parler")
    assert _STOPPED not in shown_text(screen)
    _let_iris_stop(voice, "et préviens Thomas")
    field = _request(screen)
    assert field.toPlainText() == "Une table vendredi et préviens Thomas"
    # Prêt à continuer : le clavier est dans le champ, à la fin.
    assert field.textCursor().atEnd() and screen.window().focusWidget() is field
    assert _STOPPED in shown_text(screen).splitlines()
    assert actions.asked == [] and voice.calls == ["listen", "take"]
    _click(screen, "Envoyer")
    assert actions.asked == ["Une table vendredi et préviens Thomas"]


@pytest.mark.parametrize("then", ["type", "send", "speak"])
def test_the_text_to_read_again_is_said_until_the_person_goes_on(show: Show, then: str) -> None:
    voice = FakeVoice()
    screen = show(FakeActions(voice=voice))
    _click(screen, "Parler")
    _let_iris_stop(voice, "Une table vendredi")
    assert _STOPPED in shown_text(screen)
    if then == "type":
        QTest.keyClicks(_request(screen), "!")
    else:
        _click(screen, "Envoyer" if then == "send" else "Parler")
    assert _STOPPED not in shown_text(screen)
    _come_back(screen)
    assert _STOPPED not in shown_text(screen)


def test_what_iris_heard_waits_for_the_page(show: Show) -> None:
    voice = FakeVoice()
    screen = show(FakeActions(voice=voice))
    _write(_request(screen), "Bonjour,")
    voice.go(VoiceState.WRITING, "une table vendredi")
    _click(screen, "Réglages")
    _let_iris_stop(voice, "une table vendredi")
    assert voice.calls == []
    # La page est détruite et reconstruite : le texte n'y revient pas deux fois, l'avis reste.
    for _ in range(2):
        _come_back(screen)
        assert _request(screen).toPlainText() == "Bonjour, une table vendredi"
        assert _STOPPED in shown_text(screen)
    assert voice.calls == ["take"]


def test_a_page_on_its_way_out_does_not_take_what_iris_heard(show: Show) -> None:
    """Encore là un instant après un changement d'onglet, elle l'emporterait avec elle."""
    voice = FakeVoice()
    screen = show(FakeActions(voice=voice))
    shown_button(screen, "Réglages").click()
    voice.go(VoiceState.HEARD, "Une table vendredi")
    _settle()
    _click(screen, "Demander")
    assert _request(screen).toPlainText() == "Une table vendredi"


def test_what_iris_heard_is_cut_like_a_paste(show: Show) -> None:
    voice = FakeVoice()
    screen = show(FakeActions(voice=voice))
    typed = "a" * (MAX_REQUEST_CHARS - 10)
    _write(_request(screen), typed)
    _let_iris_stop(voice, "une table vendredi")
    assert _request(screen).toPlainText() == f"{typed} une table"
    lines = shown_text(screen).splitlines()
    assert "600 lettres au plus, la fin n'y est pas" in lines and _STOPPED in lines


def test_the_keyboard_stays_in_a_card_when_iris_stops(show: Show) -> None:
    """« Terminer » oublié, la personne remplit déjà une fiche : la page ne remonte pas."""
    voice = FakeVoice()
    screen = show(FakeActions(TABLE, TABLE, MESSAGE, voice=voice))
    _click(screen, "Parler")
    message, area = _named(_cards(screen)[2], "Message"), scroll_area_of(screen)
    assert area is not None
    area.ensureWidgetVisible(message)
    message.setFocus()
    place = area.verticalScrollBar().value()
    assert place > 0
    _let_iris_stop(voice, "Une table vendredi")
    assert screen.window().focusWidget() is message
    assert area.verticalScrollBar().value() == place
    assert _request(screen).toPlainText() == "Une table vendredi"
    assert _STOPPED in shown_text(screen)


def test_the_page_goes_back_to_what_iris_heard_when_nobody_types(show: Show) -> None:
    """Le clavier est sur un bouton, plus bas : rien ne s'écrit sous les doigts."""
    voice = FakeVoice()
    screen = show(FakeActions(TABLE, TABLE, MESSAGE, voice=voice))
    _click(screen, "Parler")
    remove, area = shown_button(_cards(screen)[2], "Retirer"), scroll_area_of(screen)
    assert area is not None
    area.ensureWidgetVisible(remove)
    remove.setFocus()
    assert not _is_in_view(_request(screen))
    _let_iris_stop(voice, "Une table vendredi")
    assert _is_in_view(_request(screen))


@pytest.mark.parametrize(("share", "said"), [(-1.0, "0 %"), (0.42, "42 %"), (7.0, "100 %")])
def test_the_download_says_how_far_it_is(show: Show, share: float, said: str) -> None:
    voice = FakeVoice(VoiceState.DOWNLOADING)
    screen = show(FakeActions(voice=voice))
    voice.go(VoiceState.DOWNLOADING, share=share)
    assert said in shown_text(screen).splitlines()


def test_a_download_that_failed_is_tried_again(show: Show) -> None:
    voice = FakeVoice(VoiceState.NOT_INSTALLED)
    screen = show(FakeActions(voice=voice))
    _click(screen, "Télécharger")
    voice.go(VoiceState.FAILED)
    _click(screen, "Réessayer")
    assert voice.calls == ["download", "download"]


def test_the_microphone_closes_with_the_page(show: Show) -> None:
    voice = FakeVoice()
    screen = show(FakeActions(voice=voice))
    _click(screen, "Parler")
    _click(screen, "Historique")
    assert voice.calls == ["listen", "cancel"]
    # Un téléchargement, lui, continue.
    _click(screen, "Demander")
    voice.go(VoiceState.DOWNLOADING)
    _click(screen, "Historique")
    assert voice.calls == ["listen", "cancel"]


class _Minimised(QHideEvent):
    """Ce que Qt envoie quand la fenêtre est réduite."""

    def spontaneous(self) -> bool:
        return True


def test_the_microphone_stays_open_while_the_window_is_minimised(show: Show) -> None:
    """La personne parle encore. Elle a une demi-minute, comme d'habitude."""
    voice = FakeVoice()
    screen = show(FakeActions(voice=voice))
    _click(screen, "Parler")
    for zone in screen.findChildren(actions_voice_zone.VoiceZone):
        zone.hideEvent(_Minimised())
    assert voice.calls == ["listen"]


# ─── Historique ───


def _agree(monkeypatch: pytest.MonkeyPatch, page: Any, *answers: bool) -> list[str]:
    """Répond aux confirmations d'une page, dans l'ordre, et rend les questions posées."""
    asked: list[str] = []
    replies = iter(answers)

    def confirm(_parent: object, _title: str, question: str, *_: str, is_final: bool) -> bool:
        assert is_final
        asked.append(question)
        return next(replies)

    monkeypatch.setattr(page, "confirm", confirm)
    return asked


def test_the_history_says_what_and_when(show: Show) -> None:
    actions = FakeActions()
    screen = show(actions, "Historique")
    assert "Rien pour l'instant" in shown_text(screen) and not _has_button(screen, "Tout effacer")
    actions.history = (
        PastAction(NOW, "Table : La Table d'Ada", datetime(2027, 1, 1, 20)),
        PastAction(NOW, "Vacances", datetime(2027, 1, 1), True),
        PastAction(NOW, "Message à Thomas"),
    )
    actions.changed.emit()
    assert shown_text(screen).splitlines()[-6:] == [
        "Table : La Table d'Ada",
        "vendredi 1er janvier 2027 à 20:00 · noté le 29 décembre 2026",
        "Vacances",
        "vendredi 1er janvier 2027 · noté le 29 décembre 2026",
        "Message à Thomas",
        "Fait le 29 décembre 2026",
    ]


def test_a_history_that_does_not_open_is_not_said_empty(show: Show) -> None:
    actions = FakeActions()
    screen = show(actions, "Historique")
    actions.is_memory_broken = True
    actions.changed.emit()
    assert "Rien pour l'instant" not in shown_text(screen)
    assert "Ton historique ne s'ouvre pas" in shown_text(screen)
    # La panne vient après l'ouverture : ce qui a été lu reste affiché.
    actions.history = (PastAction(NOW, "Message à Thomas"),)
    actions.changed.emit()
    assert "Message à Thomas" in shown_text(screen)
    assert "Ton historique ne s'ouvre pas" not in shown_text(screen)


def test_the_history_is_cleared_after_a_question(
    show: Show, monkeypatch: pytest.MonkeyPatch
) -> None:
    actions = FakeActions()
    actions.history = (PastAction(NOW, "Message à Thomas"),)
    screen = show(actions, "Historique")
    asked = _agree(monkeypatch, actions_history_page, False, True)
    _click(screen, "Tout effacer")
    assert len(actions.history) == 1 and "Message à Thomas" in shown_text(screen)
    _click(screen, "Tout effacer")
    assert actions.history == () and "Rien pour l'instant" in shown_text(screen)
    assert len(asked) == 2


# ─── Réglages ───


def _switch(screen: ActionsScreen, name: str) -> None:
    switch = _named(screen, name)
    assert isinstance(switch, ToggleSwitch)
    QTest.mouseClick(switch, _LEFT)
    _settle()


def test_the_settings_are_saved_at_once(show: Show) -> None:
    voice = FakeVoice()
    actions = FakeActions(voice=voice)
    screen = show(actions, "Réglages")
    _switch(screen, "Module activé")
    assert actions.status is ModuleStatus.PAUSED and "En pause" in shown_text(screen)
    _switch(screen, "Module activé")
    assert actions.status is ModuleStatus.RUNNING
    _switch(screen, ACTIONS_AI_TITLE)
    assert not actions.ai_consent_granted
    _switch(screen, "Lire ses réponses à voix haute")
    assert voice.speaks


@pytest.mark.parametrize("has_voice", [True, False])
def test_reading_aloud_is_offered_only_when_iris_can(show: Show, has_voice: bool) -> None:
    voice = FakeVoice()
    voice.can_speak = False
    screen = show(FakeActions(voice=voice if has_voice else None), "Réglages")
    assert "Lire ses réponses à voix haute" not in shown_text(screen)


def test_the_name_for_bookings_is_kept(show: Show) -> None:
    actions = FakeActions()
    actions.booking_name = "Martin"
    screen = show(actions, "Réglages")
    name = _named(screen, "Ton nom")
    assert name.text() == "Martin"
    _write(name, "  Marie   Martin ")
    # Un autre changement n'efface pas ce qui se tape.
    actions.changed.emit()
    assert name.text() == "  Marie   Martin "
    QTest.keyClick(name, Qt.Key.Key_Return)
    assert actions.booking_name == "Marie Martin"
    # Collé avec un signe invisible.
    name.setText("\u200bMartin")
    QTest.keyClick(name, Qt.Key.Key_Return)
    assert actions.booking_name == "Martin"
    _write(name, "Ada")
    _click(screen, "Demander")
    assert actions.booking_name == "Ada"


def _fill_contact(screen: ActionsScreen, name: str, phone: str = "", email: str = "") -> None:
    for label, text in (
        ("Nom", name),
        ("Numéro de téléphone", phone),
        ("Adresse e-mail", email),
    ):
        _write(_named(screen, label), text)
    _click(screen, "Enregistrer")


def test_a_contact_is_added(show: Show) -> None:
    actions = FakeActions()
    screen = show(actions, "Réglages")
    assert "Aucun contact." in shown_text(screen)
    _click(screen, "Ajouter un contact")
    assert screen.window().focusWidget() is _named(screen, "Nom")
    _fill_contact(screen, "Thomas", "+33 6 12 34 56 78", "thomas@example.com")
    assert actions.contacts == (THOMAS,)
    assert "+33612345678 · thomas@example.com" in shown_text(screen)
    assert not _has_button(screen, "Enregistrer")


@pytest.mark.parametrize(
    ("contact", "problem"),
    [
        (("", "+33612345678"), actions_settings_page.NO_NAME),
        (("Lea",), actions_settings_page.NO_WAY),
        (("Lea", "612345678"), actions_settings_page.BAD_PHONE),
        (("Lea", "abc"), actions_settings_page.BAD_PHONE),
        (("Lea", "01 23 45 67 89,,4521"), actions_settings_page.BAD_PHONE),
        (("Lea", "", "lea"), actions_settings_page.BAD_EMAIL),
        (("Lea", "", "lea@example"), actions_settings_page.BAD_EMAIL),
        (("THOMAS", "+33611111111"), actions_settings_page.KNOWN_NAME),
    ],
)
def test_a_contact_that_cannot_be_used_is_refused(
    show: Show, contact: tuple[str, ...], problem: str
) -> None:
    actions = FakeActions()
    actions.contacts = (THOMAS,)
    screen = show(actions, "Réglages")
    _click(screen, "Ajouter un contact")
    _fill_contact(screen, *contact)
    assert problem in shown_text(screen) and actions.contacts == (THOMAS,)
    # Rien de ce qui est tapé n'est perdu.
    assert _named(screen, "Nom").text() == contact[0]
    _click(screen, "Annuler")
    assert problem not in shown_text(screen) and not _has_button(screen, "Enregistrer")


# Posés par WhatsApp, Excel ou une page web autour de ce qu'on y copie.
_HIDDEN = ("\u200b", "\u202a", "\ufeff")


@pytest.mark.parametrize("hidden", _HIDDEN)
def test_an_invisible_sign_does_not_make_another_person(show: Show, hidden: str) -> None:
    """Collé avec le nom, il remplaçait le vrai « Thomas » sans le dire."""
    actions = FakeActions()
    actions.contacts = (THOMAS,)
    screen = show(actions, "Réglages")
    _click(screen, "Ajouter un contact")
    _fill_contact(screen, "", "+33611111111")
    name = _named(screen, "Nom")
    name.setText(f"Thomas{hidden}")
    _click(screen, "Enregistrer")
    assert actions_settings_page.KNOWN_NAME in shown_text(screen)
    name.setText(hidden)
    _click(screen, "Enregistrer")
    assert actions_settings_page.NO_NAME in shown_text(screen)
    assert actions.contacts == (THOMAS,)


@pytest.mark.parametrize("hidden", _HIDDEN)
def test_an_invisible_sign_does_not_refuse_a_contact(show: Show, hidden: str) -> None:
    actions = FakeActions()
    screen = show(actions, "Réglages")
    _click(screen, "Ajouter un contact")
    for label, text in (
        ("Nom", "Thomas"),
        ("Numéro de téléphone", "+33 6 12 34 56 78"),
        ("Adresse e-mail", "thomas@example.com"),
    ):
        _named(screen, label).setText(f"{hidden}{text}{hidden}")
    _click(screen, "Enregistrer")
    assert actions.contacts == (THOMAS,)


@pytest.mark.parametrize("hidden", _HIDDEN)
def test_what_is_pasted_with_an_invisible_sign_reaches_the_person(show: Show, hidden: str) -> None:
    actions = FakeActions(Message(text="Salut", way=Way.WHATSAPP))
    actions.contacts = (JULIE,)
    screen = show(actions)
    QTest.keyClicks(_named(screen, "À qui"), "x")
    _named(screen, "À qui").textEdited.emit(f"{hidden}Julie{hidden}")
    assert actions.steps[0].action == Message("Julie", "Salut", "", Way.WHATSAPP, JULIE.phone)
    _named(screen, "Numéro de téléphone").textEdited.emit(f"{hidden}+33 6 12 34 56 78{hidden}")
    _click(screen, "Par e-mail")
    _named(screen, "Adresse e-mail").insertPlainText(f"{hidden}thomas@example.com{hidden}")
    message = actions.steps[0].action
    assert isinstance(message, Message)
    assert (message.phone, message.email) == (THOMAS.phone, THOMAS.email)
    assert missing_fields(message, NOW) == ()


def test_a_contact_is_corrected_and_renamed(show: Show) -> None:
    actions = FakeActions()
    actions.contacts = (THOMAS,)
    screen = show(actions, "Réglages")
    _click(screen, "Modifier")
    assert _named(screen, "Numéro de téléphone").text() == THOMAS.phone
    _fill_contact(screen, "Tom", "+33611111111", THOMAS.email)
    assert actions.contacts == (Contact("Tom", "+33611111111", THOMAS.email),)
    # Changer une majuscule n'est pas changer de personne.
    _click(screen, "Modifier")
    _fill_contact(screen, "TOM", "+33611111111")
    assert actions.contacts == (Contact("TOM", "+33611111111"),)


def test_a_contact_is_removed_after_a_question(show: Show, monkeypatch: pytest.MonkeyPatch) -> None:
    actions = FakeActions()
    actions.contacts = (THOMAS,)
    screen = show(actions, "Réglages")
    asked = _agree(monkeypatch, actions_settings_page, False, True)
    _click(screen, "Retirer")
    assert actions.contacts == (THOMAS,) and "Thomas" in asked[0]
    _click(screen, "Retirer")
    assert actions.contacts == () and "Aucun contact." in shown_text(screen)


def test_a_contact_the_pc_refuses_is_not_lost(show: Show) -> None:
    actions = FakeActions()
    actions.contacts = (THOMAS,)
    actions.is_memory_broken = True
    screen = show(actions, "Réglages")
    _click(screen, "Modifier")
    _fill_contact(screen, "Tom", "+33611111111")
    assert "Ton PC a refusé d'enregistrer" in shown_text(screen)
    assert _named(screen, "Nom").text() == "Tom" and actions.contacts == (THOMAS,)


def test_what_the_pc_refuses_is_said(show: Show, monkeypatch: pytest.MonkeyPatch) -> None:
    """Le coffre répond, mais le disque est plein : rien d'autre ne le montrerait."""
    refused = "Ton PC a refusé d'enregistrer"
    actions = FakeActions()
    actions.contacts, actions.booking_name = (THOMAS,), "Martin"
    actions.history = (PastAction(NOW, "Table : Chez Ada"),)
    actions.is_disk_full = True
    screen = show(actions, "Historique")
    _agree(monkeypatch, actions_history_page, True, True)
    _click(screen, "Tout effacer")
    assert refused in shown_text(screen) and "Table : Chez Ada" in shown_text(screen)

    _click(screen, "Réglages")
    assert refused not in shown_text(screen)
    _agree(monkeypatch, actions_settings_page, True, True)
    _click(screen, "Retirer")
    assert refused in shown_text(screen) and actions.contacts == (THOMAS,)
    actions.is_disk_full = False
    _click(screen, "Retirer")
    assert refused not in shown_text(screen) and actions.contacts == ()

    actions.is_disk_full = True
    name = _named(screen, "Ton nom")
    _write(name, "Durand")
    QTest.keyClick(name, Qt.Key.Key_Return)
    assert refused in shown_text(screen) and name.text() == "Durand"
    actions.is_disk_full = False
    QTest.keyClick(name, Qt.Key.Key_Return)
    assert refused not in shown_text(screen) and actions.booking_name == "Durand"

    _click(screen, "Historique")
    _agree(monkeypatch, actions_history_page, True)
    _click(screen, "Tout effacer")
    assert refused not in shown_text(screen) and "Rien pour l'instant" in shown_text(screen)


def test_the_form_of_a_contact_comes_into_view(show: Show) -> None:
    """Il s'ouvre sous la liste : avec douze contacts, il était hors de l'écran."""
    actions = FakeActions()
    actions.contacts = tuple(Contact(f"Ami {n:02}", THOMAS.phone) for n in range(12))
    screen = show(actions, "Réglages")
    _click(screen, "Ajouter un contact")
    form = screen.findChild(actions_settings_page._ContactForm)
    assert form is not None and _is_in_view(form)


def test_contacts_that_do_not_open_are_not_said_missing(show: Show) -> None:
    actions = FakeActions()
    actions.is_memory_broken = True
    screen = show(actions, "Réglages")
    assert "Tes contacts ne s'ouvrent pas pour l'instant." in shown_text(screen)
    assert "Aucun contact." not in shown_text(screen)
    actions.is_memory_broken = False
    actions.changed.emit()
    assert "Aucun contact." in shown_text(screen)


def test_a_full_list_of_contacts_says_so(show: Show) -> None:
    """« Ton PC a refusé » ferait chercher une panne qui n'existe pas."""
    actions = FakeActions()
    people = (Contact(f"Ami {n:03}", THOMAS.phone) for n in range(MAX_CONTACTS))
    actions.contacts = tuple(people)
    screen = show(actions, "Réglages")
    _click(screen, "Ajouter un contact")
    _fill_contact(screen, "Thomas", THOMAS.phone)
    assert "Iris garde 5 000 contacts au plus." in shown_text(screen)
    assert _named(screen, "Nom").text() == "Thomas"
    assert len(actions.contacts) == MAX_CONTACTS


# ─── Une longue liste ───


def _names(screen: ActionsScreen) -> list[str]:
    """Les personnes affichées, de haut en bas."""
    rows = screen.findChildren(actions_settings_page._ContactRow)
    return [row._name.text() for row in rows if row.isVisibleTo(screen)]


def test_a_long_list_shows_the_first_ones_and_says_how_many(show: Show) -> None:
    """Deux mille lignes figeaient la fenêtre une demi-minute."""
    actions = FakeActions()
    people = tuple(Contact(f"Ami {n:04}", f"+336{n:08}") for n in range(2_000))
    actions.contacts = people
    screen = show(actions, "Réglages")
    first = [one.name for one in people[: actions_settings_page.MAX_ROWS]]
    assert _names(screen) == first
    assert "Contacts : 2 000. Les 20 premiers sont affichés" in shown_text(screen)
    _write(_named(screen, "Chercher un contact"), "ami 19")
    assert _names(screen)[0] == "Ami 0019" and len(_names(screen)) == len(first)
    assert "Trouvés : 139 sur 2 000. Les 20 premiers" in shown_text(screen)
    _write(_named(screen, "Chercher un contact"), "")
    assert _names(screen) == first
    # Les mêmes lignes ont resservi.
    assert len(screen.findChildren(actions_settings_page._ContactRow)) == len(first)


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("helene", ["Hélène Durand"]),
        ("DURAND", ["Hélène Durand", "Martial Durand"]),
        # Dans n'importe quel ordre, et par un bout de mot, de numéro ou d'adresse.
        ("durand mar", ["Martial Durand"]),
        ("3344", ["Zoé"]),
        ("zoe@", ["Zoé"]),
        ("  ", ["Hélène Durand", "Martial Durand", "Zoé"]),
        ("inconnu", []),
    ],
)
def test_someone_is_found_in_the_list(show: Show, typed: str, found: list[str]) -> None:
    actions = FakeActions()
    actions.contacts = (
        Contact("Hélène Durand", "+33611111111"),
        Contact("Martial Durand", "+33622222222"),
        Contact("Zoé", "+33633334444", "zoe@example.com"),
    )
    screen = show(actions, "Réglages")
    assert "Contacts : 3." in shown_text(screen).splitlines()
    _write(_named(screen, "Chercher un contact"), typed)
    assert _names(screen) == found
    assert ("Personne ne correspond à ta recherche." in shown_text(screen)) is (not found)


def test_the_button_of_a_line_is_about_the_person_it_shows(
    show: Show, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La même ligne montre quelqu'un d'autre après une recherche."""
    actions = FakeActions()
    actions.contacts = (JULIE, THOMAS)
    screen = show(actions, "Réglages")
    _write(_named(screen, "Chercher un contact"), "thomas")
    asked = _agree(monkeypatch, actions_settings_page, True)
    QTest.mouseClick(_named(screen, "Retirer : Thomas"), _LEFT)
    _settle()
    assert "Thomas" in asked[0] and actions.contacts == (JULIE,)
    # La recherche reste, et dit que personne d'autre n'y répond.
    assert _names(screen) == [] and "Personne ne correspond" in shown_text(screen)
    _write(_named(screen, "Chercher un contact"), "")
    _click(screen, "Modifier")
    assert _named(screen, "Nom").text() == "Julie"


# ─── Contacts d'un compte ───

_FROM_GOOGLE = replace(THOMAS, source="google")


def test_a_contact_of_an_account_says_where_it_comes_from(show: Show) -> None:
    """Modifié ou retiré ici, il reviendrait à la lecture suivante."""
    actions = FakeActions()
    actions.contacts = (JULIE, _FROM_GOOGLE, Contact("Zoé", "+33633333333", source="icloud"))
    screen = show(actions, "Réglages")
    assert _names(screen) == ["Julie", "Thomas", "Zoé"]
    told = shown_text(screen).splitlines()
    assert told.count("Google") == told.count("iCloud") == 1
    changes = {"Modifier", "Retirer"}
    named = {part.accessibleName() for part in screen.findChildren(QPushButton) if part.isVisible()}
    assert {name for name in named if name.partition(" : ")[0] in changes} == {
        "Modifier : Julie",
        "Retirer : Julie",
    }
    # La même ligne montre ensuite quelqu'un d'autre.
    _write(_named(screen, "Chercher un contact"), "thomas")
    assert not _has_button(screen, "Modifier") and "Google" in shown_text(screen)
    _write(_named(screen, "Chercher un contact"), "julie")
    assert _has_button(screen, "Modifier") and "Google" not in shown_text(screen)


def test_a_name_of_an_account_can_be_written_by_hand(show: Show) -> None:
    """C'est la façon de corriger un numéro du compte. Un compte plein n'empêche rien non plus."""
    actions = FakeActions()
    many = (Contact(f"Ami {n:04}", THOMAS.phone, source="google") for n in range(MAX_CONTACTS))
    actions.contacts = (_FROM_GOOGLE, *many)
    actions.keep_contact = lambda contact, old="": kept.append(contact) or True  # type: ignore
    kept: list[Contact] = []
    screen = show(actions, "Réglages")
    _click(screen, "Ajouter un contact")
    _fill_contact(screen, "Thomas", "+33611111111")
    assert kept == [Contact("Thomas", "+33611111111")]
    assert actions_settings_page.KNOWN_NAME not in shown_text(screen)


def test_a_broken_memory_can_start_over(show: Show, monkeypatch: pytest.MonkeyPatch) -> None:
    actions = FakeActions()
    actions.contacts, actions.booking_name = (THOMAS,), "Martin"
    screen = show(actions, "Réglages")
    assert "Rien ne peut être retenu" not in shown_text(screen)
    actions.is_memory_broken, actions.can_start_over = True, False
    actions.changed.emit()
    assert "Rien ne peut être retenu" in shown_text(screen)
    asked = _agree(monkeypatch, actions_settings_page, False, True, True)
    _click(screen, "Repartir à zéro")
    assert ("start_memory_over", 0) not in actions.calls
    assert "mis de côté, pas effacé" in asked[0]
    # Le coffre ne répond toujours pas.
    _click(screen, "Repartir à zéro")
    assert "ne répond toujours pas." in shown_text(screen)
    assert actions.contacts == (THOMAS,)
    actions.can_start_over = True
    _click(screen, "Repartir à zéro")
    assert "Rien ne peut être retenu" not in shown_text(screen)
    assert actions.contacts == () and _named(screen, "Ton nom").text() == ""


def test_a_memory_that_opens_again_has_not_failed(
    show: Show, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le coffre répond de nouveau : rien n'est remis à zéro, et tout revient."""
    actions = FakeActions()
    actions.is_memory_broken = True
    screen = show(actions, "Réglages")

    def open_again() -> bool:
        actions.is_memory_broken, actions.contacts = False, (THOMAS,)
        actions.changed.emit()
        return False

    monkeypatch.setattr(actions, "start_memory_over", open_again)
    _agree(monkeypatch, actions_settings_page, True)
    _click(screen, "Repartir à zéro")
    assert "Rien ne peut être retenu" not in shown_text(screen)
    assert "Thomas" in shown_text(screen)
    # Une autre panne, plus tard, ne reprend pas la phrase d'un essai raté.
    actions.is_memory_broken = True
    actions.changed.emit()
    assert "Rien ne peut être retenu" in shown_text(screen)
    assert "ne répond toujours pas." not in shown_text(screen)


# ─── Lisible par tous ───

_LONG = ("Le grand restaurant de la gare au bord de l'eau et ses jardins " * 3)[:MAX_SHORT_CHARS]
_WORD = ("Anticonstitutionnellement" * 5)[:MAX_SHORT_CHARS]
_TEXT = ("On se retrouve vendredi soir vers vingt heures devant le restaurant. " * 40)[
    :MAX_TEXT_CHARS
]
# La page d'Iris quand la fenêtre est à sa plus petite taille, barre de défilement comprise.
_NARROWEST_PX = 736


def _full_module() -> FakeActions:
    """Un module plein à craquer : des fiches de toutes les sortes, dans tous les états."""
    voice = FakeVoice(VoiceState.NOT_INSTALLED)
    booking = Booking(BookingKind.OTHER, _LONG, _WORD, _LONG, FRIDAY, time(20), 50)
    actions = FakeActions(
        booking,
        replace(booking, what=_WORD, way=Way.PHONE, phone="01 42 34 56 78 poste 1234"),
        Message(_LONG, _TEXT, _WORD, Way.EMAIL, "", "a" * 100 + "@example.com"),
        Message(_WORD, _WORD, way=Way.WHATSAPP, phone="612345678"),
        NewEvent(_WORD, _LONG, date(2026, 12, 1), time(9), 90),
        NewTask(_LONG),
        *(booking, replace(booking, way=Way.PHONE, phone="1" * MAX_SHORT_CHARS), MESSAGE),
        *(NewEvent(_LONG, _WORD, FRIDAY), _COPY, NewTask(_WORD)),
        *(
            Booking(BookingKind.TABLE),
            Booking(BookingKind.CINEMA),
            Message(),
            NewEvent(),
            NewTask(),
        ),
        Booking(BookingKind.TABLE, _LONG, _WORD, _LONG, FRIDAY, time(20), 2),
        Booking(BookingKind.CINEMA, _WORD, _LONG, day=FRIDAY, people=2),
        voice=voice,
    )
    actions.request, actions.is_partly_read = (_LONG + _WORD)[:MAX_REQUEST_CHARS], True
    actions.booking_name = _WORD
    for step_id, status in (
        *((7, StepStatus.OPENED), (8, StepStatus.OPENED), (9, StepStatus.OPENED)),
        *((10, StepStatus.WORKING), (11, StepStatus.DONE), (12, StepStatus.DONE)),
    ):
        actions.put(step_id, status=status)
    actions.put(7, problem=StepProblem.NOT_SAVED)
    actions.put(9, problem=StepProblem.NOT_OPENED, is_text_copied=True)
    actions.put(18, is_corrected=True)
    actions.put(19, status=StepStatus.OPENED, is_corrected=True)
    actions.contacts = (Contact(_LONG, "+33612345678", "a" * 100 + "@example.com"), THOMAS)
    actions.history = (
        PastAction(NOW, _LONG, datetime(2027, 1, 1, 20)),
        PastAction(NOW, _WORD, datetime(2027, 1, 1), True),
    )
    actions.is_memory_broken = True
    return actions


def _cut(screen: ActionsScreen) -> list[str]:
    """Ce qui dépasse de la page, ou ne montre pas tout son texte."""
    found = []
    for part in screen.findChildren(QWidget):
        if not part.isVisibleTo(screen) or part.window() is not screen.window():
            continue
        name = f"{type(part).__name__} {part.accessibleName() or getattr(part, 'text', str)()}"
        if part.mapTo(screen, QPoint(part.width(), 0)).x() > screen.width():
            found.append(f"dépasse : {name}")
        if isinstance(part, QPushButton) and part.width() < part.sizeHint().width():
            found.append(f"écrasé : {name}")
        if isinstance(part, QLabel) and part.height() < part.heightForWidth(part.width()):
            found.append(f"coupé : {name}")
        if isinstance(part, QPlainTextEdit) and part.verticalScrollBar().maximum() > 0:
            found.append(f"défile : {name}")
    return found


@pytest.mark.parametrize("language", ["fr", "en"])
@pytest.mark.parametrize("tab", TABS)
def test_nothing_is_cut_in_the_smallest_window(show: Show, tab: str, language: str) -> None:
    if "Segoe UI" not in QFontDatabase.families():
        pytest.skip("largeurs vérifiables seulement avec la vraie police de l'app")
    translator.set_language(language)
    shown = tab if language == "fr" else _EN_TRANSLATIONS[tab]
    screen = show(_full_module(), shown, width=_NARROWEST_PX)
    area = scroll_area_of(screen)
    assert area is not None and screen.width() == area.viewport().width()
    assert _cut(screen) == []


def test_words_from_outside_are_shown_as_they_are(show: Show) -> None:
    """Un titre venu de l'IA ne doit ni changer la page, ni aller chercher une image."""
    trap = '<b>Ada</b><img src="https://example.com/a.png">'
    actions = FakeActions(
        replace(_CALL, place=trap, phone=trap + "1"), Message(trap, trap), _CALL, NewEvent(trap)
    )
    actions.request, actions.booking_name = trap, trap
    actions.put(3, action=replace(_CALL, place=trap, phone=trap + "1"), status=StepStatus.OPENED)
    actions.put(4, status=StepStatus.DONE)
    actions.contacts = (Contact(trap, trap, trap),)
    actions.history = (PastAction(NOW, trap),)
    screen = show(actions)
    count = 0
    for tab in TABS:
        _click(screen, tab)
        for label in screen.findChildren(QLabel):
            if "<b>" in label.text() and label.isVisibleTo(screen):
                count += 1
                assert label.textFormat() is Qt.TextFormat.PlainText
    assert count >= 7


def _tab_through(screen: ActionsScreen) -> list[QWidget]:
    """Tout ce que la touche Tab atteint, depuis la demande jusqu'à la fin de la page."""
    start = _request(screen)
    start.setFocus()
    seen: list[QWidget] = [start]
    for _ in range(80):
        QTest.keyClick(seen[-1], Qt.Key.Key_Tab)
        reached = QApplication.focusWidget()
        assert reached is not None
        if not screen._page.isAncestorOf(reached):
            break
        if reached is not seen[-1]:
            seen.append(reached)
    return seen


def test_the_tab_key_follows_the_page(show: Show) -> None:
    actions = FakeActions(TABLE, voice=FakeVoice())
    screen = show(actions)
    _write(_request(screen), "Et préviens Thomas")
    # Ajoutées après coup, et reconstruites : Qt les mettrait à la fin.
    actions.add(DENTIST)
    actions.put(1, action=replace(TABLE, people=3))
    _settle()
    seen = _tab_through(screen)
    places = [part.mapTo(screen, QPoint()) for part in seen]
    assert places == sorted(places, key=lambda place: (place.y() // 40, place.x()))
    # Tout ce qui se clique est atteint, sauf les choix voisins : les flèches y mènent.
    names = {part.accessibleName() or part.text() for part in seen}  # type: ignore[attr-defined]
    assert {"Envoyer", "Nouvelle fiche : Tâche", "Restaurant", "Personnes", "Titre"} <= names
    assert {
        "Confirmer et ouvrir Google Maps : Table : La Table d'Ada",
        "Retirer : Dentiste",
    } <= names
    # Tout est fait : le bouton qui range les fiches vient après elles.
    actions.put(1, status=StepStatus.DONE)
    actions.put(2, status=StepStatus.DONE)
    _settle()
    *_, last_card, end = _tab_through(screen)
    assert last_card.accessibleName() == "Masquer : Dentiste"
    assert end is shown_button(screen, "Tout masquer")


@pytest.mark.parametrize("tab", TABS)
def test_everything_that_can_be_used_has_a_name(show: Show, tab: str) -> None:
    screen = show(_full_module(), tab)
    if tab == "Réglages":
        _click(screen, "Ajouter un contact")
    usable = (QPushButton, QLineEdit, QPlainTextEdit, ToggleSwitch, StepCard)
    parts = [
        part
        for part in screen.findChildren(QWidget)
        if isinstance(part, usable) and part.isVisibleTo(screen)
    ]
    assert len(parts) > 3
    nameless = [
        part
        for part in parts
        # Le champ que Qt met dans une heure : c'est l'heure qui porte le nom.
        if part.objectName() != "qt_spinbox_lineedit"
        and not (part.accessibleName() or getattr(part, "text", str)())
    ]
    assert nameless == []


def test_every_text_exists_in_english() -> None:
    texts = {ACTIONS_AI_TITLE, ACTIONS_AI_DESCRIPTION, NOT_UNDERSTOOD, *TABS, *EXAMPLES}
    texts |= {name for name, _blank in BLANKS}
    for names in (
        actions_form.WAY_NAMES,
        actions_form.TASK_NAMES,
        actions_form.WHAT_NAMES,
        actions_form.PLACE_NAMES,
        actions_form.WRONG_NOTES,
        actions_step_card.OPENED_TEXTS,
        actions_voice_zone.VOICE_TEXTS,
        actions_settings_page.WAKE_TEXTS,
    ):
        texts |= set(names.values())
    texts |= {actions_form.TO_FILL, actions_form.WHICH_ONE, actions_form.MORE_PEOPLE}
    texts |= {actions_form.TO_SAY_HINT, *CALL_PROBLEMS.values()}
    texts |= set(actions_step_card.CARD_TEXTS)
    texts |= {actions_fields.TOO_LONG, actions_ask_page.CORRECTION, actions_ask_page.TO_READ_AGAIN}
    texts |= {text for outcome in actions_step_card.OUTCOMES for text in outcome}
    texts |= {
        value
        for name, value in vars(actions_settings_page).items()
        if name.isupper() and not name.startswith("_") and isinstance(value, str)
    }
    for source in (
        *(actions_ask_page, actions_fields, actions_form, actions_history_page, actions_screen),
        *(actions_settings_page, actions_step_card, actions_voice_zone),
    ):
        for node in ast.walk(ast.parse(inspect.getsource(source))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
                (argument,) = node.args
                if isinstance(argument, ast.Constant):
                    texts.add(argument.value)
    assert len(texts) > 120
    assert texts - {""} - set(_EN_TRANSLATIONS) == set()


def test_no_french_is_left_in_english(show: Show) -> None:
    """Un texte bien traduit, mais affiché sans passer par la traduction."""
    translator.set_language("en")
    screen = show(_full_module(), "Ask")
    for tab in ("Ask", "History", "Settings"):
        _click(screen, tab)
        shown = {*shown_text(screen).splitlines(), *_button_texts(screen)}
        assert len(shown) > 5
        french = {text for text in shown if _EN_TRANSLATIONS.get(text, text) != text}
        assert french == set()


@pytest.mark.parametrize("name", list(THEMES))
def test_the_screen_exists_in_every_theme(show: Show, name: str) -> None:
    theme_manager.set_theme(name)
    screen = show(_full_module())
    for tab in TABS:
        _click(screen, tab)
        assert not screen.grab().isNull()


# ─── Avec le vrai module ───


def test_a_call_typed_with_spaces_is_confirmed(show: Show, tmp_path: Path) -> None:
    bench = ActionsBench(tmp_path)
    screen = show(bench.actions)
    _click(screen, "Table")
    card = _cards(screen)[0]
    _write(_named(card, "Restaurant"), "La Table d'Ada")
    _pick_day(card, FRIDAY)
    _click(card, "Choisir l'heure")
    _write(_named(card, "Personnes"), "2")
    _click(card, "Par téléphone")
    assert "Il me manque le numéro de téléphone." in shown_text(card)
    _write(_named(card, "Numéro de téléphone"), "04 76 00 00 00")
    _click(card, "Confirmer et voir quoi dire")
    assert "04 76 00 00 00" in shown_text(card).splitlines()
    assert "Je voudrais réserver une table pour 2 personnes" in shown_text(card)
    _click(card, "C'est réservé")
    assert [event.title for event in bench.diary.events] == ["Table : La Table d'Ada"]
    assert "C'est dans ton agenda." in shown_text(card) and "Tout est prêt" in shown_text(screen)
    assert bench.desktop.opened == []
    _click(screen, "Historique")
    assert "Table : La Table d'Ada" in shown_text(screen)


def test_a_contact_is_called_in_two_clicks(show: Show, tmp_path: Path) -> None:
    """Son nom suffit : le numéro vient du carnet, et rien ne part avant le clic."""
    bench = ActionsBench(tmp_path, contacts=(Contact("Thomas", "+33612345678"),))
    screen = show(bench.actions)
    _click(screen, "Appel")
    card = _cards(screen)[0]
    assert "Il me manque le numéro de téléphone." in shown_text(card)
    # Ni texte à écrire, ni « Facultatif » : un appel a besoin d'un numéro.
    assert _cell_names(card) == ["À qui", "Par quel moyen", "Numéro de téléphone"]
    _write(_named(card, "À qui"), "Thomas")
    assert "Appel à Thomas" in shown_text(card) and bench.desktop.opened == []
    _click(card, "Confirmer et appeler")
    assert bench.desktop.opened == ["tel:+33612345678"]
    assert "+33612345678" in shown_text(card).splitlines()
    _click(card, "C'est fait")
    assert "C'est fait." in shown_text(card) and "Tout est prêt" in shown_text(screen)


def test_a_message_keeps_its_text_while_a_call_is_chosen(show: Show) -> None:
    """« Par téléphone », puis « WhatsApp » : ce qui était écrit est toujours là."""
    actions = FakeActions(MESSAGE)
    screen = show(actions)
    _click(screen, "Par téléphone")
    assert "Message" not in _cell_names(_cards(screen)[0])
    assert shown_button(screen, "Confirmer et appeler").isEnabled()
    _click(screen, "WhatsApp")
    assert "Message" in _cell_names(_cards(screen)[0])
    assert actions.steps[0].action == MESSAGE


def test_a_number_without_its_country_is_not_written_to(show: Show, tmp_path: Path) -> None:
    bench = ActionsBench(tmp_path)
    screen = show(bench.actions)
    _click(screen, "Message")
    card = _cards(screen)[0]
    _write(_named(card, "Message"), "On dîne vendredi ?")
    _click(card, "WhatsApp")
    _write(_named(card, "Numéro de téléphone"), "612345678")
    assert "Vérifie le numéro : il commence par l'indicatif du pays" in shown_text(card)
    _click(card, "Confirmer et ouvrir WhatsApp")
    assert bench.desktop.opened == []
    _write(_named(card, "Numéro de téléphone"), "+33 6 12 34 56 78")
    _click(card, "Confirmer et ouvrir WhatsApp")
    (opened,) = bench.desktop.opened
    assert "33612345678" in opened
    assert "Le message est prêt dans WhatsApp." in shown_text(card)


def test_a_long_message_is_copied_and_said_so(show: Show, tmp_path: Path) -> None:
    """Avant le clic, puis après, avec ce que le vrai lien laisse de côté."""
    bench = ActionsBench(tmp_path)
    screen = show(bench.actions)
    _click(screen, "Message")
    (card,) = _cards(screen)
    text = "Rendez-vous à la fête d'été ! " * 60
    _write(_named(card, "Message"), text)
    _click(card, "WhatsApp")
    assert "Iris le copie. Tu le colles, puis tu appuies sur Envoyer." in shown_text(card)
    _click(card, "Confirmer et ouvrir WhatsApp")
    assert bench.desktop.copied == [text] and len(bench.desktop.opened) == 1
    assert "Iris l'a copié. Colle-le, puis appuie sur Envoyer." in shown_text(card)


def test_the_ai_corrects_the_card_that_is_shown(show: Show, tmp_path: Path) -> None:
    later = replace(TABLE, time=time(21))
    bench = ActionsBench(tmp_path, (TABLE, DENTIST), Reading((later, None)))
    screen = show(bench.actions)
    for request in ("Une table vendredi,\net le dentiste", "Plutôt à 21 h, sans le dentiste"):
        _ask(screen, request)
        let_ai_finish()
        _settle()
        assert _request(screen).toPlainText() == ""
    (card,) = _cards(screen)
    assert "21:00" in shown_text(card)
    _click(card, "Confirmer et ouvrir Google Maps")
    assert len(bench.desktop.opened) == 1 and "C'est réservé" in _button_texts(card)


def test_the_person_turns_hi_iris_on(show: Show) -> None:
    """Éteint au départ : le micro resterait ouvert. L'écran dit toujours où en est l'écoute."""
    actions = FakeActions()
    actions.hands_free = listening = FakeHandsFree()
    screen = show(actions, "Réglages")
    title = actions_settings_page.HANDS_FREE_TITLE

    def switch() -> ToggleSwitch:
        found = [one for one in screen.findChildren(ToggleSwitch) if one.accessibleName() == title]
        # Le dernier : la page reconstruite n'a pas encore effacé l'ancien.
        return found[-1]

    assert not switch().isChecked()
    assert "Le micro reste ouvert tant que c'est allumé." in shown_text(screen)
    QTest.mouseClick(switch(), _LEFT)
    assert listening.is_on
    assert "Iris t'écoute." in shown_text(screen)
    for state, text in actions_settings_page.WAKE_TEXTS.items():
        listening.go(state)
        assert text in shown_text(screen)


@pytest.mark.parametrize("is_direct", [True, False])
def test_the_setting_says_who_starts_the_call(show: Show, is_direct: bool) -> None:
    """Sous macOS et Linux, l'appli d'appels demande de valider."""
    actions = FakeActions()
    actions.hands_free = listening = FakeHandsFree()
    listening.is_direct = is_direct
    text = shown_text(show(actions, "Réglages"))
    assert ("l'appel part sans un clic" in text) is is_direct
    assert ("et tu valides" in text) is not is_direct


def test_without_hi_iris_nothing_is_offered(show: Show) -> None:
    screen = show(FakeActions(), "Réglages")
    assert actions_settings_page.HANDS_FREE_TITLE not in shown_text(screen)
