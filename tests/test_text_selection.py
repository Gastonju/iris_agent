"""Tests de `shared/text_selection` : geste, barre, copie de secours et enchaînement."""

from __future__ import annotations

import gc
from collections.abc import Callable, Iterator
from concurrent.futures import Executor, Future
from dataclasses import dataclass
from typing import Any

import pytest
from PySide6.QtCore import QEventLoop, QMimeData, QObject, QPoint, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from shared.i18n.translator import translator
from shared.text_selection import pointer as pointer_module
from shared.text_selection import reader as reader_module
from shared.text_selection.assistant import SelectionAssistant
from shared.text_selection.clipboard_copy import SelectionCopier
from shared.text_selection.gesture_watcher import GestureWatcher
from shared.text_selection.pointer import PointerState
from shared.text_selection.selection import (
    DragGesture,
    ScreenPoint,
    Selection,
    SelectionAction,
    SelectionReading,
)
from shared.text_selection.selection_bar import SelectionBar

pytestmark = pytest.mark.usefixtures("qt_app")

_BROWSER_ID = 11
_OTHER_ID = 22


@pytest.fixture(autouse=True)
def _nothing_of_iris_under_the_mouse(qt_app: QApplication) -> None:
    """Une fenêtre oubliée par un autre test, sous la souris, empêcherait la barre de s'ouvrir."""
    for widget in qt_app.topLevelWidgets():
        widget.hide()


@pytest.fixture(scope="module", autouse=True)
def _throw_the_bars_away() -> Iterator[None]:
    """Jette les barres de ces tests sur le fil de Qt.

    Sinon Python peut les ramasser plus tard, depuis un fil de travail d'un autre test, et planter.
    """
    yield
    gc.collect()


class FakePointer:
    def __init__(self) -> None:
        self.current: PointerState | None = PointerState(False, ScreenPoint(0, 0))

    def state(self) -> PointerState | None:
        return self.current


class FakeReader:
    def __init__(self, text: str | None = None, *, in_pdf: bool = False) -> None:
        self.reading = SelectionReading(text=text, in_pdf=in_pdf)
        self.window_id = _BROWSER_ID
        self.error: Exception | None = None
        self.prepared = False

    def prepare(self) -> None:
        self.prepared = True

    def read(self, gesture: DragGesture) -> SelectionReading:
        del gesture
        if self.error is not None:
            raise self.error
        return self.reading

    def foreground_window_id(self) -> int:
        return self.window_id


class ManualExecutor(Executor):
    """Exécute les lectures quand le test le demande, pour simuler une réponse tardive."""

    def __init__(self) -> None:
        self.pending: list[Callable[[], None]] = []

    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Future[Any]:
        future: Future[Any] = Future()

        def _run() -> None:
            try:
                future.set_result(fn(*args, **kwargs))
            except Exception as error:
                future.set_exception(error)

        self.pending.append(_run)
        return future

    def run_all(self) -> None:
        while self.pending:
            self.pending.pop(0)()


class FakeCopier:
    def __init__(self, text: str = "") -> None:
        self.text = text
        self.calls = 0

    def copy(self, on_done: Callable[[str], None]) -> None:
        self.calls += 1
        on_done(self.text)


@dataclass(frozen=True)
class FakeWindow:
    process_name: str
    title: str


@dataclass
class Bench:
    assistant: SelectionAssistant
    pointer: FakePointer
    reader: FakeReader
    executor: ManualExecutor
    copier: FakeCopier
    received: list[Selection]
    action: SelectionAction

    def drag(self, *, answer: bool = True) -> None:
        for pressed, x in ((True, 100), (True, 250), (False, 400)):
            self.pointer.current = PointerState(pressed, ScreenPoint(x, 100))
            self.assistant._watcher.poll()
        if answer:
            self.executor.run_all()

    def labels(self) -> list[str]:
        if not self.assistant.bar.isVisible():
            return []
        return [b.text() for b in self.assistant.bar.findChildren(QPushButton) if b.isVisible()]


def _bench(
    text: str | None,
    *,
    in_pdf: bool = False,
    window: FakeWindow | None = None,
    copied: str = "",
) -> Bench:
    pointer, reader = FakePointer(), FakeReader(text, in_pdf=in_pdf)
    executor, copier = ManualExecutor(), FakeCopier(copied)
    assistant = SelectionAssistant(
        lambda: window,
        pointer=pointer,
        reader=reader,
        copier=copier,  # type: ignore[arg-type]
        executor=executor,
    )
    received: list[Selection] = []
    action = SelectionAction("Résumer", received.append)
    assistant.add_action(action)
    return Bench(assistant, pointer, reader, executor, copier, received, action)


