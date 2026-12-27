"""Writing Coach sans Windows, sans correcteur et sans IA : ce que ses tests partagent."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator, Sequence
from typing import Protocol

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from modules.writing_coach.ai_review import AiReview, Improve
from modules.writing_coach.faults import Fault, Severity
from modules.writing_coach.text_field import Mark
from modules.writing_coach.watcher import Review
from modules.writing_coach.writing_coach import WritingCoach
from shared.screen_area import ScreenBox

TEXT = "je vous envoi ça"
FAULT = Fault(8, "envoi", "envoie", "Accord.", "R:envoi")
MARK = Mark(ScreenBox(80, 60, 50, 20), Severity.SERIOUS)
REVIEW = Review(TEXT, (0, len(TEXT)), (FAULT,), (MARK,), ScreenBox(20, 40, 600, 400))
CLEAN = Review("je vous envoie ça", (0, 17), (), (), REVIEW.area)


class MakeCoach(Protocol):
    """Fixture `make_coach` : `ai_allowed` vaut `None` tant que la question n'est pas posée."""

    def __call__(self, *, ai_allowed: bool | None, improve_text: Improve = ...) -> WritingCoach: ...


class ForbiddenAi:
    """IA à qui rien ne doit parvenir.

    Son erreur ne suffit pas à faire échouer un test : le module l'attrape. Elle compte donc
    les textes reçus, et `nothing_was_sent` vérifie ce compte après chaque test.
    """

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, _text: str, _language: str, _polite_greeting: str) -> AiReview:
        self.calls += 1
        raise AssertionError("texte envoyé à l'IA")

    def check(self) -> None:
        """Échoue si un texte est parti, même à l'instant, puis remet le compte à zéro."""
        for thread in threading.enumerate():
            if thread.name == "writing-ai":
                thread.join(5)
        calls, self.calls = self.calls, 0
        assert calls == 0, "un texte est parti à l'IA sans que le test le prévoie"


never_ask = ForbiddenAi()


@pytest.fixture(autouse=True)
def nothing_was_sent() -> Iterator[None]:
    """À importer dans chaque fichier de tests qui se sert de `make_coach`."""
    yield
    never_ask.check()


class SpyWatcher:
    """Remplace le suivi du champ : note ce que le module lui demande."""

    def __init__(self, *, done: bool = True) -> None:
        self.done = done
        self.applied: list[tuple[str, tuple[Fault, ...]]] = []
        self.ignored: list[str] = []
        self.brought_back: list[str] = []
        self.added: list[tuple[str, tuple[Fault, ...]]] = []

    def apply(self, text: str, changes: Sequence[Fault]) -> bool:
        self.applied.append((text, tuple(changes)))
        return self.done

    def ignore(self, key: str) -> None:
        self.ignored.append(key)

    def stop_ignoring(self, key: str) -> None:
        self.brought_back.append(key)

    def add_faults(self, text: str, faults: Sequence[Fault]) -> None:
        self.added.append((text, tuple(faults)))


class FakeSession:
    """Session dont le test exécute lui-même les commandes."""

    def __init__(self) -> None:
        self.commands: list[Callable[[SpyWatcher], None]] = []

    def post(self, command: Callable[[SpyWatcher], None]) -> None:
        self.commands.append(command)

    def stop(self) -> None:
        """Rien à arrêter."""


def run_commands(coach: WritingCoach, watcher: SpyWatcher) -> None:
    """Fait faire à `watcher` ce que le module a demandé au fil de suivi."""
    session = coach._session
    assert isinstance(session, FakeSession)
    commands, session.commands = session.commands, []
    for command in commands:
        command(watcher)


def show(coach: WritingCoach, review: Review | None) -> None:
    """Donne une relecture au module, comme le ferait sa session en cours."""
    coach._on_reviewed(coach._session_id, review)


def click_badge(coach: WritingCoach) -> None:
    middle = QPointF(coach.badge.rect().center())
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    event = QMouseEvent(QEvent.Type.MouseButtonRelease, middle, middle, left, left, none)
    coach.badge.mouseReleaseEvent(event)


def labels(coach: WritingCoach) -> list[QLabel]:
    return coach.panel.window._scroll.widget().findChildren(QLabel)


def texts(coach: WritingCoach) -> list[str]:
    return [label.text() for label in labels(coach)]


def buttons(coach: WritingCoach) -> dict[str, QPushButton]:
    found = coach.panel.window._scroll.widget().findChildren(QPushButton)
    return {item.text(): item for item in found}


def button(coach: WritingCoach, text: str) -> QPushButton:
    return buttons(coach)[text]


def wait_for(app: QApplication, condition: Callable[[], bool], timeout_s: float = 5) -> None:
    """Laisse tourner Qt jusqu'à ce que `condition` soit vraie."""
    deadline = time.monotonic() + timeout_s
    while not condition():
        assert time.monotonic() < deadline, "délai dépassé"
        app.processEvents()
        time.sleep(0.01)
