"""Faux module Autonomous Actions et fausse voix, pour l'écran : rien n'agit, tout se note."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, time
from itertools import count

from PySide6.QtCore import QObject, Signal

from shared.actions import (
    Action,
    Booking,
    BookingKind,
    Contact,
    Message,
    NewEvent,
    PastAction,
    Step,
    StepStatus,
    Way,
    missing_fields,
)
from shared.ask_ai import AiProblem
from shared.launcher.actions_controls import VoiceState
from shared.module_status import ModuleStatus

NOW = datetime(2026, 12, 29, 18, 0)
FRIDAY = date(2027, 1, 1)
TABLE = Booking(BookingKind.TABLE, place="La Table d'Ada", day=FRIDAY, time=time(20), people=2)
MESSAGE = Message("Thomas", "On dîne vendredi à 20 h ?", way=Way.WHATSAPP, phone="+33612345678")
DENTIST = NewEvent("Dentiste", day=FRIDAY, time=time(9))
THOMAS = Contact("Thomas", "+33612345678", "thomas@example.com")
JULIE = Contact("Julie", "+33687654321")


class FakeVoice(QObject):
    """Une écoute que le test fait avancer lui-même."""

    changed = Signal()

    def __init__(self, state: VoiceState = VoiceState.READY) -> None:
        super().__init__()
        self.state, self.text = state, ""
        self.download_share, self.download_mb = 0.0, 670
        self.can_speak, self.speaks = True, False
        self.calls: list[str] = []

    def go(self, state: VoiceState, text: str = "", share: float = 0.0) -> None:
        """Change d'état, comme le ferait le module."""
        self.state, self.text, self.download_share = state, text, share
        self.changed.emit()

    def download(self) -> None:
        self.calls.append("download")
        self.go(VoiceState.DOWNLOADING)

    def listen(self) -> None:
        self.calls.append("listen")
        self.go(VoiceState.LISTENING)

    def finish(self) -> None:
        self.calls.append("finish")
        self.go(VoiceState.WRITING, self.text)

    def cancel(self) -> None:
        self.calls.append("cancel")
        self.go(VoiceState.READY)

    def set_speaks(self, speaks: bool) -> None:
        self.speaks = speaks
        self.changed.emit()


class FakeActions(QObject):
    """Un module en mémoire, qui suit les règles du contrat sans rien ouvrir ni envoyer."""

    changed = Signal()

    def __init__(self, *actions: Action, voice: FakeVoice | None = None) -> None:
        super().__init__()
        self._ids = count(1)
        self.voice = voice
        self.status, self.ai_consent_granted = ModuleStatus.RUNNING, True
        self.request, self.is_thinking = "", False
        self.problem: AiProblem | None = None
        self.is_not_understood = False
        self.steps = tuple(Step(next(self._ids), action) for action in actions)
        self.is_memory_broken, self.booking_name = False, ""
        self.contacts: tuple[Contact, ...] = ()
        self.history: tuple[PastAction, ...] = ()
        # Ce que l'écran a demandé, dans l'ordre.
        self.asked: list[str] = []
        self.confirmed: list[Action] = []
        self.changes: list[Action] = []
        self.calls: list[tuple[str, int]] = []
        # Joué au milieu d'un appel à `confirm`.
        self.on_confirm: Callable[[], None] = lambda: None

    # ─── Pour le test ─────────────────────────────────────────────────────────

    def answer(
        self,
        *actions: Action,
        problem: AiProblem | None = None,
        is_not_understood: bool = False,
    ) -> None:
        """L'IA a répondu : ses fiches prennent la place de celles qui attendaient."""
        self.is_thinking, self.problem = False, problem
        self.is_not_understood = is_not_understood
        if actions:
            kept = tuple(one for one in self.steps if one.status is not StepStatus.DRAFT)
            self.steps = (*kept, *(Step(next(self._ids), action) for action in actions))
        self.changed.emit()

    def put(self, step_id: int, **changes: object) -> None:
        """Change une fiche sans passer par l'écran."""
        self.steps = tuple(
            replace(one, **changes) if one.id == step_id else one  # type: ignore[arg-type]
            for one in self.steps
        )
        self.changed.emit()

    def step(self, step_id: int) -> Step:
        return next(one for one in self.steps if one.id == step_id)

    # ─── Ce que l'écran demande ───────────────────────────────────────────────

    def set_enabled(self, enabled: bool) -> None:
        self.status = ModuleStatus.RUNNING if enabled else ModuleStatus.PAUSED
        self.changed.emit()

    def set_ai_consent(self, granted: bool) -> None:
        self.ai_consent_granted = granted
        self.changed.emit()

    def ask(self, text: str) -> None:
        self.asked.append(text)
        self.request, self.is_thinking = text, True
        self.problem, self.is_not_understood = None, False
        self.changed.emit()

    def stop_asking(self) -> None:
        self.is_thinking = False
        self.changed.emit()

    def add(self, action: Action) -> int:
        step = Step(next(self._ids), action)
        self.steps = (*self.steps, step)
        self.changed.emit()
        return step.id

    def change(self, step_id: int, action: Action) -> None:
        self.changes.append(action)
        self.put(step_id, action=action)

    def confirm(self, step_id: int, seen: Action) -> bool:
        self.on_confirm()
        step = next((one for one in self.steps if one.id == step_id), None)
        if step is None or step.status is not StepStatus.DRAFT or step.action != seen:
            return False
        if missing_fields(seen, NOW):
            return False
        self.confirmed.append(seen)
        opens = isinstance(seen, Booking) or (
            isinstance(seen, Message) and seen.way is not Way.COPY
        )
        self.put(step_id, status=StepStatus.OPENED if opens else StepStatus.DONE)
        return True

    def open_again(self, step_id: int) -> None:
        self.calls.append(("open_again", step_id))

    def finish(self, step_id: int) -> None:
        self.calls.append(("finish", step_id))
        self.put(step_id, status=StepStatus.DONE)

    def drop(self, step_id: int) -> None:
        self.calls.append(("drop", step_id))
        self.steps = tuple(one for one in self.steps if one.id != step_id)
        self.changed.emit()

    def set_booking_name(self, name: str) -> None:
        self.booking_name = name
        self.changed.emit()

    def keep_contact(self, contact: Contact) -> None:
        others = [one for one in self.contacts if one.name.casefold() != contact.name.casefold()]
        self.contacts = tuple(sorted((*others, contact), key=lambda one: one.name.casefold()))
        self.changed.emit()

    def forget_contact(self, name: str) -> None:
        self.contacts = tuple(one for one in self.contacts if one.name != name)
        self.changed.emit()

    def clear_history(self) -> None:
        self.history = ()
        self.changed.emit()