# ─── Lecture : quand insister, quand s'arrêter ───


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def _attempt(
    text: str | None, *, asleep: bool = False, chromium: bool = True, in_pdf: bool = False
) -> Any:
    return reader_module._Attempt(
        SelectionReading(text=text, in_pdf=in_pdf),
        may_improve=chromium,
        document_seen=not asleep,
    )


def _read_all(monkeypatch: pytest.MonkeyPatch, *attempts: Any) -> tuple[SelectionReading, float]:
    """Lit une suite de réponses (la dernière se répète) et rend la durée simulée."""
    clock, answers = FakeClock(), list(attempts)
    monkeypatch.setattr(reader_module, "time", clock)
    reader = reader_module._WindowsSelectionReader()
    monkeypatch.setattr(
        reader, "_attempt", lambda _gesture: answers.pop(0) if len(answers) > 1 else answers[0]
    )
    return reader.read(DragGesture(ScreenPoint(0, 0), ScreenPoint(50, 0))), clock.now


def test_a_partial_text_is_never_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    reading, _ = _read_all(monkeypatch, _attempt("Le ti"), _attempt("Le titre"))
    assert reading.text == "Le titre"


def test_a_browser_waking_up_is_given_time(monkeypatch: pytest.MonkeyPatch) -> None:
    asleep = [_attempt(None, asleep=True)] * 12
    reading, _ = _read_all(monkeypatch, *asleep, _attempt("Le titre"))
    assert reading.text == "Le titre"


def test_an_awake_browser_with_nothing_selected_answers_quickly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reading, seconds = _read_all(monkeypatch, _attempt(""))
    assert reading.text == ""
    assert seconds < 1


def test_a_pdf_still_loading_is_reported_as_such(monkeypatch: pytest.MonkeyPatch) -> None:
    reading, seconds = _read_all(monkeypatch, _attempt("", in_pdf=True))
    assert reading.in_pdf
    assert seconds < 1


def test_other_apps_are_asked_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    reading, seconds = _read_all(
        monkeypatch, _attempt(None, chromium=False), _attempt("trop tard", chromium=False)
    )
    assert reading.text is None
    assert seconds < 0.1


# ─── Geste ───


def _poll_all(watcher: GestureWatcher, pointer: FakePointer, *steps: tuple[bool, int]) -> None:
    for pressed, x in steps:
        pointer.current = PointerState(pressed, ScreenPoint(x, 50))
        watcher.poll()


def test_a_drag_is_reported_once_with_its_two_ends() -> None:
    pointer = FakePointer()
    watcher = GestureWatcher(pointer)
    drags: list[DragGesture] = []
    watcher.dragged.connect(drags.append)
    _poll_all(watcher, pointer, (True, 10), (True, 60), (False, 90), (False, 90))
    assert drags == [DragGesture(ScreenPoint(10, 50), ScreenPoint(90, 50))]


def test_a_simple_click_is_not_a_selection() -> None:
    pointer = FakePointer()
    watcher = GestureWatcher(pointer)
    presses: list[None] = []
    drags: list[DragGesture] = []
    watcher.pressed.connect(lambda: presses.append(None))
    watcher.dragged.connect(drags.append)
    _poll_all(watcher, pointer, (True, 10), (True, 12), (False, 14))
    assert len(presses) == 1
    assert drags == []


def test_an_unreadable_mouse_is_ignored() -> None:
    pointer = FakePointer()
    pointer.current = None
    GestureWatcher(pointer).poll()


# ─── Enchaînement ───


def test_selecting_text_shows_the_bar_and_a_click_sends_the_text() -> None:
    bench = _bench("  Le titre ACME a perdu 4,2 %.  ")
    bench.drag()
    assert bench.labels() == ["Résumer"]
    bench.assistant.bar.action_clicked.emit(0)
    assert bench.received == [Selection("Le titre ACME a perdu 4,2 %.")]
    assert not bench.assistant.bar.isVisible()
    assert bench.copier.calls == 0


@pytest.mark.parametrize("text", ["", "   ", "ab"])
def test_no_bar_without_real_text(text: str) -> None:
    bench = _bench(text, window=FakeWindow("chrome.exe", "rapport.pdf - Google Chrome"))
    bench.drag()
    assert bench.labels() == []


def test_a_new_click_closes_the_bar_and_discards_a_late_answer() -> None:
    bench = _bench("Un passage assez long")
    bench.drag(answer=False)
    bench.pointer.current = PointerState(True, ScreenPoint(700, 700))
    bench.assistant._watcher.poll()
    bench.executor.run_all()
    assert bench.labels() == []


