"""Module Autonomous Actions : une demande devient des fiches, et chacune attend un clic.

Iris prépare, la personne finit : il ne paie, n'appelle et n'envoie jamais lui-même. L'IA ne fait
que remplir des fiches. Seul `confirm`, avec la fiche exacte que la personne a vue, agit.
"""

from __future__ import annotations

import itertools
import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from functools import partial

from PySide6.QtCore import QLocale, QObject, Signal

from modules.autonomous_actions.use_cases.carry_out import (
    after_saving,
    carry_out,
    event_of,
    leaves_text_out,
    past_of,
    show,
)
from modules.autonomous_actions.use_cases.ports import (
    Desktop,
    Diary,
    Interpreter,
    Notebook,
    Reading,
)
from shared.action_texts import question_about, title_of
from shared.actions import (
    MAX_REQUEST_CHARS,
    MAX_SHORT_CHARS,
    Action,
    Booking,
    Contact,
    Message,
    NewEvent,
    PastAction,
    Step,
    StepStatus,
    Way,
    as_agreed,
    missing_fields,
)
from shared.agenda import Saved
from shared.app_settings import SettingsStore
from shared.ask_ai import AiError, AiProblem
from shared.i18n import tr, translator
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher.actions_controls import VoiceControls, VoiceState
from shared.module_status import ModuleStatus
from shared.phone_number import is_international, tidy_phone
from shared.plain_text import plain

logger = logging.getLogger(__name__)

_ENABLED_SETTING = "autonomous_actions_enabled"
_CONSENT = ConsentFeature.CLOUD_ACTIONS
# Ce qu'Iris dit, en français, à traduire avec `tr()`.
_READY = "C'est prêt. Relis, puis confirme."
_DROPPED = "C'est retiré."
_ALL_DONE = "Tout est prêt"


