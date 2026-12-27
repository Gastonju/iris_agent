"""Tests de l'allumage et de l'arrêt de Writing Coach, avec son vrai fil de suivi."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

from modules.writing_coach import session as session_module
from modules.writing_coach.ai_review import AiReview
from modules.writing_coach.faults import Fault
from modules.writing_coach.language_tool import LanguageTool
from modules.writing_coach.text_field import TextFieldReader
from modules.writing_coach.text_language import Language
from modules.writing_coach.writing_coach import WritingCoach
from shared.app_settings import SettingsStore
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.module_status import ModuleStatus
from tests._writing_coach_scene import (
    REVIEW,
    TEXT,
    button,
    buttons,
    click_badge,
    texts,
    wait_for,
)
from tests.test_writing_coach_watcher import FakeField


class FakeTool(LanguageTool):
    """Correcteur immédiat, sans Java."""

    def __init__(self, *, starts: bool = True) -> None:
        super().__init__(Path("absent"))
        self.starts = starts
        self.start_count = 0
        self.alive = False
        self.stopped = False

    def start(self) -> bool:
        self.start_count += 1
        self.alive = self.starts and not self.stopped
        return self.alive

    def is_alive(self) -> bool:
        return self.alive

    def ask(self, text: str, _language: Language) -> object:
        if "envoi " not in text:
            return {"matches": []}
        category = {"id": "CAT_GRAMMAIRE"}
        rule = {"id": "ACCORD", "issueType": "grammar", "category": category}
        found = {"offset": text.index("envoi "), "length": 5, "message": "Accord.", "rule": rule}
        return {"matches": [{**found, "replacements": [{"value": "envoie"}]}]}

    def stop(self) -> None:
        self.stopped, self.alive = True, False


class Desk:
    """Un module complet, un seul champ toujours actif, et les correcteurs qu'il a démarrés."""

    def __init__(self, folder: Path) -> None:
        self.field = FakeField("mail")
        self.tools: list[FakeTool] = []
        self.starts = True
        self.supported = True
        self.settings = SettingsStore(folder / "settings.json")
        self.consents = ConsentManager(SqliteConsentRepository(folder / "iris_memory.db"))
        self.consents.set_consent(ConsentFeature.CLOUD_WRITING, granted=False)
        self.answer = AiReview()
        self.coach = WritingCoach(
            self.settings,
            self.consents,
            create_reader=self._create_reader,
            create_language_tool=self._create_tool,
            improve_text=lambda _text, _language, _greeting: self.answer,
        )

    def focused(self) -> FakeField:
        return self.field

    def _create_reader(self) -> TextFieldReader | None:
        return self if self.supported else None

    def _create_tool(self) -> LanguageTool:
        self.tools.append(FakeTool(starts=self.starts))
        return self.tools[-1]

    def write(self, app: QApplication, text: str) -> None:
        """Attend que le champ soit connu, puis tape `text`."""
        wait_for(app, lambda: self.coach.status is ModuleStatus.RUNNING)
        time.sleep(0.1)
        self.field.content = text


@pytest.fixture
def desk(qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Desk]:
    monkeypatch.setattr(session_module, "_TICK_S", 0.01)
    monkeypatch.setattr(session_module, "_ERROR_PAUSE_S", 0.02)
    made = Desk(tmp_path)
    yield made
    made.coach.stop()


def _is_running(coach: WritingCoach) -> bool:
    return coach.status is ModuleStatus.RUNNING


def test_from_typing_to_corrected_text(qt_app: QApplication, desk: Desk) -> None:
    coach = desk.coach
    coach.start()
    assert coach.status is ModuleStatus.STARTING
    desk.write(qt_app, TEXT)
    wait_for(qt_app, coach.badge.isVisible)
    click_badge(coach)
    button(coach, "Appliquer").click()
    wait_for(qt_app, lambda: desk.field.content == "je vous envoie ça")
    wait_for(qt_app, lambda: texts(coach) == ["Texte remplacé dans ton brouillon."])

    session = coach._session
    assert session is not None
    coach.stop()
    assert desk.tools[0].stopped
    assert not session._thread.is_alive()
    assert not coach.badge.isVisible()
    assert not coach.panel.window.isVisible()
    assert coach.status is ModuleStatus.PAUSED


def test_from_typing_to_rewritten_text(qt_app: QApplication, desk: Desk) -> None:
    coach = desk.coach
    coach.set_ai_consent(True)
    missed = Fault(14, "ça", "cela", "Registre.", "IA:ça")
    desk.answer = AiReview((missed,), (Fault(0, TEXT, "Je vous envoie ce document.", "", ""),))
    coach.start()
    desk.write(qt_app, TEXT)
    wait_for(qt_app, coach.badge.isVisible)
    click_badge(coach)
    # Les fautes trouvées par l'IA rejoignent celles du correcteur.
    wait_for(qt_app, lambda: "2 fautes" in texts(coach))
    assert "ça → cela" in texts(coach)
    button(coach, "Reformulée").click()
    button(coach, "Appliquer").click()
    wait_for(qt_app, lambda: desk.field.content == "Je vous envoie ce document.")


def test_ignoring_really_removes_the_wave(qt_app: QApplication, desk: Desk) -> None:
    coach = desk.coach
    coach.start()
    desk.write(qt_app, TEXT)
    wait_for(qt_app, coach.badge.isVisible)
    click_badge(coach)
    button(coach, "Ignorer").click()
    wait_for(qt_app, lambda: not coach.badge.isVisible())
    assert "Appliquer" not in buttons(coach)
    (key,) = coach.ignored_faults
    coach.stop_ignoring(key)
    wait_for(qt_app, coach.badge.isVisible)


