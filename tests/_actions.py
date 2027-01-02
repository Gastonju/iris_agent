"""Autonomous Actions sans IA, sans agenda et sans rien ouvrir : ce que ses tests partagent."""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from modules.autonomous_actions.autonomous_actions import AutonomousActions
from modules.autonomous_actions.use_cases.call_talk import Errand
from modules.autonomous_actions.use_cases.hold_call import CallEnd, CallResult
from modules.autonomous_actions.use_cases.ports import Reading
from shared.actions import Action, Contact, PastAction, Step
from shared.agenda import Event, Saved
from shared.app_settings import SettingsStore
from shared.iris_memory.adapters.sqlite_consent_repository import SqliteConsentRepository
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher.actions_controls import TalkNeed, VoiceControls
from shared.task_kind import TaskKind

NOW = datetime(2026, 12, 29, 18, 0)

# Des fiches seules : elles s'ajoutent à celles déjà là, qui ne changent pas.
Answer = Reading | tuple[Action, ...] | Exception


class FakeInterpreter:
    """Rend les réponses prévues, l'une après l'autre, et garde ce qui lui a été demandé."""

    def __init__(self, *answers: Answer) -> None:
        self.answers = list(answers)
        self.asked: list[tuple[str, tuple[Action, ...], datetime]] = []
        self.languages: list[str] = []
        # Baissé par `hold` : l'IA réfléchit jusqu'à ce que le test le relève.
        self.may_answer = threading.Event()
        self.may_answer.set()

    def create(self, language: str) -> FakeInterpreter:
        """À donner au module comme `create_interpreter`."""
        self.languages.append(language)
        return self

    def hold(self) -> None:
        """L'IA réfléchit jusqu'à `may_answer.set()`."""
        self.may_answer.clear()

    def read(self, request: str, drafts: Sequence[Action], now: datetime) -> Reading:
        """Voir `Interpreter`."""
        answer = self.answers.pop(0)
        self.asked.append((request, tuple(drafts), now))
        assert self.may_answer.wait(5), "le test n'a jamais laissé l'IA répondre"
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, Reading) else Reading(tuple(drafts), answer)


class FakeNotebook:
    """Carnet gardé en mémoire. `is_broken` : plus rien ne s'y écrit."""

    def __init__(self, *contacts: Contact, booking_name: str = "") -> None:
        self.is_broken = False
        self.booking_name = booking_name
        self.contacts = contacts
        self.history: tuple[PastAction, ...] = ()

    def set_booking_name(self, name: str) -> bool:
        """Voir `Notebook`."""
        if not self.is_broken:
            self.booking_name = name
        return not self.is_broken

    def keep_contact(self, contact: Contact, old_name: str = "") -> bool:
        """Voir `Notebook`."""
        if not self.is_broken:
            self.forget_contact(old_name)
            self.forget_contact(contact.name)
            kept = (*self.contacts, contact)
            self.contacts = tuple(sorted(kept, key=lambda one: one.name.casefold()))
        return not self.is_broken

    def forget_contact(self, name: str) -> bool:
        """Voir `Notebook`."""
        if not self.is_broken:
            others = (one for one in self.contacts if one.name.casefold() != name.casefold())
            self.contacts = tuple(others)
        return not self.is_broken

    def keep_account_contacts(self, source: str, contacts: Sequence[Contact]) -> bool:
        """Voir `Notebook`."""
        if not self.is_broken:
            others = (one for one in self.contacts if one.source != source)
            kept = (*others, *(replace(one, source=source) for one in contacts))
            self.contacts = tuple(sorted(kept, key=lambda one: one.name.casefold()))
        return not self.is_broken

    def forget_account_contacts(self, source: str) -> bool:
        """Voir `Notebook`."""
        return self.keep_account_contacts(source, ())

    def add_to_history(self, past: PastAction) -> bool:
        """Voir `Notebook`."""
        if not self.is_broken:
            self.history = (past, *self.history)
        return not self.is_broken

    def clear_history(self) -> bool:
        """Voir `Notebook`."""
        if not self.is_broken:
            self.history = ()
        return not self.is_broken

    def start_over(self) -> bool:
        """Voir `Notebook`. Le trousseau répond de nouveau."""
        was_broken, self.is_broken = self.is_broken, False
        if was_broken:
            self.booking_name, self.contacts, self.history = "", (), ()
        return was_broken


class FakeDesktop:
    """Note ce qu'Iris ouvre et copie. `can_open` faux : aucune appli n'ouvre le lien."""

    def __init__(self) -> None:
        self.can_open = True
        self.opened: list[str] = []
        self.copied: list[str] = []
        # Ce qui se passe pendant l'ouverture, comme un second clic.
        self.while_opening: Callable[[], object] | None = None

    def open(self, address: str) -> bool:
        """Voir `Desktop`."""
        if self.while_opening is not None:
            self.while_opening()
        if self.can_open:
            self.opened.append(address)
        return self.can_open

    def copy(self, text: str) -> None:
        """Voir `Desktop`."""
        self.copied.append(text)


