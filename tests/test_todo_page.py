"""Tests de la page « À faire » et de son rappel sur l'Accueil."""

from __future__ import annotations

import ast
import inspect
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date, timedelta

import pytest
from PySide6.QtCore import QDate, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QWidget,
)

from shared.i18n import DEFAULT_LANGUAGE, translator
from shared.i18n.translator import _EN_TRANSLATIONS
from shared.launcher import todo_page
from shared.launcher.home_window import SCREEN_HOME, SCREEN_TODO, HomeWindow
from shared.launcher.todo_page import TodoPage, build_soon_card, due_text, is_over, sections_of
from shared.task_kind import TaskKind
from shared.ui_theme.theme import THEMES, theme_manager

TODAY = date(2026, 12, 25)


@dataclass(frozen=True)
class Item:
    """Tâche factice."""

    id: int
    title: str
    kind: TaskKind = TaskKind.TASK
    due: date | None = None
    is_done: bool = False


class FakeTodo:
    """Liste en mémoire, qui peut tomber en panne."""

    def __init__(self, *items: Item) -> None:
        self.items = list(items)
        self.is_broken = False

    def all(self) -> list[Item]:
        self._check()
        return list(self.items)

    def add(self, title: str, kind: TaskKind, due: date | None) -> None:
        self._check()
        self.items.append(Item(len(self.items) + 1, title, kind, due))

    def change(self, task_id: int, title: str, kind: TaskKind, due: date | None) -> None:
        self._replace(task_id, title=title, kind=kind, due=due)

    def set_done(self, task_id: int, is_done: bool) -> None:
        self._replace(task_id, is_done=is_done)

    def remove(self, task_id: int) -> None:
        self._check()
        self.items = [item for item in self.items if item.id != task_id]

    def _replace(self, task_id: int, **changes: object) -> None:
        self._check()
        self.items = [
            replace(item, **changes) if item.id == task_id else item  # type: ignore[arg-type]
            for item in self.items
        ]

    def _check(self) -> None:
        if self.is_broken:
            raise sqlite3.OperationalError("database or disk is full")


_windows: list[QScrollArea] = []


@pytest.fixture(autouse=True)
def _clean(qt_app: QApplication) -> Iterator[None]:
    yield
    translator.set_language(DEFAULT_LANGUAGE)
    for window in _windows:
        window.deleteLater()
    _windows.clear()


def _in(days: int) -> date:
    return TODAY + timedelta(days=days)


def _page(todo: FakeTodo) -> TodoPage:
    """Page dans une zone défilante, comme dans Iris. Seule, ses propres boutons la garderaient
    en vie, et supprimer le dernier planterait Qt.
    """
    page = TodoPage(theme_manager.current, todo, today=lambda: TODAY)
    window = QScrollArea()
    window.setWidget(page)
    _windows.append(window)
    return page


def _click(root: QWidget, text: str, place: int = 0) -> None:
    # Les anciennes lignes attendent leur suppression : elles sont masquées.
    buttons = [b for b in root.findChildren(QPushButton) if b.text() == text and _is_shown(b, root)]
    buttons[place].click()


def _is_shown(widget: QWidget, root: QWidget) -> bool:
    return widget.isVisibleTo(root)


def _texts(root: QWidget) -> list[str]:
    return [label.text() for label in root.findChildren(QLabel) if _is_shown(label, root)]


def _write(page: TodoPage, title: str) -> None:
    page.findChildren(QLineEdit)[0].setText(title)


# ─── Classement ───


def test_tasks_are_sorted_by_urgency() -> None:
    items = [
        Item(1, "retard", due=_in(-1)),
        Item(2, "jour", due=TODAY),
        Item(3, "semaine", due=_in(7)),
        Item(4, "loin", due=_in(8)),
        Item(5, "un jour"),
        Item(6, "fait", due=_in(-3), is_done=True),
        Item(7, "partiel passé", TaskKind.EXAM, _in(-1)),
    ]
    groups = {name: [i.title for i in group] for name, group in sections_of(items, TODAY)}
    assert groups == {
        "En retard": ["retard"],
        "Aujourd'hui": ["jour"],
        "Les 7 prochains jours": ["semaine"],
        "Plus tard": ["loin"],
        "Sans date": ["un jour"],
        "Terminé": ["partiel passé", "fait"],
    }


def test_only_the_last_finished_tasks_are_shown() -> None:
    items = [Item(n, str(n), is_done=True) for n in range(30)]
    ((_, shown),) = sections_of(items, TODAY)
    assert [item.id for item in shown] == list(range(29, 19, -1))


def test_an_exam_is_never_late_but_a_homework_is() -> None:
    assert is_over(Item(1, "", TaskKind.EXAM, _in(-1)), TODAY)
    assert not is_over(Item(1, "", TaskKind.EXAM, TODAY), TODAY)
    assert not is_over(Item(1, "", TaskKind.HOMEWORK, _in(-1)), TODAY)