class AutonomousActions(QObject):
    """Ce que la fenêtre d'Iris montre et demande (`ActionsControls`). Tout sur le fil Qt."""

    changed = Signal()
    # Ce qu'Iris répond à une demande, ou dit quand tout est fini : à lire à voix haute.
    replied = Signal(str)

    # Le numéro de la demande, pour écarter ce qui revient d'une demande abandonnée, puis un
    # `AiProblem`, un `Reading`, ou `None` si rien n'est parti.
    _answered = Signal(int, object)

    def __init__(
        self,
        consents: ConsentManager,
        notebook: Notebook,
        desktop: Desktop,
        diary: Diary,
        create_interpreter: Callable[[str], Interpreter],
        *,
        settings: SettingsStore | None = None,
        voice: VoiceControls | None = None,
        country: str | None = None,
        now: Callable[[], datetime] = datetime.now,
        parent: QObject | None = None,
    ) -> None:
        """Prépare le module, sans aucune fiche.

        Args:
            consents: Accord de la personne pour l'envoi à l'IA.
            notebook: Contacts, nom des réservations et historique.
            desktop: Ce qui ouvre un lien et remplit le presse-papiers.
            diary: L'agenda et la liste des tâches.
            create_interpreter: Construit ce qui comprend une demande, dans la langue donnée.
            settings: Réglages conservés d'un lancement à l'autre. Sans eux, le module est allumé
                à chaque départ.
            voice: Demande à la voix, `None` si elle n'existe pas ici.
            country: Pays des numéros écrits sans indicatif, en deux lettres (celui du système par
                défaut).
            now: Moment présent.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._consents, self._notebook = consents, notebook
        self._desktop, self._diary = desktop, diary
        self._create_interpreter = create_interpreter
        self._settings, self._voice = settings, voice
        self._country = country if country is not None else _system_country()
        self._now = now
        self._enabled = settings is None or settings.get(_ENABLED_SETTING) is not False
        # Par numéro, dans l'ordre où la fenêtre les montre.
        self._steps: dict[int, Step] = {}
        self._ids = itertools.count(1)
        # Un jeton par enregistrement en cours : la réponse de l'agenda ne compte qu'une fois.
        self._saving: dict[int, object] = {}
        self._request, self._ticket = "", 0
        # Fiches parties avec la demande en cours : sa réponse ne touche qu'à elles.
        self._sent: tuple[int, ...] = ()
        # Fiches retirées, qui peuvent revenir : l'IA se trompe parfois, un doigt aussi.
        self._dropped: dict[int, Step] = {}
        self._is_thinking = self._is_not_understood = self._is_partly_read = False
        self._problem: AiProblem | None = None
        self._answered.connect(self._on_answered)

    # ─── Marche, arrêt et réglages ────────────────────────────────────────────

    def stop(self) -> None:
        """N'attend plus rien et ferme le micro. Le réglage de la personne ne change pas."""
        self._forget_request()
        if self._voice is not None:
            self._voice.cancel()

    @property
    def status(self) -> ModuleStatus:
        """Ce que fait le module en ce moment."""
        return ModuleStatus.RUNNING if self._enabled else ModuleStatus.PAUSED

    def set_enabled(self, enabled: bool) -> None:
        """Allume ou éteint le module, et s'en souvient. Les fiches restent."""
        self._enabled = enabled
        if self._settings is not None:
            self._settings.set(_ENABLED_SETTING, enabled)
        if not enabled:
            self.stop()
        self.changed.emit()

    @property
    def ai_consent_granted(self) -> bool:
        """La personne accepte que ses demandes soient envoyées à l'IA."""
        return self._consents.is_granted(_CONSENT)

    def set_ai_consent(self, granted: bool) -> None:
        """Accorde ou retire l'accord pour l'IA."""
        self._consents.set_consent(_CONSENT, granted=granted)
        if not granted:
            self._forget_request()
        self.changed.emit()

    @property
    def voice(self) -> VoiceControls | None:
        """Demande à la voix, `None` si elle n'existe pas ici."""
        return self._voice

    # ─── Demander ─────────────────────────────────────────────────────────────

    def ask(self, text: str) -> None:
        """Comprend une demande écrite, avec l'IA, et prépare les fiches.

        Un seul envoi par demande, même en cas d'échec : le quota de l'IA est partagé par tous.
        """
        # Un peu plus que ce qui part : un numéro coupé là passerait pour entier.
        request = _tidy_text(text, MAX_REQUEST_CHARS + MAX_SHORT_CHARS)
        if not request or not self._enabled or not self.ai_consent_granted:
            return
        self._forget_request()
        voice, self._dropped = self._voice, {}
        if voice is not None and voice.state in (VoiceState.LISTENING, VoiceState.WRITING):
            # Écrite micro ouvert : ce qu'il entend encore prendrait la place de cette demande.
            voice.cancel()
        drafts = [step for step in self._steps.values() if step.status is StepStatus.DRAFT]
        self._sent = tuple(step.id for step in drafts)
        self._request, self._is_thinking = request[:MAX_REQUEST_CHARS], True
        self._problem, self._is_not_understood = None, False
        actions = tuple(step.action for step in drafts)
        # Fil `daemon` : quitter Iris n'attend pas la réponse.
        threading.Thread(
            target=self._work,
            args=(self._ticket, translator.language, request, actions, self._now()),
            name="actions-ai",
            daemon=True,
        ).start()
        self.changed.emit()

    def stop_asking(self) -> None:
        """N'attend plus la réponse en cours."""
        if self._is_thinking:
            self._forget_request()
            self.changed.emit()

    @property
    def request(self) -> str:
        """Dernière demande envoyée. Vide au départ, ou si elle a été arrêtée."""
        return self._request

    @property
    def is_thinking(self) -> bool:
        """La réponse est attendue."""
        return self._is_thinking

    @property
    def problem(self) -> AiProblem | None:
        """Pourquoi l'IA n'a pas répondu à la dernière demande."""
        return self._problem

    @property
    def is_not_understood(self) -> bool:
        """L'IA a répondu, mais n'y a trouvé aucune action qu'Iris sait préparer."""
        return self._is_not_understood

    @property
    def is_partly_read(self) -> bool:
        """Une partie de la réponse de l'IA ne se lisait pas : une fiche ou une heure manque."""
        return self._is_partly_read

    def _forget_request(self) -> None:
        self._ticket += 1
        if self._is_thinking:
            # Sans réponse, aucune fiche ne vient d'elle.
            self._is_thinking, self._request = False, ""

    def _work(
        self,
        ticket: int,
        language: str,
        request: str,
        drafts: tuple[Action, ...],
        now: datetime,
    ) -> None:
        answer: AiProblem | Reading | None = None
        try:
            # Relu juste avant l'envoi : la personne a pu changer d'avis entre-temps.
            if ticket == self._ticket and self.ai_consent_granted:
                answer = self._create_interpreter(language).read(request, drafts, now)
        except AiError as error:
            answer = error.problem
        except Exception as error:
            # Jamais la trace ni le message : ils peuvent réciter la demande.
            logger.error("Demande d'action à l'IA en échec : %s.", type(error).__name__)
            answer = AiProblem.FAILED
        self._answered.emit(ticket, answer)

    def _on_answered(self, ticket: int, answer: AiProblem | Reading | None) -> None:
        if ticket != self._ticket:
            return
        self._is_thinking = False
        if not self.ai_consent_granted:
            # L'accord peut aussi être retiré sans passer par ce module.
            answer = None
        if answer is None:
            self._request = ""
        reply = ""
        if isinstance(answer, Reading):
            before = self.steps
            touched = self._take(answer)
            self._is_not_understood = self.steps == before
            if touched or self._dropped:
                reply = self._reply(touched)
        else:
            self._problem = answer
        self.changed.emit()
        if reply:
            self.replied.emit(reply)

    def _take(self, reading: Reading) -> list[int]:
        """Corrige, retire et ajoute les fiches que la demande concerne. Les autres ne bougent pas.

        Returns:
            Les fiches corrigées ou ajoutées.
        """
        touched: list[int] = []
        self._dropped = {}
        for step_id, action in zip(self._sent, reading.drafts, strict=True):
            if action is None:
                self._dropped[step_id] = self._steps.pop(step_id)
            elif action != self._steps[step_id].action:
                touched.append(self._receive(step_id, action))
        return [*touched, *(self._receive(next(self._ids), action) for action in reading.added)]

    def _receive(self, step_id: int, action: Action) -> int:
        """Montre une fiche remplie par l'IA, à confirmer."""
        if isinstance(action, Message):
            action = replace(action, phone=tidy_phone(action.phone, self._country))
            action = _with_contact(action, self._notebook.contacts)
        self._steps[step_id] = Step(step_id, action)
        return step_id

    def _reply(self, touched: Sequence[int]) -> str:
        """Demande ce qui manque à la première fiche incomplète."""
        now = self._now()
        for step_id in touched:
            action = self._steps[step_id].action
            if missing := missing_fields(action, now):
                return f"{title_of(action)}. {question_about(action, missing)}"
        return tr(_READY if touched else _DROPPED)

    # ─── Les fiches ───────────────────────────────────────────────────────────

    @property
    def steps(self) -> tuple[Step, ...]:
        """Actions en cours et terminées depuis l'ouverture d'Iris, dans l'ordre des demandes."""
        return tuple(self._steps.values())

    def add(self, action: Action) -> int:
        """Ajoute une fiche à remplir soi-même, sans IA, et rend son numéro."""
        self._forget_request()
        self._dropped = {}
        step = Step(next(self._ids), action)
        self._steps[step.id] = step
        self.changed.emit()
        return step.id

    def change(self, step_id: int, action: Action) -> None:
        """Remplace le contenu d'une fiche pas encore confirmée.

        Gardé à la lettre : `confirm` le compare à ce qui est affiché. D'une réservation ouverte,
        seul ce que garde `as_agreed` change encore : il n'y avait peut-être plus de place.
        """
        step = self._steps.get(step_id)
        if step is None:
            return
        if self._draft(step_id) is not None:
            changed = Step(step_id, action)
        elif (
            step.status is StepStatus.OPENED
            and isinstance(step.action, Booking)
            and isinstance(action, Booking)
        ):
            changed = replace(step, action=as_agreed(step.action, action))
        else:
            return
        self._steps[step_id] = changed
        self.changed.emit()

    def leaves_text_out(self, action: Action) -> bool:
        """Le texte est trop long pour être mis d'avance : confirmer le copiera."""
        return leaves_text_out(action, self._notebook.booking_name)

    def drop(self, step_id: int) -> None:
        """Retire une fiche, sans rien faire d'autre. Pas encore terminée, elle peut revenir."""
        step = self._steps.get(step_id)
        if step is None or (self._is_thinking and step.status is StepStatus.DRAFT):
            return
        del self._steps[step_id]
        is_over = step.status in (StepStatus.WORKING, StepStatus.DONE)
        self._dropped = {} if is_over else {step_id: step}
        self._saving.pop(step_id, None)
        self.changed.emit()

    @property
    def dropped(self) -> tuple[Action, ...]:
        """Fiches qui viennent d'être retirées, d'un clic ou par la dernière demande."""
        return tuple(step.action for step in self._dropped.values())

    def take_back(self) -> None:
        """Remet ces fiches à leur place."""
        self._steps = dict(sorted((self._steps | self._dropped).items()))
        self._dropped = {}
        self.changed.emit()

    def confirm(self, step_id: int, seen: Action) -> bool:
        """Exécute une action. À n'appeler que sur un clic de la personne.

        Args:
            step_id: La fiche.
            seen: L'action telle qu'elle est affichée. Si elle a changé depuis, rien n'est fait.

        Returns:
            Faux si rien n'a été tenté. Un essai raté rend vrai : la fiche dit alors pourquoi.
        """
        step = self._draft(step_id)
        if step is None or not self._enabled or step.action != seen:
            return False
        if missing_fields(step.action, self._now()):
            return False
        # Avant d'agir : ouvrir un lien peut laisser passer le clic suivant.
        step = replace(step, status=StepStatus.WORKING, problem=None)
        self._put(step)
        if isinstance(step.action, NewEvent):
            self._save(step, StepStatus.DRAFT)
        else:
            name = self._notebook.booking_name
            self._settle(carry_out(step, name, self._desktop, self._diary))
        self.changed.emit()
        return True

    def open_again(self, step_id: int) -> None:
        """Rouvre la page ou l'appli d'une action déjà confirmée, ou recopie son texte."""
        step = self._steps.get(step_id)
        if step is None or not self._enabled:
            return
        if step.status not in (StepStatus.OPENED, StepStatus.DONE):
            return
        shown = show(step, self._notebook.booking_name, self._desktop)
        # Ouvrir peut laisser passer un autre clic, qui a retiré ou terminé la fiche.
        if self._steps.get(step_id) is step:
            self._put(shown)
        self.changed.emit()

    def finish(self, step_id: int) -> None:
        """La personne dit que c'est réservé, ou envoyé. Une réservation va alors dans l'agenda."""
        step = self._steps.get(step_id)
        if step is None or not self._enabled or step.status is not StepStatus.OPENED:
            return
        if isinstance(step.action, Booking):
            step = replace(step, status=StepStatus.WORKING, problem=None)
            self._put(step)
            self._save(step, StepStatus.OPENED)
        else:
            self._settle(replace(step, status=StepStatus.DONE, problem=None))
        self.changed.emit()

    def _draft(self, step_id: int) -> Step | None:
        """La fiche, si la personne peut la toucher : pas confirmée, et l'IA ne la relit pas."""
        step = self._steps.get(step_id)
        if step is None or self._is_thinking or step.status is not StepStatus.DRAFT:
            return None
        return step

    def _put(self, step: Step) -> None:
        self._steps[step.id] = step
        # Le genre et l'état seulement : jamais un nom, un texte ou un lien.
        logger.info("%s : %s.", type(step.action).__name__, step.problem or step.status)

    def _settle(self, step: Step) -> None:
        """Range ce que donne une fiche confirmée, et retient l'action si elle est terminée."""
        # Retirée pendant ce temps.
        if step.id not in self._steps:
            return
        self._put(step)
        if step.status is StepStatus.DONE:
            self._notebook.add_to_history(past_of(step.action, self._now()))
            if all(one.status is StepStatus.DONE for one in self._steps.values()):
                self.replied.emit(tr(_ALL_DONE))

    def _save(self, step: Step, retry: StepStatus) -> None:
        """Met une fiche dans l'agenda, qui peut répondre aussitôt ou plus tard."""
        event = event_of(step.action)
        if event is None:
            self._settle(after_saving(step, Saved.NOWHERE, retry))
            return
        attempt = self._saving[step.id] = object()
        self._diary.add_event(event, partial(self._on_saved, step, attempt, retry))

    def _on_saved(self, step: Step, attempt: object, retry: StepStatus, saved: Saved) -> None:
        # Déjà répondu, ou fiche retirée entre-temps.
        if self._saving.get(step.id) is not attempt:
            return
        del self._saving[step.id]
        self._settle(after_saving(step, saved, retry))
        self.changed.emit()

    # ─── Ce qu'Iris retient ───────────────────────────────────────────────────

    @property
    def is_memory_broken(self) -> bool:
        """Le trousseau du système ne répond pas : rien ne peut être retenu."""
        return self._notebook.is_broken

    def start_memory_over(self) -> bool:
        """Repart d'un carnet vide. À n'appeler qu'après confirmation : l'ancien ne se lira plus.

        Returns:
            Faux si l'ancien carnet est toujours là : relu entre-temps, ou trousseau toujours
            muet. `is_memory_broken` les distingue.
        """
        is_new = self._notebook.start_over()
        self.changed.emit()
        return is_new

    @property
    def booking_name(self) -> str:
        """Nom donné aux réservations, vide s'il n'est pas choisi."""
        return self._notebook.booking_name

    def set_booking_name(self, name: str) -> bool:
        """Change ce nom. Rend faux s'il n'a pas pu être gardé."""
        is_kept = self._notebook.set_booking_name(_tidy_text(name, MAX_SHORT_CHARS))
        self.changed.emit()
        return is_kept

    @property
    def contacts(self) -> tuple[Contact, ...]:
        """Personnes à qui écrire, par ordre alphabétique."""
        return self._notebook.contacts

    def keep_contact(self, contact: Contact, old_name: str = "") -> bool:
        """Ajoute un contact, ou remplace celui du même nom (voir `ActionsControls`)."""
        name = _tidy_text(contact.name, MAX_SHORT_CHARS)
        if not name:
            return False
        tidy = Contact(name, tidy_phone(contact.phone, self._country), contact.email.strip())
        is_kept = self._notebook.keep_contact(tidy, old_name)
        self.changed.emit()
        return is_kept

    def forget_contact(self, name: str) -> bool:
        """Retire un contact. Rend faux s'il est toujours là."""
        is_gone = self._notebook.forget_contact(name)
        self.changed.emit()
        return is_gone

    @property
    def history(self) -> tuple[PastAction, ...]:
        """Actions terminées, la plus récente d'abord."""
        return self._notebook.history

    def clear_history(self) -> bool:
        """Vide l'historique. À n'appeler qu'après confirmation. Rend faux s'il est toujours là."""
        is_empty = self._notebook.clear_history()
        self.changed.emit()
        return is_empty


def _system_country() -> str:
    return QLocale.territoryToCode(QLocale.system().territory())


def _tidy_text(text: str, max_chars: int) -> str:
    return " ".join(text.split())[:max_chars].rstrip()


def _with_contact(message: Message, contacts: tuple[Contact, ...]) -> Message:
    """Remplit le numéro et l'adresse d'un message, si son destinataire ne fait aucun doute.

    Un nom qui désigne deux contacts n'en choisit aucun : le message irait à quelqu'un d'autre.
    """
    if message.phone or message.email:
        return message
    wanted = _name_words(message.recipient)
    known = [(contact, _name_words(contact.name)) for contact in contacts]
    found = [contact for contact, words in known if wanted and wanted in (words, words[:1])]
    if len(found) != 1:
        return message
    contact, way = found[0], message.way
    if way is None and is_international(contact.phone):
        way = Way.WHATSAPP
    elif way is None and contact.email:
        way = Way.EMAIL
    return replace(message, phone=contact.phone, email=contact.email, way=way)


def _name_words(name: str) -> list[str]:
    return plain(name).split()
