"""Faux module Autonomous Actions et fausse voix, pour l'écran : rien n'agit, tout se note."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date, datetime, time
from itertools import count

from PySide6.QtCore import QObject, Signal

from shared.actions import (
    MAX_CONTACTS,
    MAX_REQUEST_CHARS,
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
    as_agreed,
    is_led_by_iris,
    missing_fields,
)
from shared.ask_ai import AiProblem
from shared.clean_text import several_lines
from shared.contact_accounts import ContactAccountControls
from shared.launcher.actions_controls import TalkNeed, VoiceState, WakeState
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

    def take(self) -> str:
        self.calls.append("take")
        text = self.text
        self.go(VoiceState.READY)
        return text

    def cancel(self) -> None:
        self.calls.append("cancel")
        is_download = self.state is VoiceState.DOWNLOADING
        self.go(VoiceState.NOT_INSTALLED if is_download else VoiceState.READY)

    def set_speaks(self, speaks: bool) -> None:
        self.speaks = speaks
        self.changed.emit()


class FakeHandsFree(QObject):
    """L'écoute de « Hi Iris », sans micro."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.is_on, self.state = False, WakeState.OFF
        self.is_direct = True

    def set_on(self, on: bool) -> None:
        self.is_on = on
        self.go(WakeState.LISTENING if on else WakeState.OFF)

    def go(self, state: WakeState) -> None:
        """Change d'état, comme le ferait le module."""
        self.state = state
        self.changed.emit()