def test_a_failed_reading_stays_silent(caplog: pytest.LogCaptureFixture) -> None:
    bench = _bench("peu importe")
    bench.reader.error = RuntimeError("contenu confidentiel")
    bench.drag()
    assert bench.labels() == []
    assert "contenu confidentiel" not in caplog.text


@pytest.mark.parametrize(
    "window",
    [
        FakeWindow("Acrobat.exe", "Rapport annuel - Adobe Acrobat Reader (64-bit)"),
        FakeWindow("lecteur-inconnu.exe", "Rapport.PDF - Lecteur"),
    ],
)
def test_a_pdf_reader_hiding_its_text_is_copied_only_on_click(window: FakeWindow) -> None:
    bench = _bench(None, window=window, copied="Texte du PDF")
    bench.drag()
    assert bench.labels() == ["Résumer"]
    assert bench.copier.calls == 0
    bench.assistant.bar.action_clicked.emit(0)
    assert bench.received == [Selection("Texte du PDF")]


@pytest.mark.parametrize(
    "window", [None, FakeWindow("WindowsTerminal.exe", "powershell"), FakeWindow("jeu.exe", "Jeu")]
)
def test_other_apps_hiding_their_text_never_get_a_copy_shortcut(window: FakeWindow | None) -> None:
    bench = _bench(None, window=window, copied="x" * 10)
    bench.drag()
    assert bench.labels() == []
    assert bench.copier.calls == 0


def test_a_browser_pdf_not_ready_yet_is_copied_on_click() -> None:
    window = FakeWindow("chrome.exe", "Rapport annuel - Google Chrome")
    bench = _bench("", in_pdf=True, window=window, copied="Texte du PDF")
    bench.drag()
    assert bench.labels() == ["Résumer"]
    assert bench.copier.calls == 0
    bench.assistant.bar.action_clicked.emit(0)
    assert bench.received == [Selection("Texte du PDF")]


def test_a_browser_pdf_already_readable_is_not_copied() -> None:
    bench = _bench("Texte lu", in_pdf=True, copied="autre chose")
    bench.drag()
    bench.assistant.bar.action_clicked.emit(0)
    assert bench.copier.calls == 0
    assert bench.received == [Selection("Texte lu")]


def test_no_copy_shortcut_if_the_window_changed_since_the_selection() -> None:
    bench = _bench(None, window=FakeWindow("Acrobat.exe", "Rapport"), copied="autre chose")
    bench.drag()
    bench.reader.window_id = _OTHER_ID
    bench.assistant.bar.action_clicked.emit(0)
    assert bench.copier.calls == 0
    assert bench.received == []
    assert bench.assistant.bar.isVisible()


def test_an_empty_copy_tells_the_user_instead_of_sending_nothing() -> None:
    bench = _bench(None, window=FakeWindow("Acrobat.exe", "Scan"), copied="")
    bench.drag()
    bench.assistant.bar.action_clicked.emit(0)
    assert bench.received == []
    assert bench.assistant.bar.isVisible()
    assert bench.labels() == []


def test_the_first_button_prepares_the_reader_outside_the_ui_thread() -> None:
    bench = _bench("Bonjour")
    assert not bench.reader.prepared
    bench.executor.run_all()
    assert bench.reader.prepared


def test_removing_a_button_closes_the_bar_and_leaves_the_others() -> None:
    bench = _bench("Un passage assez long")
    other = SelectionAction("Expliquer", bench.received.append)
    bench.assistant.add_action(other)
    bench.drag()
    assert bench.labels() == ["Résumer", "Expliquer"]
    bench.assistant.remove_action(other)
    assert not bench.assistant.bar.isVisible()
    bench.drag()
    assert bench.labels() == ["Résumer"]


def test_without_any_button_the_mouse_is_no_longer_watched() -> None:
    bench = _bench("Un passage assez long")
    timer = bench.assistant._watcher._timer
    assert timer.isActive()
    bench.drag(answer=False)
    bench.assistant.remove_action(bench.action)
    assert not timer.isActive()
    # Une lecture déjà partie ne rouvre pas la barre.
    bench.executor.run_all()
    assert not bench.assistant.bar.isVisible()
    bench.assistant.add_action(bench.action)
    assert timer.isActive()


def test_a_copy_finished_after_the_button_was_removed_is_dropped() -> None:
    bench = _bench(None, window=FakeWindow("Acrobat.exe", "Scan"), copied="Texte copié")
    bench.drag()
    copied: list[Callable[[str], None]] = []
    bench.copier.copy = copied.append  # type: ignore[method-assign]
    bench.assistant.bar.action_clicked.emit(0)
    bench.assistant.remove_action(bench.action)
    copied[0]("Texte copié")
    assert bench.received == []


