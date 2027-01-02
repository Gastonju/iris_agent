"""Module Autonomous Actions : une demande devient des fiches, et chacune attend un clic.

Iris prépare, la personne finit : il ne paie et n'envoie jamais lui-même. L'IA ne fait que remplir
des fiches. Seul `confirm`, avec la fiche exacte que la personne a vue, agit. Une exception, voulue
par Gaston (2026-12-31) : `call`, quand la personne dit « Hi Iris, appelle… » (`hands_free.py`).
"""

from __future__ import annotations

import itertools
import logging
import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from functools import partial
from typing import Any

from PySide6.QtCore import QLocale, QObject, Signal

from modules.autonomous_actions.use_cases.call_talk import Errand
from modules.autonomous_actions.use_cases.carry_out import (
    after_saving,
    after_talking,
    carry_out,
    event_of,
    leaves_text_out,
    past_of,
    show,
)
from modules.autonomous_actions.use_cases.hold_call import CallEnd, CallResult
from modules.autonomous_actions.use_cases.links import call_link
from modules.autonomous_actions.use_cases.ports import (
    Desktop,
    Diary,
    Interpreter,
    Notebook,
    Reading,
    Talker,
)
from modules.autonomous_actions.use_cases.recipient import named, with_contact
from modules.autonomous_actions.use_cases.reply import reply_about
from modules.autonomous_actions.use_cases.same_text import is_same_text
from shared.action_texts import DETAIL, PARTLY_READ, not_understood_text
from shared.actions import (
    MAX_REQUEST_CHARS,
    MAX_SHORT_CHARS,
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
    is_call,
    is_correctable,
    is_led_by_iris,
    missing_fields,
)
from shared.agenda import Saved
from shared.app_settings import SettingsStore
from shared.ask_ai import PROBLEM_MESSAGES, AiError, AiProblem
from shared.clean_text import clean_line, several_lines
from shared.contact_accounts import ContactAccountControls
from shared.i18n import tr, translator
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher.actions_controls import (
    HandsFreeControls,
    TalkNeed,
    VoiceControls,
    VoiceState,
)
from shared.module_status import ModuleStatus
from shared.phone_number import tidy_phone

logger = logging.getLogger(__name__)

