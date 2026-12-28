"""Faux module Autonomous Actions et fausse voix, pour l'écran : rien n'agit, tout se note."""

from __future__ import annotations

from collections.abc import Callable, Mapping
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
        is_download = self.state is VoiceState.DOWNLOADING
        self.go(VoiceState.NOT_INSTALLED if is_download else VoiceState.READY)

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
        self.booking_name = ""
        # En panne, rien ne se garde. `can_start_over` faux : le coffre ne répond toujours pas.
        self.is_memory_broken, self.can_start_over = False, True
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
        *added: Action,
        corrected: Mapping[int, Action | None] | None = None,
        problem: AiProblem | None = None,
    ) -> None:
        """L'IA a répondu. Sans rien changer, elle n'a pas compris.

        Args:
            added: Fiches nouvelles, à la fin.
            corrected: Fiches corrigées sur place, par numéro. `None` : la demande l'annule.
            problem: Pourquoi elle n'a pas répondu.
        """
        before, told = self.steps, corrected or {}
        drafts = (replace(one, action=told.get(one.id, one.action)) for one in before)  # type: ignore[arg-type]
        self.steps = (
            *(one for one in drafts if one.action is not None),
            *(Step(next(self._ids), action) for action in added),
        )
        self.is_thinking, self.problem = False, problem
        self.is_not_understood = problem is None and self.steps == before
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
        # Sur une ligne, comme le vrai module.
        self.request, self.is_thinking = " ".join(text.split()), True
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

    def start_memory_over(self) -> bool:
        self.calls.append(("start_memory_over", 0))
        if self.can_start_over:
            self.is_memory_broken, self.booking_name = False, ""
            self.contacts, self.history = (), ()
        self.changed.emit()
        return self.can_start_over

    def set_booking_name(self, name: str) -> None:
        if not self.is_memory_broken:
            self.booking_name = name
        self.changed.emit()

    def keep_contact(self, contact: Contact) -> None:
        if not self.is_memory_broken:
            same = contact.name.casefold()
            others = [one for one in self.contacts if one.name.casefold() != same]
            kept = sorted((*others, contact), key=lambda one: one.name.casefold())
            self.contacts = tuple(kept)
        self.changed.emit()

    def forget_contact(self, name: str) -> None:
        self.contacts = tuple(one for one in self.contacts if one.name != name)
        self.changed.emit()

    def clear_history(self) -> None:
        self.history = ()
        self.changed.emit()
