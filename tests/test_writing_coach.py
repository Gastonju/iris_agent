"""Tests de l'affichage de Writing Coach : vagues, pastille, panneau, enchaînements."""

from __future__ import annotations

import http.server
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath

import pytest
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from modules.writing_coach import writing_coach as module
from modules.writing_coach.faults import Fault
from modules.writing_coach.language_tool import LanguageTool
from modules.writing_coach.views import FaultsView, GoodView
from modules.writing_coach.watcher import Review
from modules.writing_coach.writing_coach import WritingCoach
from scripts.build_language_tool import is_needed
from shared.i18n.translator import translator
from shared.screen_area import ScreenBox, to_logical
from tests.test_writing_coach_watcher import FakeField

_TEXT = "je vous envoi ça"
_FAULT = Fault(8, "envoi", "envoie", "Accord.", "R:envoi")
_REVIEW = Review(
    _TEXT, "je vous envoie ça", (_FAULT,), (ScreenBox(80, 60, 50, 20),), ScreenBox(20, 40, 600, 400)
)
_CLEAN = Review("je vous envoie ça", "je vous envoie ça", (), (), _REVIEW.area)


@pytest.fixture
def coach(qt_app: QApplication) -> Iterator[WritingCoach]:
    made = WritingCoach(create_reader=lambda: None)
    yield made
    made.stop()
    translator.set_language("fr")


def _click(coach: WritingCoach) -> None:
    middle = QPointF(coach.badge.rect().center())
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    event = QMouseEvent(QEvent.Type.MouseButtonRelease, middle, middle, left, left, none)
    coach.badge.mouseReleaseEvent(event)


def _texts(coach: WritingCoach) -> list[str]:
    return [label.text() for label in coach.panel._scroll.widget().findChildren(QLabel)]


def _button(coach: WritingCoach, text: str) -> QPushButton:
    buttons = coach.panel._scroll.widget().findChildren(QPushButton)
    return next(button for button in buttons if button.text() == text)


def test_faults_show_the_waves_and_the_badge(coach: WritingCoach) -> None:
    coach._show(_REVIEW)
    assert coach.underlines.isVisible()
    assert coach.badge.isVisible()
    assert not coach.panel.isVisible()
    assert coach.badge.accessibleName() == "1 faute"
    coach._show(None)
    assert not coach.underlines.isVisible()
    assert not coach.badge.isVisible()


def test_nothing_is_shown_on_a_clean_text(coach: WritingCoach) -> None:
    coach._show(_CLEAN)
    assert not coach.underlines.isVisible()
    assert not coach.badge.isVisible()


def test_no_window_takes_the_focus_or_the_clicks(coach: WritingCoach) -> None:
    for window in (coach.underlines, coach.badge, coach.panel):
        assert window.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    assert coach.underlines.windowFlags() & Qt.WindowType.WindowTransparentForInput


def test_the_badge_stays_in_the_corner_or_above_a_one_line_field(coach: WritingCoach) -> None:
    coach.badge.show_count(3, QRectF(100, 100, 500, 300))
    corner = coach.badge.geometry()
    assert 100 < corner.center().x() < 600
    assert 100 < corner.center().y() < 400
    coach.badge.show_count(3, QRectF(100, 300, 500, 24))
    assert coach.badge.geometry().center().y() < 300


def test_waves_are_drawn_only_under_the_words(coach: WritingCoach) -> None:
    coach.underlines.show_under([QRectF(110, 120, 60, 20)], QRectF(100, 100, 200, 80))
    picture = coach.underlines.grab().toImage()
    ratio = picture.devicePixelRatio()
    rows, columns = range(picture.height()), range(picture.width())
    drawn = [
        (x / ratio, y / ratio) for y in rows for x in columns if picture.pixelColor(x, y).alpha()
    ]
    # `grab` rend un fond opaque : seule la couleur distingue alors les vagues.
    if len(drawn) == picture.width() * picture.height():
        drawn = [
            (x / ratio, y / ratio)
            for y in rows
            for x in columns
            if picture.pixelColor(x, y).red() - picture.pixelColor(x, y).green() > 60
        ]
    assert drawn
    assert all(8 <= x <= 72 and 36 <= y <= 44 for x, y in drawn)