_ENABLED_SETTING = "autonomous_actions_enabled"
_CONSENT = ConsentFeature.CLOUD_ACTIONS
# Fiches terminées qui restent affichées : la page en construit chaque ligne. L'historique, lui, en
# garde davantage.
MAX_DONE = 10
# Dit en français, à traduire avec `tr()`.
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
        accounts: ContactAccountControls | None = None,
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
            accounts: Comptes d'où viennent les contacts, `None` sans eux.
            country: Pays des numéros écrits sans indicatif, en deux lettres (celui du système par
                défaut).
            now: Moment présent.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._consents, self._notebook = consents, notebook
        self._desktop, self._diary = desktop, diary
        self._create_interpreter = create_interpreter
        self._settings, self._voice, self._accounts = settings, voice, accounts
        # Liée après coup par `attach_hands_free` : l'écoute a besoin du module, déjà construit.
        self._hands_free: HandsFreeControls | None = None
        # Liée après coup aussi, par `attach_talker`.
        self._talker: Talker | None = None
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
        self._sent: tuple[Step, ...] = ()
        # Fiches que la dernière réponse a changées, retirées ou ajoutées.
        self._answered_ids: frozenset[int] = frozenset()
        # Fiches retirées, qui peuvent revenir : l'IA se trompe parfois, un doigt aussi.
        self._dropped: dict[int, Step] = {}
        # Celles d'avant la demande en cours, et celles que la dernière réponse a retirées.
        self._dropped_before: frozenset[int] = frozenset()
        self._dropped_by_answer: frozenset[int] = frozenset()
        self._is_thinking = self._is_not_understood = self._is_partly_read = False
        self._is_all_noted = True
        self._problem: AiProblem | None = None
        self._answered.connect(self._on_answered)

    # ─── Marche, arrêt et réglages ────────────────────────────────────────────

    def stop(self) -> None:
        """N'attend plus rien et ferme le micro, une fois l'appel raccroché. Avant de fermer Iris.

        Le réglage ne change pas.
        """
        self._pause()
        if self._talker is not None:
            self._talker.stop()

    def _pause(self) -> None:
        """Sans attendre : raccrocher prend plusieurs secondes, et figerait la fenêtre."""
        self._forget_request()
        if self._talker is not None:
            self._talker.hang_up()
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
            self._pause()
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
            if self._talker is not None:
                # Sans l'IA, Iris ne ferait que s'excuser auprès de quelqu'un.
                self._talker.hang_up()
        self.changed.emit()

    @property
    def voice(self) -> VoiceControls | None:
        """Demande à la voix, `None` si elle n'existe pas ici."""
        return self._voice

    @property
    def accounts(self) -> ContactAccountControls | None:
        """Comptes d'où viennent les contacts, `None` sans eux."""
        return self._accounts

    @property
    def hands_free(self) -> HandsFreeControls | None:
        """« Hi Iris, appelle… », `None` si cette écoute n'existe pas ici."""
        return self._hands_free

    def attach_hands_free(self, hands_free: HandsFreeControls) -> None:
        """Lie l'écoute « Hi Iris », qui ne peut naître qu'après le module.

        Args:
            hands_free: L'écoute que l'écran des réglages montrera.
        """
        self._hands_free = hands_free

    @property
    def can_talk(self) -> bool:
        """Iris sait parler à la place de la personne dans un appel, sur ce système."""
        return self._talker is not None

    @property
    def is_talking(self) -> bool:
        """Iris est au téléphone à la place de la personne."""
        return self._talker is not None and self._talker.is_busy

    def attach_talker(self, talker: Talker) -> None:
        """Lie ce qui parle dans un appel.

        Args:
            talker: Un `AiCall`.
        """
        self._talker = talker

    # ─── Demander ─────────────────────────────────────────────────────────────

    def ask(self, text: str) -> None:
        """Comprend une demande écrite, avec l'IA, et prépare les fiches.

        Un seul envoi par demande, même en cas d'échec : le quota de l'IA est partagé par tous.
        """
        # Un peu plus que ce qui part : un numéro coupé là passerait pour entier.
        request = several_lines(text, MAX_REQUEST_CHARS + MAX_SHORT_CHARS)
        if not request or not self._enabled or not self.ai_consent_granted:
            return
        self._forget_request()
        voice, self._dropped_before = self._voice, frozenset(self._dropped)
        if voice is not None and voice.state in (VoiceState.LISTENING, VoiceState.WRITING):
            # Écrite micro ouvert : ce qu'il entend encore prendrait la place de cette demande.
            voice.cancel()
        self._sent = tuple(step for step in self._steps.values() if is_correctable(step))
        self._request, self._is_thinking = request[:MAX_REQUEST_CHARS], True
        self._problem, self._is_not_understood, self._is_partly_read = None, False, False
        self._is_all_noted = False
        actions = tuple(step.action for step in self._sent)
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
        """Dernière demande envoyée. Vide au départ, si elle a été arrêtée, ou sans ses fiches."""
        is_about_itself = (
            self._is_thinking
            or self._problem is not None
            or self._is_not_understood
            or self._is_partly_read
        )
        has_cards = not self._answered_ids.isdisjoint((*self._steps, *self._dropped))
        return self._request if is_about_itself or has_cards else ""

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

    @property
    def is_all_noted(self) -> bool:
        """Tout ce que la personne a demandé est dans ses fiches. Sinon, rien n'est « prêt »."""
        return self._is_all_noted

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
        self._is_thinking, reply = False, ""
        if answer is None or not self.ai_consent_granted:
            # L'accord peut aussi être retiré sans passer par ce module.
            self._request = ""
        elif isinstance(answer, Reading):
            reply = self._take(answer)
        else:
            self._problem = answer
            reply = tr(PROBLEM_MESSAGES[answer])
        self.changed.emit()
        if reply:
            self.replied.emit(reply)

    def _take(self, reading: Reading) -> str:
        """Corrige, retire et ajoute les fiches que la demande concerne. Les autres ne bougent pas.

        Returns:
            Ce qu'Iris en dit, vide si la personne s'en est chargée elle-même entre-temps.
        """
        pairs = [
            (sent, _without_retyping(sent, action))
            for sent, action in zip(self._sent, reading.drafts, strict=True)
        ]
        asked = [(sent, action) for sent, action in pairs if action != sent.action]
        self._is_not_understood = not (asked or reading.added)
        self._is_all_noted = not (self._is_not_understood or reading.is_partial)
        # Rien n'en est sorti : la demande reste à renvoyer, il n'y a pas de fiche à relire.
        self._is_partly_read = reading.is_partial and not self._is_not_understood
        self._steps = {id_: replace(step, is_corrected=False) for id_, step in self._steps.items()}
        # La personne a donné un numéro que l'IA a perdu : celui du carnet serait un autre.
        contacts = () if reading.is_address_lost else self._notebook.contacts
        touched: dict[int, Step] = {}
        dropped: dict[int, Step] = {}
        for sent, action in asked:
            step = self._steps.get(sent.id)
            if step is None or (step.action, step.status) != (sent.action, sent.status):
                # Changée, terminée ou retirée pendant que l'IA réfléchissait.
                continue
            if action is None:
                dropped[step.id] = self._steps.pop(step.id)
                continue
            corrected = self._corrected(step, action, contacts)
            if _is_another(step, corrected):
                dropped[step.id] = self._steps.pop(step.id)
                corrected = replace(corrected, id=next(self._ids), is_corrected=False)
            touched[corrected.id] = corrected
        for action in reading.added:
            # Une fiche vide de la même sorte attendait : elle resterait à côté, pour rien.
            empty = (
                id_
                for id_, step in self._steps.items()
                if id_ not in touched and _is_empty_for(step, action)
            )
            id_ = next(empty, None) or next(self._ids)
            step = Step(id_, self._completed(action, contacts))
            touched[step.id] = step
        self._steps |= touched
        if touched or dropped:
            # « Non, remets-la » ne donne rien, ou l'IA est en panne : la fiche peut encore revenir.
            older, kept = self._dropped_before, self._dropped.items()
            self._dropped = {id_: step for id_, step in kept if id_ not in older} | dropped
            self._dropped_by_answer = frozenset(dropped)
        self._answered_ids = frozenset((*touched, *dropped))
        if self._is_partly_read:
            return tr(PARTLY_READ)
        if self._is_not_understood:
            return not_understood_text(self.steps)
        return reply_about(self.steps, touched, dropped.values(), self._now())

    def _corrected(self, step: Step, action: Action, contacts: tuple[Contact, ...]) -> Step:
        """La fiche, changée par une demande : à confirmer, sauf si sa page ouverte sert encore."""
        is_opened = step.status is StepStatus.OPENED
        if is_opened and _is_page_still_right(step.action, action, self._now()):
            return replace(step, action=action, is_corrected=True)
        return Step(step.id, self._completed(action, contacts, step.action), is_corrected=True)

    def _completed(
        self, action: Action, contacts: tuple[Contact, ...], before: Action | None = None
    ) -> Action:
        """Une fiche remplie par l'IA, avec ce que seul ce PC connaît.

        Le numéro qu'elle avait déjà reste tel que la personne l'a laissé, même effacé.
        """
        if not isinstance(action, Message):
            return action
        known = before if isinstance(before, Message) else Message()
        if action.phone != known.phone:
            action = replace(action, phone=tidy_phone(action.phone, self._country))
        is_same_person = is_same_text(action.recipient, known.recipient)
        return action if is_same_person else with_contact(action, contacts)

    # ─── Les fiches ───────────────────────────────────────────────────────────

    @property
    def steps(self) -> tuple[Step, ...]:
        """Actions en cours et terminées depuis l'ouverture d'Iris, dans l'ordre des demandes."""
        return tuple(self._steps.values())

    def add(self, action: Action) -> int:
        """Ajoute une fiche à remplir soi-même, sans IA, et rend son numéro."""
        self._forget_request()
        self._dropped = {}
        # Elle s'en charge elle-même : ce qu'Iris disait de sa demande ne vaut plus.
        self._is_not_understood, self._is_partly_read, self._is_all_noted = False, False, True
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
            changed = replace(step, action=as_agreed(step.action, action), is_corrected=False)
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
        # Ranger ce qui est fini n'empêche pas de reprendre la fiche retirée juste avant.
        if step.status not in (StepStatus.WORKING, StepStatus.DONE):
            # Celle que la demande a remplacée reste : sa table est peut-être déjà réservée.
            kept, by_answer = self._dropped.items(), self._dropped_by_answer
            self._dropped = {id_: one for id_, one in kept if id_ in by_answer} | {step_id: step}
        self.changed.emit()

    @property
    def dropped(self) -> tuple[Step, ...]:
        """Fiches que la dernière demande a retirées, et la dernière retirée d'un clic."""
        return tuple(self._dropped.values())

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
        # Une réservation par téléphone n'appelle pas encore : elle montre d'abord quoi dire.
        if is_call(step.action) and self.call_need(step.action) is not None:
            return False
        # Avant d'agir : ouvrir un lien peut laisser passer le clic suivant.
        step = replace(step, status=StepStatus.WORKING, problem=None, is_corrected=False)
        self._put(step)
        if isinstance(step.action, NewEvent):
            self._save(step, StepStatus.DRAFT)
        elif self._talker is not None and is_led_by_iris(step.action):
            self._talk(step, step.action, self._talker)
        else:
            name = self._notebook.booking_name
            self._settle(carry_out(step, name, self._desktop, self._diary))
        self.changed.emit()
        return True

    def call_need(self, action: Action) -> TalkNeed | None:
        """Ce qui empêche cet appel. `None` : rien, ou ce n'est pas un appel."""
        if self._talker is None or getattr(action, "way", None) is not Way.PHONE:
            return None
        if self._talker.is_busy:
            return TalkNeed.BUSY
        if not is_led_by_iris(action):
            return None
        if not self.booking_name.strip():
            return TalkNeed.NAME
        if not self.ai_consent_granted:
            return TalkNeed.CONSENT
        return self._talker.need_in(action.language)

    def _talk(self, step: Step, message: Message, talker: Talker) -> None:
        """Iris appelle et parle. La fiche attend la fin de l'appel."""
        link = call_link(message.phone)
        if link is None:
            self._settle(after_talking(step, CallResult(CallEnd.NOT_CALLED)))
            return
        errand = Errand(message.to_say, self.booking_name, message.recipient, message.language)
        dial = partial(self._desktop.open, link.address)
        talker.start(errand, dial, partial(self._on_talked, step))

    def _on_talked(self, step: Step, result: CallResult) -> None:
        self._settle(after_talking(step, result))
        self.changed.emit()

    def call(self, contact: Contact) -> bool:
        """Demande l'appel tout de suite, sans fiche. Seulement si la personne vient de le dire.

        Args:
            contact: Un contact du carnet. Personne d'autre n'est appelé ainsi.

        Returns:
            Faux si rien n'est parti.
        """
        link = call_link(contact.phone)
        if (
            link is None
            or not self._enabled
            or self.is_talking
            or contact not in self._notebook.contacts
        ):
            return False
        if not self._desktop.open(link.address):
            return False
        logger.info("Appel demandé à la voix.")
        return True

    def note_call(self, contact: Contact) -> None:
        """Garde dans l'historique un appel que `call` a demandé, une fois qu'il est parti."""
        message = Message(contact.name, way=Way.PHONE, phone=contact.phone)
        self._notebook.add_to_history(past_of(message, self._now()))
        self.changed.emit()

    def open_again(self, step_id: int) -> None:
        """Rouvre la page ou l'appli d'une action déjà confirmée, ou recopie son texte."""
        step = self._steps.get(step_id)
        if step is None or not self._enabled:
            return
        if step.status not in (StepStatus.OPENED, StepStatus.DONE):
            return
        if self.is_talking and getattr(step.action, "way", None) is Way.PHONE:
            return
        shown = show(step, self._notebook.booking_name, self._desktop)
        # Ouvrir peut laisser passer un autre clic, qui a retiré ou terminé la fiche.
        if self._steps.get(step_id) == step:
            self._put(shown)
        self.changed.emit()

    def finish(self, step_id: int) -> None:
        """La personne dit que c'est réservé, ou envoyé. Une réservation va alors dans l'agenda."""
        step = self._steps.get(step_id)
        if step is None or not self._enabled or step.status is not StepStatus.OPENED:
            return
        step = replace(step, problem=None, is_corrected=False)
        if isinstance(step.action, Booking):
            step = replace(step, status=StepStatus.WORKING)
            self._put(step)
            self._save(step, StepStatus.OPENED)
        else:
            self._settle(replace(step, status=StepStatus.DONE))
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
        if step.status is not StepStatus.DONE:
            return
        self._notebook.add_to_history(past_of(step.action, self._now()))
        others = [one for one in self._steps.values() if one.id != step.id]
        done = [one.id for one in others if one.status is StepStatus.DONE]
        # La plus ancienne s'en va, jamais celle que la personne vient de finir.
        for old in done[: 1 - MAX_DONE]:
            del self._steps[old]
        if self._enabled and self._is_all_noted and len(done) == len(others):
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
        is_kept = self._notebook.set_booking_name(clean_line(name, MAX_SHORT_CHARS))
        self.changed.emit()
        return is_kept

    @property
    def contacts(self) -> tuple[Contact, ...]:
        """Personnes à qui écrire, par ordre alphabétique."""
        return self._notebook.contacts

    def keep_contact(self, contact: Contact, old_name: str = "") -> bool:
        """Ajoute un contact, ou remplace celui du même nom (voir `ActionsControls`)."""
        name = clean_line(contact.name, MAX_SHORT_CHARS)
        if not name:
            return False
        # Jamais coupée : une adresse plus courte serait celle de quelqu'un d'autre.
        email = clean_line(contact.email, len(contact.email))
        tidy = Contact(name, tidy_phone(contact.phone, self._country), email)
        is_kept = self._notebook.keep_contact(tidy, old_name)
        self.changed.emit()
        return is_kept

    def forget_contact(self, name: str) -> bool:
        """Retire un contact. Rend faux s'il est toujours là."""
        is_gone = self._notebook.forget_contact(name)
        self.changed.emit()
        return is_gone

    def contacts_named(self, name: str) -> tuple[Contact, ...]:
        """Les contacts que ce nom, ou ce prénom seul, peut désigner. Aucun n'est choisi."""
        return named(name, self._notebook.contacts)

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


