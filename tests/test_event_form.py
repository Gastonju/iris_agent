"""Tests de la fenêtre qui modifie un évènement en ligne."""

from __future__ import annotations

import ast
import inspect
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import datetime

import pytest
from PySide6.QtCore import QDate, Qt, QTime, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QWidget

from shared.agenda import Event, EventKey
from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import event_form
from shared.launcher.event_form import _EventForm, _MomentField, ask_event
from shared.ui_theme.theme import DEFAULT_THEME_NAME, THEMES, theme_manager

KEY = EventKey("a", "1", "google")
COURSE = Event(
    "Macro", "Amphi B", datetime(2027, 1, 18, 9), datetime(2027, 1, 18, 10, 30), False, KEY
)
HOLIDAYS = Event("Vacances", "", datetime(2027, 1, 18), datetime(2027, 1, 21), True, KEY)


@pytest.fixture
def window(qt_app: QApplication) -> Iterator[QWidget]:
    window = QWidget()
    window.resize(900, 600)
    yield window
    window.deleteLater()
    theme_manager.set_theme(DEFAULT_THEME_NAME)
    translator.set_language(DEFAULT_LANGUAGE)


def _ask(window: QWidget, event: Event, act: Callable[[_EventForm], None]) -> Event | None:
    """Ouvre la fenêtre, et agit dedans comme l'utilisateur."""

    def _act() -> None:
        form = QApplication.activeModalWidget()
        assert isinstance(form, _EventForm)
        try:
            act(form)
        finally:
            # Une vérification ratée ne doit pas laisser le test attendre pour toujours.
            if form.isVisible():
                form.reject()

    QTimer.singleShot(0, _act)
    return ask_event(window, event, "Le changement se fait aussi dans Google Agenda.")


def _click(form: _EventForm, text: str) -> None:
    next(button for button in form.findChildren(QPushButton) if button.text() == text).click()


def _write(field: QLineEdit, text: str) -> None:
    field.selectAll()
    field.insert(text)


def _pick(field: _MomentField, day: QDate) -> None:
    field._day.calendar.setSelectedDate(day)
    field._day.calendar.clicked.emit(day)


def test_saving_without_a_change_gives_the_same_event(window: QWidget) -> None:
    # Le texte d'un autre peut être fait de caractères que Qt compte autrement.
    odd = Event("🎓" * 150, "  A  ", *COURSE.span, KEY)
    for event in (COURSE, HOLIDAYS, odd):
        assert _ask(window, event, lambda form: _click(form, "Enregistrer")) == event


def test_the_button_says_that_guests_are_told(window: QWidget) -> None:
    meeting = replace(COURSE, tells_guests=True)

    def _act(form: _EventForm) -> None:
        assert "Enregistrer" not in {button.text() for button in form.findChildren(QPushButton)}
        _write(form._place, "Salle 3")
        _click(form, "Enregistrer et prévenir")

    assert _ask(window, meeting, _act) == replace(meeting, place="Salle 3")


def test_giving_up_gives_nothing(window: QWidget) -> None:
    def _act(form: _EventForm) -> None:
        _write(form._title, "Micro")
        _click(form, "Annuler")

    assert _ask(window, COURSE, _act) is None


def test_the_title_and_the_place_are_changed(window: QWidget) -> None:
    def _act(form: _EventForm) -> None:
        _write(form._title, "  Micro   2 ")
        _write(form._place, "")
        _click(form, "Enregistrer")

    assert _ask(window, COURSE, _act) == Event("Micro 2", "", *COURSE.span, KEY)


def test_moving_the_start_keeps_the_length(window: QWidget) -> None:
    def _act(form: _EventForm) -> None:
        _pick(form._starts, QDate(2027, 1, 20))
        form._starts._time.setTime(QTime(23, 0))
        _click(form, "Enregistrer")

    moved = _ask(window, COURSE, _act)
    assert moved is not None
    assert moved.span == (datetime(2027, 1, 20, 23), datetime(2027, 1, 21, 0, 30), False)


def test_a_start_chosen_with_the_keyboard_keeps_the_length(window: QWidget) -> None:
    def _act(form: _EventForm) -> None:
        # Les flèches changent le jour choisi, sans aucun clic.
        form._starts._day.calendar.setSelectedDate(QDate(2027, 1, 11))
        _click(form, "Enregistrer")

    moved = _ask(window, COURSE, _act)
    assert moved is not None
    assert moved.span == (datetime(2027, 1, 11, 9), datetime(2027, 1, 11, 10, 30), False)


def test_an_end_before_the_start_is_refused(window: QWidget) -> None:
    def _act(form: _EventForm) -> None:
        form._ends._time.setTime(QTime(8, 0))
        _click(form, "Enregistrer")
        assert form.isVisible() and form._problem.isVisible()
        form._ends._time.setTime(QTime(9, 0))
        _click(form, "Enregistrer")

    kept = _ask(window, COURSE, _act)
    assert kept is not None and kept.starts == kept.ends


def test_whole_days_show_their_last_day(window: QWidget) -> None:
    def _act(form: _EventForm) -> None:
        assert not form._ends.shows_time
        assert form._ends._day.date.day == 20
        _pick(form._ends, QDate(2027, 1, 17))
        _click(form, "Enregistrer")
        assert form._problem.isVisible()
        _pick(form._ends, QDate(2027, 1, 18))
        _click(form, "Enregistrer")

    kept = _ask(window, HOLIDAYS, _act)
    assert kept is not None
    assert kept.span == (datetime(2027, 1, 18), datetime(2027, 1, 19), True)


def test_an_event_becomes_a_whole_day_and_back(window: QWidget) -> None:
    def _act(form: _EventForm) -> None:
        had_times = form._ends.shows_time
        QTest.mouseClick(form._all_day, Qt.MouseButton.LeftButton)
        assert form._starts.shows_time is form._ends.shows_time is not had_times
        _click(form, "Enregistrer")

    whole = _ask(window, COURSE, _act)
    assert whole is not None
    assert whole.span == (datetime(2027, 1, 18), datetime(2027, 1, 19), True)
    back = _ask(window, whole, _act)
    assert back is not None
    assert back.span == (datetime(2027, 1, 18, 9), datetime(2027, 1, 18, 10), False)


@pytest.mark.parametrize("name", list(THEMES))
def test_the_window_opens_in_every_theme(window: QWidget, name: str) -> None:
    theme_manager.set_theme(name)

    def _look(form: _EventForm) -> None:
        assert not form.grab().isNull()
        assert "Google Agenda" in " ".join(label.text() for label in form.findChildren(QLabel))

    _ask(window, COURSE, _look)


def test_every_text_is_translated() -> None:
    calls = ast.walk(ast.parse(inspect.getsource(event_form)))
    texts = {
        call.args[0].value
        for call in calls
        if isinstance(call, ast.Call)
        and getattr(call.func, "id", "") == "tr"
        and isinstance(call.args[0], ast.Constant)
    }
    texts |= {"Titre", "Lieu", "Toute la journée", "Début", "Fin"}
    assert len(texts) >= 8 and texts <= set(_EN_TRANSLATIONS), texts - set(_EN_TRANSLATIONS)