def test_selected_text_never_appears_in_a_repr() -> None:
    assert "secret" not in repr(Selection("secret"))
    assert "secret" not in repr(SelectionReading("secret"))


# ─── Barre ───


def test_the_bar_never_takes_the_focus() -> None:
    flags = SelectionBar().windowFlags()
    assert flags & flags.WindowDoesNotAcceptFocus
    assert flags & flags.WindowStaysOnTopHint


def test_the_bar_stays_inside_the_screen() -> None:
    area = QGuiApplication.primaryScreen().availableGeometry()
    bar = SelectionBar()
    for corner in (area.topLeft(), area.topRight(), area.bottomLeft(), area.bottomRight()):
        bar.show_actions(["Résumer", "Expliquer"], corner)
        visible = bar.geometry().adjusted(10, 10, -10, -10)
        assert area.contains(visible), corner
        assert not visible.contains(corner), corner
    bar.hide()


def test_a_message_replacing_the_buttons_is_fully_visible() -> None:
    bar = SelectionBar()
    bar.show_actions(["Résumer"], QPoint(50, 50))
    bar.show_message("Je n'arrive pas à lire ce texte.")
    label = next(w for w in bar.findChildren(QLabel) if w.text() and w.isVisible())
    assert label.width() >= label.sizeHint().width()
    bar.hide()


def test_the_bar_replaces_its_buttons_and_follows_the_language() -> None:
    bar = SelectionBar()
    bar.show_actions(["Résumer", "Expliquer"], QPoint(50, 50))
    translator.set_language("en")
    try:
        bar.show_actions(["Résumer"], QPoint(50, 50))
        texts = [b.text() for b in bar.findChildren(QPushButton) if b.isVisible()]
    finally:
        translator.set_language("fr")
    bar.hide()
    assert texts == ["Summarize"]


# ─── Copie de secours ───


class FakeClipboard(QObject):
    """Presse-papiers en mémoire : les tests ne touchent jamais à celui de l'utilisateur."""

    dataChanged = Signal()  # noqa: N815

    def __init__(self) -> None:
        super().__init__()
        self._data = QMimeData()

    def mimeData(self) -> QMimeData:  # noqa: N802
        return self._data

    def setMimeData(self, data: QMimeData) -> None:  # noqa: N802
        self._data = data
        self.dataChanged.emit()

    def text(self) -> str:
        return self._data.text()

    def clear(self) -> None:
        self.setMimeData(QMimeData())


def _wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _text_data(text: str, html: str = "") -> QMimeData:
    data = QMimeData()
    data.setText(text)
    if html:
        data.setHtml(html)
    return data


def test_copy_returns_the_text_then_restores_every_clipboard_format() -> None:
    clipboard = FakeClipboard()
    clipboard.setMimeData(_text_data("à moi", "<b>à moi</b>"))
    copier = SelectionCopier(
        clipboard=clipboard,  # type: ignore[arg-type]
        send_shortcut=lambda: clipboard.setMimeData(_text_data("texte du PDF")),
    )
    results: list[str] = []
    copier.copy(results.append)
    assert results == ["texte du PDF"]
    _wait(300)
    assert clipboard.text() == "à moi"
    assert clipboard.mimeData().html() == "<b>à moi</b>"


def test_copy_gives_up_without_touching_the_clipboard() -> None:
    clipboard = FakeClipboard()
    clipboard.setMimeData(_text_data("à moi"))
    copier = SelectionCopier(
        clipboard=clipboard,  # type: ignore[arg-type]
        send_shortcut=lambda: None,
        timeout_ms=20,
    )
    results: list[str] = []
    copier.copy(results.append)
    _wait(100)
    assert results == [""]
    assert clipboard.text() == "à moi"


def test_a_refused_shortcut_is_not_a_crash() -> None:
    def _refuse() -> None:
        raise RuntimeError("souris dans un coin")

    results: list[str] = []
    SelectionCopier(clipboard=FakeClipboard(), send_shortcut=_refuse).copy(results.append)  # type: ignore[arg-type]
    assert results == [""]


# ─── Choix par OS ───


@pytest.mark.parametrize("system", ["Linux", "Darwin"])
def test_unsupported_systems_do_nothing(system: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("platform.system", lambda: system)
    gesture = DragGesture(ScreenPoint(0, 0), ScreenPoint(50, 0))
    assert pointer_module.pointer_reader().state() is None
    assert reader_module.selection_reader().read(gesture).text is None
    assert reader_module.selection_reader().foreground_window_id() == 0