def test_switching_off_is_remembered(qt_app: QApplication, desk: Desk) -> None:
    coach = desk.coach
    coach.start()
    wait_for(qt_app, lambda: _is_running(coach))
    coach.set_enabled(False)
    assert coach.status is ModuleStatus.PAUSED
    assert desk.tools[0].stopped
    coach.start()
    assert coach.status is ModuleStatus.PAUSED
    assert len(desk.tools) == 1

    coach.set_enabled(True)
    wait_for(qt_app, lambda: _is_running(coach))
    assert len(desk.tools) == 2
    assert not desk.tools[1].stopped


def test_quitting_does_not_switch_the_module_off(qt_app: QApplication, desk: Desk) -> None:
    desk.coach.start()
    desk.coach.stop()
    desk.coach.start()
    wait_for(qt_app, lambda: _is_running(desk.coach))


def test_a_corrector_that_dies_is_started_again_but_not_forever(
    qt_app: QApplication, desk: Desk
) -> None:
    coach = desk.coach
    coach.start()
    desk.write(qt_app, TEXT)
    wait_for(qt_app, coach.badge.isVisible)
    tool = desk.tools[0]
    for count in (2, 3):
        tool.alive = False
        wait_for(qt_app, lambda count=count: tool.start_count == count)  # type: ignore[misc]
    # Relancé, il retrouve le texte là où il en était.
    wait_for(qt_app, coach.badge.isVisible)
    tool.alive = False
    wait_for(qt_app, lambda: coach.status is ModuleStatus.UNAVAILABLE)
    assert tool.start_count == 3
    assert not coach.badge.isVisible()


def test_a_missing_corrector_is_announced(qt_app: QApplication, desk: Desk) -> None:
    desk.starts = False
    seen: list[ModuleStatus] = []
    desk.coach.changed.connect(lambda: seen.append(desk.coach.status))
    desk.coach.start()
    wait_for(qt_app, lambda: desk.coach.status is ModuleStatus.UNAVAILABLE)
    assert seen[-1] is ModuleStatus.UNAVAILABLE
    assert desk.tools[0].start_count == 1


def test_nothing_runs_on_an_unsupported_system(qt_app: QApplication, desk: Desk) -> None:
    desk.supported = False
    desk.coach.start()
    wait_for(qt_app, lambda: desk.coach.status is ModuleStatus.UNAVAILABLE)
    assert desk.tools[0].start_count == 0


def _fail(*_anything: object) -> Any:
    """Une erreur que personne n'attendait, et qui contient le texte de l'utilisateur."""
    raise RuntimeError(TEXT)


def test_one_error_does_not_stop_the_reading(
    qt_app: QApplication,
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    coach = desk.coach
    coach.start()
    desk.write(qt_app, TEXT)
    wait_for(qt_app, coach.badge.isVisible)
    with monkeypatch.context() as broken:
        broken.setattr(desk.field, "area", _fail)
        wait_for(qt_app, lambda: not coach.badge.isVisible())
    wait_for(qt_app, coach.badge.isVisible)
    assert coach.status is ModuleStatus.RUNNING
    assert "RuntimeError" in caplog.text
    assert TEXT not in caplog.text


def test_errors_that_go_on_are_announced_until_the_reading_works_again(
    qt_app: QApplication, desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    coach = desk.coach
    coach.start()
    desk.write(qt_app, TEXT)
    wait_for(qt_app, coach.badge.isVisible)
    with monkeypatch.context() as broken:
        broken.setattr(desk.field, "text", _fail)
        wait_for(qt_app, lambda: coach.status is ModuleStatus.UNAVAILABLE)
        assert not coach.badge.isVisible()
    wait_for(qt_app, lambda: _is_running(coach))
    wait_for(qt_app, coach.badge.isVisible)


def test_an_error_is_not_tried_again_at_full_speed(
    qt_app: QApplication, desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(session_module, "_ERROR_PAUSE_S", 60)
    tries: list[None] = []
    monkeypatch.setattr(desk.field, "text", lambda: _fail(tries.append(None)))
    desk.coach.start()
    wait_for(qt_app, lambda: bool(tries))
    time.sleep(0.2)
    assert len(tries) == 1
    # Et l'arrêt n'attend pas la fin de la pause.
    session = desk.coach._session
    assert session is not None
    desk.coach.stop()
    assert not session._thread.is_alive()


@pytest.mark.parametrize("step", ["_create_reader", "_create_mail_check"])
def test_a_failed_start_is_announced(
    qt_app: QApplication,
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    step: str,
) -> None:
    monkeypatch.setattr(desk.coach, step, _fail)
    desk.coach.start()
    wait_for(qt_app, lambda: desk.coach.status is ModuleStatus.UNAVAILABLE)
    assert "RuntimeError" in caplog.text
    assert TEXT not in caplog.text


def test_an_error_during_a_correction_is_explained(
    qt_app: QApplication, desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    coach = desk.coach
    coach.start()
    desk.write(qt_app, TEXT)
    wait_for(qt_app, coach.badge.isVisible)
    click_badge(coach)
    monkeypatch.setattr(desk.field, "replace", _fail)
    button(coach, "Appliquer").click()
    wait_for(qt_app, lambda: any("n'a pas pu tout corriger" in text for text in texts(coach)))
    assert coach.status is ModuleStatus.RUNNING


def test_a_stopped_session_can_no_longer_show_anything(qt_app: QApplication, desk: Desk) -> None:
    coach = desk.coach
    coach.start()
    old = coach._session_id
    coach.stop()
    coach._reviewed.emit(old, REVIEW)
    coach._status_changed.emit(old, ModuleStatus.RUNNING)
    coach._applied.emit(old, True, REVIEW.text)
    qt_app.processEvents()
    assert not coach.badge.isVisible()
    assert coach.status is ModuleStatus.PAUSED