@pytest.mark.parametrize(
    ("days", "text"),
    [
        (-2, "mercredi 23 décembre · il y a 2 jours"),
        (-1, "jeudi 24 décembre · hier"),
        (0, "vendredi 25 décembre · aujourd'hui"),
        (1, "samedi 26 décembre · demain"),
        (24, "lundi 18 janvier 2027 · dans 24 jours"),
    ],
)
def test_a_date_says_how_long_is_left(days: int, text: str) -> None:
    assert due_text(_in(days), TODAY) == text


def test_a_date_is_written_in_english_too() -> None:
    translator.set_language("en")
    assert due_text(_in(1), TODAY) == "Saturday 26 December · tomorrow"


# ─── Formulaire ───


def test_a_homework_is_added_for_tomorrow() -> None:
    todo = FakeTodo()
    page = _page(todo)
    assert any("Rien pour l'instant" in text for text in _texts(page))
    _write(page, "  Rendre   le TD ")
    _click(page, "Devoir")
    _click(page, "Demain")
    _click(page, "Ajouter")
    assert todo.items == [Item(1, "Rendre le TD", TaskKind.HOMEWORK, _in(1))]
    assert "Rendre le TD" in _texts(page)
    # La sorte reste choisie pour le devoir suivant, pas la date.
    _write(page, "Lire")
    page.findChildren(QLineEdit)[0].returnPressed.emit()
    assert todo.items[1] == Item(2, "Lire", TaskKind.HOMEWORK, None)


def test_an_exam_takes_the_day_picked_in_the_calendar() -> None:
    todo = FakeTodo()
    page = _page(todo)
    _write(page, "Partiel")
    _click(page, "Examen")
    assert not _is_shown(page._date, page)
    _click(page, "Autre date")
    assert _is_shown(page._date, page)
    page._date.calendar.clicked.emit(QDate(2027, 1, 18))
    assert page._date.text() == "lun. 18 janv. 2027"
    _click(page, "Ajouter")
    assert todo.items == [Item(1, "Partiel", TaskKind.EXAM, date(2027, 1, 18))]


@pytest.mark.parametrize("last_key", [Qt.Key.Key_Return, Qt.Key.Key_Escape])
def test_a_day_chosen_with_the_keyboard_is_the_one_shown_and_added(last_key: Qt.Key) -> None:
    todo = FakeTodo()
    page = _page(todo)
    page.window().show()
    _write(page, "Partiel")
    _click(page, "Autre date")
    page._date.date = date(2027, 1, 18)
    QTest.keyClick(page._date, Qt.Key.Key_Space)
    # Une semaine et un jour plus tard.
    for key in (Qt.Key.Key_Down, Qt.Key.Key_Right, last_key):
        opened = QApplication.activePopupWidget()
        assert opened is not None
        QTest.keyClick(opened.windowHandle(), key)
    assert QApplication.activePopupWidget() is None
    assert page._date.text() == "mar. 26 janv. 2027"
    _click(page, "Ajouter")
    assert todo.items == [Item(1, "Partiel", TaskKind.TASK, date(2027, 1, 26))]


def test_an_empty_title_adds_nothing() -> None:
    todo = FakeTodo()
    page = _page(todo)
    _write(page, "   ")
    _click(page, "Ajouter")
    assert todo.items == []


def test_a_task_is_changed_in_the_form() -> None:
    todo = FakeTodo(Item(1, "Partiel", TaskKind.EXAM, _in(20)), Item(2, "Autre"))
    page = _page(todo)
    _click(page, "Modifier")
    _write(page, "Partiel de stats")
    _click(page, "Enregistrer")
    assert todo.items[0] == Item(1, "Partiel de stats", TaskKind.EXAM, _in(20))
    # Le formulaire sert de nouveau à ajouter.
    _click(page, "Modifier", place=1)
    _click(page, "Annuler")
    _write(page, "Nouvelle")
    _click(page, "Ajouter")
    assert [item.title for item in todo.items] == ["Partiel de stats", "Autre", "Nouvelle"]


# ─── Liste ───


def test_a_ticked_task_goes_to_the_finished_ones_and_back() -> None:
    todo = FakeTodo(Item(1, "Lire", due=TODAY))
    page = _page(todo)
    _click(page, "")
    assert todo.items[0].is_done
    assert "TERMINÉ" in _texts(page) and "AUJOURD'HUI" not in _texts(page)
    _click(page, "✓")
    assert not todo.items[0].is_done