class FakeDiary:
    """Agenda qui répond `saves` aussitôt, ou plus tard, par `waiting`, si `saves` vaut `None`."""

    def __init__(self) -> None:
        self.saves: Saved | None = Saved.EVERYWHERE
        self.keeps_tasks = True
        self.events: list[Event] = []
        self.tasks: list[tuple[str, TaskKind, date | None]] = []
        self.waiting: list[Callable[[Saved], None]] = []

    def add_event(self, event: Event, on_saved: Callable[[Saved], None]) -> None:
        """Voir `Diary`."""
        self.events.append(event)
        if self.saves is None:
            self.waiting.append(on_saved)
        else:
            on_saved(self.saves)

    def add_task(self, title: str, kind: TaskKind, due: date | None) -> bool:
        """Voir `Diary`."""
        if self.keeps_tasks:
            self.tasks.append((title, kind, due))
        return self.keeps_tasks


class FakeTalker:
    """Ce qui parle dans un appel : le test dit comment l'appel finit."""

    def __init__(self) -> None:
        self.is_busy = False
        self.need: TalkNeed | None = None
        # Les langues installées. Vide : celle d'Iris.
        self.languages = {"", "fr", "en"}
        self.errands: list[Errand] = []
        # Combien de fois on a attendu que l'appel soit raccroché : la fenêtre se fige pendant.
        self.waited = 0
        self.dial: Callable[[], bool] = lambda: False
        self._on_ended: Callable[[CallResult], None] = lambda _result: None

    def need_in(self, language: str) -> TalkNeed | None:
        """Voir `Talker`."""
        return self.need if language in self.languages else TalkNeed.VOICE

    def start(
        self, errand: Errand, dial: Callable[[], bool], on_ended: Callable[[CallResult], None]
    ) -> None:
        """Voir `Talker`."""
        self.is_busy = True
        self.errands.append(errand)
        self.dial, self._on_ended = dial, on_ended

    def end(self, end: CallEnd, text: str = "") -> None:
        """Termine l'appel."""
        self.is_busy = False
        self._on_ended(CallResult(end, text))

    def hang_up(self) -> None:
        """Voir `Talker`."""
        if self.is_busy:
            self.end(CallEnd.STOPPED)

    def stop(self) -> None:
        """Voir `Talker`."""
        self.waited += 1
        self.hang_up()


class ActionsBench:
    """Le module et tout ce qui l'entoure. Rien n'en sort : ni lien, ni copie, ni demande."""

    def __init__(
        self,
        folder: Path,
        *answers: Answer,
        contacts: tuple[Contact, ...] = (),
        ai_allowed: bool = True,
        country: str | None = "FR",
        voice: VoiceControls | None = None,
    ) -> None:
        """Prépare le module.

        Args:
            folder: Dossier vide, pour ses réglages et son accord.
            answers: Réponses de l'IA, une par demande.
            contacts: Personnes déjà dans le carnet.
            ai_allowed: Accord pour l'envoi à l'IA.
            country: Pays du PC, `None` pour le vrai.
            voice: Demande à la voix.
        """
        self.now = NOW
        self.ai = FakeInterpreter(*answers)
        self.notebook = FakeNotebook(*contacts)
        self.desktop, self.diary = FakeDesktop(), FakeDiary()
        self.settings = SettingsStore(folder / "settings.json")
        self.consents = ConsentManager(SqliteConsentRepository(folder / "iris_memory.db"))
        self.consents.set_consent(ConsentFeature.CLOUD_ACTIONS, granted=ai_allowed)
        self.actions = AutonomousActions(
            self.consents,
            self.notebook,
            self.desktop,
            self.diary,
            self.ai.create,
            settings=self.settings,
            voice=voice,
            country=country,
            now=lambda: self.now,
        )

    @property
    def gone(self) -> tuple[Action, ...]:
        """Les fiches qui peuvent revenir."""
        return tuple(step.action for step in self.actions.dropped)

    @property
    def shown(self) -> tuple[Action, ...]:
        """Ce que disent les fiches, dans l'ordre."""
        return tuple(step.action for step in self.actions.steps)

    def step(self, step_id: int) -> Step:
        """La fiche qui porte ce numéro."""
        return next(step for step in self.actions.steps if step.id == step_id)

    def ask(self, text: str = "demande") -> None:
        """Envoie une demande et attend sa réponse."""
        self.actions.ask(text)
        let_ai_finish()

    def confirm(self, action: Action) -> int:
        """Ajoute une fiche, la confirme telle qu'elle est affichée, et rend son numéro."""
        step_id = self.actions.add(action)
        assert self.actions.confirm(step_id, self.step(step_id).action)
        return step_id


def let_ai_finish() -> None:
    """Attend la fin des demandes à l'IA, puis laisse leurs réponses arriver au module."""
    for thread in threading.enumerate():
        if thread.name == "actions-ai":
            thread.join(5)
            assert not thread.is_alive(), "l'IA réfléchit encore"
    QCoreApplication.processEvents()