def _is_empty_for(step: Step, action: Action) -> bool:
    """La personne a ouvert cette fiche, sans rien y écrire, pour la même sorte de chose."""
    empty: Action
    if isinstance(action, Booking):
        empty = Booking(action.kind)
    elif isinstance(action, Message):
        empty = Message(way=Way.PHONE) if is_call(action) else Message()
    else:
        empty = type(action)()
    return step.status is StepStatus.DRAFT and step.action == empty


def _is_another(before: Step, after: Step) -> bool:
    """La demande en a fait une autre fiche : celle d'avant est retirée, et peut revenir.

    Une réservation dont la page ouverte ne va plus est peut-être déjà faite. Et un message qui part
    à quelqu'un d'autre était peut-être un message de plus : « préviens aussi Julie ».
    """
    if before.status is StepStatus.OPENED:
        return after.status is StepStatus.DRAFT
    if not (isinstance(before.action, Message) and isinstance(after.action, Message)):
        return False
    # « Thomas », puis « Thomas Martin » : la même personne. Pas « Marie » et « Anne-Marie ».
    one, other = before.action.recipient.split(), after.action.recipient.split()
    return not all(map(is_same_text, one, other))


def _without_retyping(sent: Step, answer: Action | None) -> Action | None:
    """D'une fiche déjà ouverte, une majuscule, un accent ou une espace en moins ne change rien.

    L'IA la recopie parfois à peu près : il faudrait la confirmer, et l'envoyer, une deuxième fois.
    """
    if sent.status is not StepStatus.OPENED or answer is None:
        return answer
    same: dict[str, Any] = {}
    for name, text in vars(sent.action).items():
        copied = getattr(answer, name, None)
        # « Plutôt par SMS » : une voie qu'Iris ne connaît pas revient vide, et non en texte.
        if isinstance(text, str) and isinstance(copied, str) and is_same_text(text, copied):
            same[name] = text
    return replace(answer, **same)


def _is_page_still_right(opened: Action, corrected: Action, now: datetime) -> bool:
    """La page ouverte sert encore : autre heure, ou un détail choisi sur cette page."""
    if not (isinstance(opened, Booking) and isinstance(corrected, Booking)):
        return False
    if missing_fields(corrected, now):
        # Un jour que l'IA a mal écrit : la fiche le redemande.
        return False
    is_film = opened.kind is BookingKind.CINEMA and opened.way is Way.ONLINE
    if opened.way is Way.EMAIL or (is_film and opened.day != corrected.day):
        # L'e-mail dit toujours l'ancienne demande, la page les séances de l'autre jour.
        return False
    is_same_demand = as_agreed(opened, corrected) == corrected
    # Une autre durée se choisit aussi sur la page.
    one, other = (booking.what.partition(DETAIL)[0] for booking in (opened, corrected))
    is_same_goal = one in ("", other) and opened.place in ("", corrected.place)
    return is_same_demand and is_same_goal
