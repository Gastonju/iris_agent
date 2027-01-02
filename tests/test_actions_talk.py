"""Une fiche d'appel avec « Quoi dire » : Iris parle, et la fiche dit ce que l'appel a donné."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import replace
from datetime import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from modules.autonomous_actions.use_cases.call_talk import Errand
from modules.autonomous_actions.use_cases.hold_call import PROBLEMS, CallEnd
from shared.actions import Booking, BookingKind, Contact, Message, StepProblem, StepStatus, Way
from shared.launcher.actions_controls import TalkNeed
from tests._actions import NOW, ActionsBench, FakeTalker

NUMBER = "+33612345678"
THOMAS = Contact("Thomas", NUMBER)
ASK = "Demander s'il vient"
CALL = Message("Thomas", way=Way.PHONE, phone=NUMBER, to_say=ASK)
NORMAL = replace(CALL, to_say=" ")
TABLE = Booking(
    BookingKind.TABLE,
    place="Chez Ada",
    day=NOW.date(),
    time=time(20),
    people=2,
    way=Way.PHONE,
    phone=NUMBER,
)


class Scene:
    """Le module, relié à un faux appel."""

    def __init__(self, folder: Path) -> None:
        self.bench, self.talker = ActionsBench(folder, contacts=(THOMAS,)), FakeTalker()
        self.actions = self.bench.actions
        self.actions.attach_talker(self.talker)
        assert self.actions.set_booking_name("Ada")


@pytest.fixture
def scene(tmp_path: Path, qt_app: QApplication) -> Iterator[Scene]:
    del qt_app
    scene = Scene(tmp_path)
    yield scene
    scene.actions.stop()


def test_iris_calls_and_brings_back_the_answer(scene: Scene) -> None:
    step_id = scene.bench.confirm(CALL)
    assert scene.talker.errands == [Errand(ASK, "Ada", "Thomas")]
    assert scene.bench.step(step_id).status is StepStatus.WORKING
    # L'appel ne part que lorsqu'Iris est prête.
    assert scene.bench.desktop.opened == []
    assert scene.talker.dial() and scene.bench.desktop.opened == [f"tel:{NUMBER}"]
    scene.talker.end(CallEnd.DONE, "Il vient à 20 h.")
    step = scene.bench.step(step_id)
    assert (step.status, step.result) == (StepStatus.DONE, "Il vient à 20 h.")
    # L'historique garde qui a été appelé, pas ce qui s'est dit.
    (past,) = scene.actions.history
    assert past.title == "Appel à Thomas"


def test_the_call_is_in_the_language_of_the_card(scene: Scene) -> None:
    """« Appelle Thomas en anglais », quand Iris est en français."""
    in_english = replace(CALL, language="en")
    scene.bench.confirm(in_english)
    assert scene.talker.errands == [Errand(ASK, "Ada", "Thomas", "en")]
    scene.talker.end(CallEnd.DONE)
    scene.talker.languages.remove("en")
    assert scene.actions.call_need(in_english) is TalkNeed.VOICE
    assert scene.actions.call_need(CALL) is None


def test_without_anything_to_say_the_person_talks(scene: Scene) -> None:
    scene.bench.confirm(NORMAL)
    assert scene.talker.errands == [] and scene.bench.desktop.opened == [f"tel:{NUMBER}"]


@pytest.mark.parametrize("end", list(CallEnd))
def test_the_card_can_be_tried_again_unless_it_is_done(scene: Scene, end: CallEnd) -> None:
    step_id = scene.bench.confirm(CALL)
    scene.talker.end(end)
    step = scene.bench.step(step_id)
    is_done = end in (CallEnd.DONE, CallEnd.TAKEN_OVER)
    assert step.status is (StepStatus.DONE if is_done else StepStatus.DRAFT)
    assert step.problem is PROBLEMS.get(end)
    # Arrêté par la personne : elle sait pourquoi.
    assert (step.problem is None) is (is_done or end is CallEnd.STOPPED)
    assert len(scene.actions.history) == is_done
    assert is_done or scene.actions.confirm(step_id, CALL)


def test_every_failure_has_its_own_problem() -> None:
    not_calls = {StepProblem.NOT_OPENED, StepProblem.NOT_SAVED}
    assert set(PROBLEMS.values()) == set(StepProblem) - not_calls


def test_what_iris_needs_first(scene: Scene) -> None:
    actions = scene.actions
    assert actions.can_talk and actions.call_need(CALL) is None
    scene.talker.need = TalkNeed.PHONE
    assert actions.call_need(CALL) is TalkNeed.PHONE
    # Le reste ne passe pas par Iris.
    for other in (NORMAL, TABLE, replace(CALL, way=Way.WHATSAPP)):
        assert actions.call_need(other) is None
    actions.set_ai_consent(False)
    assert actions.call_need(CALL) is TalkNeed.CONSENT
    actions.set_booking_name("")
    assert actions.call_need(CALL) is TalkNeed.NAME
    step_id = actions.add(CALL)
    assert not actions.confirm(step_id, CALL) and scene.talker.errands == []


def test_one_call_at_a_time(scene: Scene) -> None:
    """Un autre appel prendrait la place de celui d'Iris dans l'appli."""
    actions = scene.actions
    opened = scene.bench.confirm(NORMAL)
    scene.bench.desktop.opened.clear()
    scene.bench.confirm(CALL)
    assert actions.is_talking
    for other in (CALL, NORMAL, TABLE):
        assert actions.call_need(other) is TalkNeed.BUSY
    assert not actions.confirm(actions.add(NORMAL), NORMAL)
    actions.open_again(opened)
    assert not actions.call(THOMAS) and scene.bench.desktop.opened == []
    # Une réservation par téléphone montre d'abord quoi dire : elle n'appelle pas encore.
    booked = scene.bench.confirm(TABLE)
    assert scene.bench.step(booked).status is StepStatus.OPENED
    actions.open_again(booked)
    assert scene.bench.desktop.opened == []
    # Un message, lui, s'ouvre quand même.
    written = replace(CALL, way=Way.WHATSAPP, text="Salut")
    scene.bench.confirm(written)
    assert len(scene.bench.desktop.opened) == 1
    scene.talker.end(CallEnd.DONE)
    assert actions.call(THOMAS)


def test_turning_the_module_off_hangs_up(scene: Scene) -> None:
    step_id = scene.bench.confirm(CALL)
    scene.actions.set_enabled(False)
    # Sans attendre : la fenêtre se figerait jusqu'à dix secondes.
    assert not scene.actions.is_talking and scene.talker.waited == 0
    assert scene.bench.step(step_id).status is StepStatus.DRAFT


def test_closing_iris_waits_until_it_is_hung_up(scene: Scene) -> None:
    scene.bench.confirm(CALL)
    scene.actions.stop()
    assert not scene.actions.is_talking and scene.talker.waited == 1


def test_taking_the_ai_consent_back_hangs_up(scene: Scene) -> None:
    """Sans l'IA, Iris ne ferait que déranger quelqu'un pour s'excuser."""
    step_id = scene.bench.confirm(CALL)
    scene.actions.set_ai_consent(False)
    assert not scene.actions.is_talking and scene.talker.waited == 0
    assert scene.bench.step(step_id).status is StepStatus.DRAFT


def test_where_iris_cannot_talk_a_call_stays_a_call(tmp_path: Path, qt_app: QApplication) -> None:
    del qt_app
    bench = ActionsBench(tmp_path)
    assert not bench.actions.can_talk and bench.actions.call_need(CALL) is None
    bench.confirm(CALL)
    assert bench.desktop.opened == [f"tel:{NUMBER}"]


def test_the_log_says_nothing_of_the_call(scene: Scene, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    scene.bench.confirm(CALL)
    scene.talker.end(CallEnd.DONE, "Il vient à 20 h.")
    for private in ("Thomas", "vient", "336", "Ada"):
        assert private not in caplog.text