class FakeActions(QObject):
    """Un module en mémoire, qui suit les règles du contrat sans rien ouvrir ni envoyer."""

    changed = Signal()

    def __init__(self, *actions: Action, voice: FakeVoice | None = None) -> None:
        super().__init__()
        self._ids = count(1)
        self.voice = voice
        self.accounts: ContactAccountControls | None = None
        self.hands_free: FakeHandsFree | None = None
        self.status, self.ai_consent_granted = ModuleStatus.RUNNING, True
        self.request, self.is_thinking = "", False
        self.problem: AiProblem | None = None
        self.is_not_understood = self.is_partly_read = False
        self.is_all_noted = True
        self.steps = tuple(Step(next(self._ids), action) for action in actions)
        self.booking_name = ""
        # En panne, rien ne se garde. `can_start_over` faux : le coffre ne répond toujours pas.
        self.is_memory_broken, self.can_start_over = False, True
        # Le coffre répond, mais rien ne s'écrit.
        self.is_disk_full = False
        # Fiches qui viennent d'être retirées, et peuvent revenir. Puis celles d'avant la demande,
        # et celles que sa réponse a retirées.
        self._dropped: tuple[Step, ...] = ()
        self._dropped_before: tuple[Step, ...] = ()
        self._dropped_by_answer: tuple[Step, ...] = ()
        # Le texte ne tient pas dans un lien.
        self.is_text_too_long = False
        # Iris sait parler dans un appel, et ce qui l'en empêche.
        self.can_talk = True
        self.need: TalkNeed | None = None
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
        is_partly_read: bool = False,
    ) -> None:
        """L'IA a répondu. Sans rien changer, elle n'a pas compris.

        Args:
            added: Fiches nouvelles, à la fin.
            corrected: Fiches corrigées sur place, par numéro. `None` : la demande l'annule.
            problem: Pourquoi elle n'a pas répondu.
            is_partly_read: Une partie de sa réponse ne se lisait pas.
        """
        before, told = self.steps, corrected or {}
        drafts = (
            replace(one, action=told.get(one.id, one.action), is_corrected=one.id in told)  # type: ignore[arg-type]
            for one in before
        )
        if added or told:
            # Sans rien de changé, la fiche retirée juste avant peut encore revenir.
            kept = (one for one in self._dropped if one not in self._dropped_before)
            gone = tuple(one for one in before if told.get(one.id, one) is None)
            self._dropped, self._dropped_by_answer = (*kept, *gone), gone
        self.steps = (
            *(one for one in drafts if one.action is not None),
            *(Step(next(self._ids), action) for action in added),
        )
        self.is_thinking, self.problem = False, problem
        self.is_not_understood = problem is None and not added and not told
        self.is_partly_read = is_partly_read
        self.is_all_noted = bool(added or told) and not is_partly_read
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
        self._dropped_before = self._dropped
        # Nettoyée comme par le vrai module.
        self.request, self.is_thinking = several_lines(text, MAX_REQUEST_CHARS), True
        self.problem, self.is_not_understood, self.is_partly_read = None, False, False
        self.is_all_noted = False
        self.changed.emit()

    def stop_asking(self) -> None:
        self.is_thinking, self.request = False, ""
        self.changed.emit()

    def add(self, action: Action) -> int:
        step, self._dropped = Step(next(self._ids), action), ()
        self.steps = (*self.steps, step)
        self.is_not_understood, self.is_partly_read, self.is_all_noted = False, False, True
        self.changed.emit()
        return step.id

    def change(self, step_id: int, action: Action) -> None:
        self.changes.append(action)
        old = self.step(step_id)
        if old.status is StepStatus.OPENED:
            assert isinstance(action, Booking)
            assert isinstance(old.action, Booking)
            action = as_agreed(old.action, action)
        self.put(step_id, action=action, is_corrected=False)

    def leaves_text_out(self, action: Action) -> bool:
        return self.is_text_too_long

    def call_need(self, action: Action) -> TalkNeed | None:
        is_blocked = self.need is TalkNeed.BUSY or is_led_by_iris(action)
        return self.need if is_blocked else None

    def confirm(self, step_id: int, seen: Action) -> bool:
        self.on_confirm()
        step = next((one for one in self.steps if one.id == step_id), None)
        if step is None or step.status is not StepStatus.DRAFT or step.action != seen:
            return False
        if self.call_need(seen) is not None or missing_fields(seen, NOW):
            return False
        self.confirmed.append(seen)
        opens = isinstance(seen, Booking) or (
            isinstance(seen, Message) and seen.way is not Way.COPY
        )
        status = StepStatus.OPENED if opens else StepStatus.DONE
        self.put(step_id, status=status, is_corrected=False)
        return True

    def open_again(self, step_id: int) -> None:
        self.calls.append(("open_again", step_id))

    def finish(self, step_id: int) -> None:
        self.calls.append(("finish", step_id))
        self.put(step_id, status=StepStatus.DONE)

    def drop(self, step_id: int) -> None:
        self.calls.append(("drop", step_id))
        old = self.step(step_id)
        # Ranger ce qui est fini n'empêche pas de reprendre la fiche retirée juste avant.
        if old.status is not StepStatus.DONE:
            kept = (one for one in self._dropped if one in self._dropped_by_answer)
            self._dropped = (*kept, old)
        self.steps = tuple(one for one in self.steps if one.id != step_id)
        self.changed.emit()

    @property
    def dropped(self) -> tuple[Step, ...]:
        return self._dropped

    def take_back(self) -> None:
        self.calls.append(("take_back", 0))
        self.steps = tuple(sorted((*self.steps, *self._dropped), key=lambda one: one.id))
        self._dropped = ()
        self.changed.emit()

    def start_memory_over(self) -> bool:
        self.calls.append(("start_memory_over", 0))
        if self.can_start_over:
            self.is_memory_broken, self.booking_name = False, ""
            self.contacts, self.history = (), ()
        self.changed.emit()
        return self.can_start_over

    def set_booking_name(self, name: str) -> bool:
        if self._can_keep:
            self.booking_name = name
        self.changed.emit()
        return self._can_keep

    def keep_contact(self, contact: Contact, old_name: str = "") -> bool:
        gone = {contact.name.casefold(), old_name.casefold()}
        others = [one for one in self.contacts if one.name.casefold() not in gone]
        is_kept = self._can_keep and len(others) < MAX_CONTACTS
        if is_kept:
            kept = sorted((*others, contact), key=lambda one: one.name.casefold())
            self.contacts = tuple(kept)
        self.changed.emit()
        return is_kept

    def contacts_named(self, name: str) -> tuple[Contact, ...]:
        """Nom entier, ou prénom seul. Le vrai module pardonne aussi un accent oublié."""
        wanted = name.casefold()
        names = ((one, one.name.casefold()) for one in self.contacts)
        return tuple(one for one, whole in names if wanted in (whole, whole.split()[0]))

    def forget_contact(self, name: str) -> bool:
        if self._can_keep:
            self.contacts = tuple(one for one in self.contacts if one.name != name)
        self.changed.emit()
        return self._can_keep

    def clear_history(self) -> bool:
        if self._can_keep:
            self.history = ()
        self.changed.emit()
        return self._can_keep

    @property
    def _can_keep(self) -> bool:
        return not self.is_memory_broken and not self.is_disk_full