@pytest.mark.parametrize("agreed", [True, False])
def test_deleting_asks_first(agreed: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(todo_page, "confirm", lambda *_, **__: agreed)
    todo = FakeTodo(Item(1, "Lire {title}"))
    page = _page(todo)
    _click(page, "Modifier")
    _click(page, "Supprimer")
    assert bool(todo.items) is not agreed
    # La tâche supprimée ne reste pas dans le formulaire.
    assert _is_shown(page._cancel, page) is not agreed


def test_a_full_disk_is_explained_and_the_text_is_kept() -> None:
    todo = FakeTodo()
    page = _page(todo)
    _write(page, "Rendre le TD")
    todo.is_broken = True
    _click(page, "Ajouter")
    assert any("n'a pas pu enregistrer" in text for text in _texts(page))
    assert any("n'arrive pas à lire" in text for text in _texts(page))
    assert page.findChildren(QLineEdit)[0].text() == "Rendre le TD"
    todo.is_broken = False
    _click(page, "Ajouter")
    assert not any("n'a pas pu enregistrer" in text for text in _texts(page))
    assert len(todo.items) == 1


# ─── Accueil et fenêtre ───


def test_the_home_page_reminds_what_is_coming() -> None:
    items = [
        Item(1, "retard", due=_in(-1)),
        Item(2, "devoir proche", TaskKind.HOMEWORK, _in(7)),
        Item(3, "devoir lointain", TaskKind.HOMEWORK, _in(8)),
        Item(4, "partiel", TaskKind.EXAM, _in(14)),
        Item(5, "partiel lointain", TaskKind.EXAM, _in(15)),
        Item(6, "fait", due=TODAY, is_done=True),
        Item(7, "sans date"),
    ]
    opened: list[bool] = []
    card = build_soon_card(
        theme_manager.current, FakeTodo(*items), lambda: opened.append(True), TODAY
    )
    assert card is not None
    titles = {item.title for item in items}
    assert [text for text in _texts(card) if text in titles] == [
        "retard",
        "devoir proche",
        "partiel",
    ]
    _click(card, "Tout voir")
    assert opened == [True]


def test_the_home_page_counts_what_does_not_fit() -> None:
    todo = FakeTodo(*(Item(n, str(n), due=TODAY) for n in range(6)))
    card = build_soon_card(theme_manager.current, todo, lambda: None, TODAY)
    assert card is not None and "et 2 de plus" in _texts(card)


def test_the_home_page_stays_quiet_when_nothing_is_urgent() -> None:
    todo = FakeTodo(Item(1, "loin", due=_in(60)))
    assert build_soon_card(theme_manager.current, todo, lambda: None, TODAY) is None
    todo.is_broken = True
    assert build_soon_card(theme_manager.current, todo, lambda: None, TODAY) is None


@pytest.mark.parametrize("theme", list(THEMES.values()), ids=list(THEMES))
def test_the_page_opens_in_every_theme(theme: object) -> None:
    todo = FakeTodo(*(Item(n, kind.value, kind, _in(n)) for n, kind in enumerate(TaskKind)))
    assert TodoPage(theme, todo, today=lambda: TODAY)._groups is not None  # type: ignore[arg-type]


def test_the_window_opens_the_page_and_keeps_what_is_being_written() -> None:
    window = HomeWindow(todo=FakeTodo(Item(1, "Urgent", due=date.today())))
    assert window._active_screen == SCREEN_HOME
    _click(window, "Tout voir")
    assert window._active_screen == SCREEN_TODO
    page = window.findChildren(TodoPage)[-1]
    _write(page, "En cours d'écriture")
    window._refresh_live_data()
    assert window.findChildren(TodoPage)[-1] is page
    assert page.findChildren(QLineEdit)[0].text() == "En cours d'écriture"


def test_an_open_page_follows_midnight() -> None:
    window = HomeWindow(todo=FakeTodo(Item(1, "Rendre le devoir", due=TODAY)))
    window._navigate(SCREEN_TODO)
    page = window.findChildren(TodoPage)[-1]
    page._today = lambda: TODAY
    page._show_tasks()
    assert "AUJOURD'HUI" in _texts(page) and "EN RETARD" not in _texts(page)
    _write(page, "En cours d'écriture")
    page._today = lambda: TODAY + timedelta(days=1)
    window._refresh_live_data()
    assert window.findChildren(TodoPage)[-1] is page
    assert "EN RETARD" in _texts(page)
    assert page.findChildren(QLineEdit)[0].text() == "En cours d'écriture"


def test_without_a_list_the_window_has_no_such_page() -> None:
    window = HomeWindow()
    window._navigate(SCREEN_TODO)
    assert window.findChildren(TodoPage) == []


def test_every_text_of_the_page_is_translated() -> None:
    tree = ast.parse(inspect.getsource(todo_page))
    texts = {
        call.args[0].value
        for call in ast.walk(tree)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id == "tr"
        and isinstance(call.args[0], ast.Constant)
    }
    texts |= set(todo_page._KIND_LABELS.values()) | {when.value for when in todo_page._When}
    texts |= {name for name, _ in sections_of([Item(1, ""), Item(2, "", is_done=True)], TODAY)}
    texts |= {"En retard", "Les 7 prochains jours", "Plus tard", todo_page._NOT_SAVED}
    texts |= {"Modifier", "Supprimer", "hier", "aujourd'hui", "demain", "dans {n} jours"}
    texts |= {"Iris n'arrive pas à lire ta liste. Redémarre Iris pour réessayer."}
    texts |= {"Rien pour l'instant. Note ton prochain devoir ou ton prochain examen."}
    assert texts <= set(_EN_TRANSLATIONS), texts - set(_EN_TRANSLATIONS)