def test_a_click_on_the_badge_opens_then_closes_the_panel(coach: WritingCoach) -> None:
    coach._show(_REVIEW)
    _click(coach)
    assert coach.panel.isVisible()
    texts = _texts(coach)
    assert "1 faute" in texts
    assert "envoi → envoie" in texts
    assert "Accord." in texts
    assert "je vous envoie ça" in texts
    _click(coach)
    assert not coach.panel.isVisible()


def test_the_panel_is_not_rebuilt_when_only_the_place_changes(coach: WritingCoach) -> None:
    coach._show(_REVIEW)
    _click(coach)
    before = coach.panel._scroll.widget()
    coach._show(Review(_TEXT, _REVIEW.corrected_passage, (_FAULT,), (), ScreenBox(0, 0, 500, 300)))
    assert coach.panel._scroll.widget() is before
    coach._show(_CLEAN)
    assert _texts(coach) == ["Aucune faute dans ton texte."]


def test_copy_puts_the_corrected_text_in_the_clipboard(
    coach: WritingCoach, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Jamais le vrai presse-papiers : il contient peut-être quelque chose d'utile.
    copied: list[str] = []
    monkeypatch.setattr(module, "_copy", copied.append)
    coach._show(_REVIEW)
    _click(coach)
    _button(coach, "Copier").click()
    assert copied == ["je vous envoie ça"]
    assert _button(coach, "Copié").isEnabled()


class SpyWatcher:
    """Remplace le suivi : note ce que le panneau lui demande."""

    def __init__(self, *, done: bool = True) -> None:
        self.done = done
        self.applied: list[Review] = []
        self.ignored: list[str] = []

    def apply(self, review: Review) -> bool:
        self.applied.append(review)
        return self.done

    def ignore(self, key: str) -> None:
        self.ignored.append(key)


def _run_commands(coach: WritingCoach, watcher: SpyWatcher) -> None:
    while not coach._commands.empty():
        coach._commands.get()(watcher)  # type: ignore[arg-type]


def test_apply_corrects_once_and_says_so(coach: WritingCoach) -> None:
    coach._show(_REVIEW)
    _click(coach)
    button = _button(coach, "Appliquer")
    button.click()
    button.click()
    assert not coach.badge.isVisible()
    watcher = SpyWatcher()
    _run_commands(coach, watcher)
    assert watcher.applied == [_REVIEW]
    assert _texts(coach) == ["Texte corrigé dans ton brouillon."]
    # La relecture qui suit confirme : le message de réussite reste.
    coach._show(None)
    coach._show(_CLEAN)
    assert _texts(coach) == ["Texte corrigé dans ton brouillon."]


def test_a_failed_correction_is_explained_and_can_be_retried(coach: WritingCoach) -> None:
    coach._show(_REVIEW)
    _click(coach)
    _button(coach, "Appliquer").click()
    _run_commands(coach, SpyWatcher(done=False))
    assert any("n'a pas pu tout corriger" in text for text in _texts(coach))
    assert _button(coach, "Appliquer").isEnabled()
    assert coach.badge.isVisible()
    coach._show(None)
    _button(coach, "Appliquer").click()
    _run_commands(coach, SpyWatcher(done=False))
    assert _button(coach, "Appliquer").isEnabled()


def test_ignore_sends_the_key_of_the_fault(coach: WritingCoach) -> None:
    coach._show(_REVIEW)
    _click(coach)
    _button(coach, "Ignorer").click()
    watcher = SpyWatcher()
    _run_commands(coach, watcher)
    assert watcher.ignored == ["R:envoi"]


def test_every_text_exists_in_english(coach: WritingCoach) -> None:
    translator.set_language("en")
    coach._show(_REVIEW)
    _click(coach)
    assert "1 mistake" in _texts(coach)
    assert _button(coach, "Apply").isEnabled()
    assert coach.panel._footer.text() or coach.panel._footer.isHidden()
    for view, word in (
        (GoodView("Texte corrigé dans ton brouillon."), "corrected"),
        (GoodView("Aucune faute dans ton texte."), "mistakes"),
    ):
        assert word in view.findChildren(QLabel)[0].text()
    failed = FaultsView(
        _REVIEW,
        on_apply=lambda: None,
        on_copy=lambda: None,
        on_ignore=lambda _key: None,
        apply_failed=True,
    )
    assert "couldn't correct" in failed.findChildren(QLabel)[0].text()


def test_text_from_other_apps_is_never_read_as_html(coach: WritingCoach) -> None:
    html = "<img src='http://x.invalid/a.png'>"
    coach._show(Review(_TEXT, html, (Fault(0, html, "x", html, "k"),), (), _REVIEW.area))
    _click(coach)
    labels = coach.panel._scroll.widget().findChildren(QLabel)
    assert {label.textFormat() for label in labels} == {Qt.TextFormat.PlainText}


def test_physical_pixels_become_logical_pixels(qt_app: QApplication) -> None:
    screen = QGuiApplication.primaryScreen()
    origin, ratio = screen.geometry().topLeft(), screen.devicePixelRatio()
    box = ScreenBox(origin.x() + 100, origin.y() + 60, 200, 40)
    logical = to_logical(box, screen)
    assert logical.x() == pytest.approx(origin.x() + 100 / ratio)
    assert logical.width() == pytest.approx(200 / ratio)


# ─── Démarrage et arrêt ───────────────────────────────────────────────────────


class FakeTool(LanguageTool):
    """Correcteur immédiat, sans Java."""

    def __init__(self) -> None:
        super().__init__(Path("absent"))
        self.stopped = False

    def start(self) -> bool:
        return True

    def ask(self, text: str) -> object:
        if "envoi " not in text:
            return {"matches": []}
        category = {"id": "CAT_GRAMMAIRE"}
        rule = {"id": "ACCORD", "issueType": "grammar", "category": category}
        found = {"offset": text.index("envoi "), "length": 5, "message": "Accord.", "rule": rule}
        return {"matches": [{**found, "replacements": [{"value": "envoie"}]}]}

    def stop(self) -> None:
        self.stopped = True


class OneFieldReader:
    """Lecteur dont le seul champ est toujours actif."""

    def __init__(self) -> None:
        self.field = FakeField("mail")

    def focused(self) -> FakeField:
        return self.field


def _wait_for(app: QApplication, condition: Callable[[], bool], timeout_s: float = 5) -> None:
    deadline = time.monotonic() + timeout_s
    while not condition():
        assert time.monotonic() < deadline, "délai dépassé"
        app.processEvents()
        time.sleep(0.01)


def test_from_typing_to_corrected_text(
    qt_app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "_TICK_S", 0.01)
    reader, tool = OneFieldReader(), FakeTool()
    coach = WritingCoach(create_reader=lambda: reader, language_tool=tool)
    coach.start()
    try:
        time.sleep(0.1)
        reader.field.content = _TEXT
        _wait_for(qt_app, coach.badge.isVisible)
        _click(coach)
        _button(coach, "Appliquer").click()
        _wait_for(qt_app, lambda: reader.field.content == "je vous envoie ça")
        _wait_for(qt_app, lambda: _texts(coach) == ["Texte corrigé dans ton brouillon."])
    finally:
        coach.stop()
    assert tool.stopped
    assert not coach._thread.is_alive()
    assert not coach.badge.isVisible()


def test_nothing_runs_on_an_unsupported_system(qt_app: QApplication) -> None:
    tool = FakeTool()
    coach = WritingCoach(create_reader=lambda: None, language_tool=tool)
    coach.start()
    coach._thread.join(2)
    assert not coach._thread.is_alive()
    coach.stop()


# ─── Correcteur ───────────────────────────────────────────────────────────────


def test_a_missing_corrector_is_not_an_error(tmp_path: Path) -> None:
    assert not LanguageTool(tmp_path).start()
    assert LanguageTool(tmp_path).ask("un texte") is None


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [(200, b'{"matches": []}', {"matches": []}), (500, b"{}", None), (200, b"<html>", None)],
)
def test_strange_answers_of_the_corrector(status: int, body: bytes, expected: object) -> None:
    received: list[bytes] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            received.append(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args: object) -> None:
            """Rien dans la sortie des tests."""

    with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        tool = LanguageTool(Path("absent"))
        tool._port = server.server_port
        assert tool.ask("ça & là") == expected
        server.shutdown()
    assert received == [b"language=fr&text=%C3%A7a+%26+l%C3%A0"]


@pytest.mark.parametrize(
    ("path", "kept"),
    [
        ("languagetool-server.jar", True),
        ("languagetool.jar", False),
        ("libs/german-pos-dict.jar", False),
        ("libs/english-pos-dict.jar", True),
        ("org/languagetool/resource/fr/french.dict", True),
        ("org/languagetool/resource/de/german.dict", False),
        ("org/languagetool/rules/de/German.class", True),
    ],
)
def test_only_the_files_french_needs_are_kept(path: str, kept: bool) -> None:
    assert is_needed(PurePosixPath(path)) is kept
