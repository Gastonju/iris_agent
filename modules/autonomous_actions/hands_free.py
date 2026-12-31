"""« Hi Iris, appelle Martial » : l'appel part, sans clic. Éteint tant que personne ne l'allume.

Trois règles, à garder ensemble : seul un contact du carnet est appelé ; au moindre doute sur le
nom, Iris propose et n'appelle pas ; une carte dit qui va être appelé, et l'appel s'arrête d'un mot
ou d'un clic jusqu'à ce qu'il parte vraiment.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial
from typing import Any, Protocol

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication

from modules.autonomous_actions.autonomous_actions import AutonomousActions
from modules.autonomous_actions.use_cases.recipient import MAX_CHOICES, closest, named, to_call
from modules.autonomous_actions.use_cases.spoken_call import (
    after_wake_word,
    is_no,
    is_yes,
    name_in_answer,
    who_to_call,
)
from modules.autonomous_actions.wake_word import WakeWord
from shared.actions import Contact
from shared.contact_accounts import ContactAccountStatus
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher.actions_controls import VoiceState, WakeState
from shared.module_status import ModuleStatus
from shared.page_corner.corner_card import CardAction, CardContent, CardSection, CornerCard
from shared.screen_area import ScreenBox

_CONSENT = ConsentFeature.HANDS_FREE_MICROPHONE
# De quoi lire le nom et dire « stop », sans faire attendre.
BEFORE_CALL_MS = 3_000
# Quelqu'un parle encore : il dit peut-être « stop ». Pas plus, une télévision ne se tait jamais.
_HEAR_AGAIN_MS = 100
_MAX_HEARING_MS = 3_000
_READING_MS = 10_000
_CHOOSING_MS = 20_000

# Textes sources en français. La carte les traduit et remplace `{topic}`.
_CLOSE = "Fermer"
_STOP = "Annuler"
LISTENING = ("Je t'écoute", "Dis par exemple : « Appelle Martial ».")
NOT_A_CALL = ("Je n'ai pas compris", "Dis par exemple : « Hi Iris, appelle Martial ».")
CALLING = ("J'appelle {topic}", "Dis « stop » ou clique sur « Annuler » pour arrêter.")
IS_IT = ("Appeler {topic} ?", "Je ne suis pas certain du nom. Dis « oui », ou clique.")
WHICH_ONE = (
    "Qui veux-tu appeler ?",
    "Dis son nom ou clique. Ce sont les plus proches dans tes contacts.",
)
TOO_MANY = (
    "Qui veux-tu appeler ?",
    "{topic} contacts portent ce nom, en voici trois. Dis le nom entier, ou clique.",
)
NOT_FOUND = ("« {topic} » n'est pas dans tes contacts", "Ajoute son numéro, puis redemande-moi.")
NOT_CONNECTED = (
    "« {topic} » n'est pas dans tes contacts",
    "Connecte ton compte Google ou iCloud dans les réglages d'Iris, ou ajoute son numéro.",
)
NO_NUMBER = (
    "« {topic} » n'a pas de numéro",
    "Ajoute-le à ce contact, puis redemande-moi.",
)
TO_FINISH = (
    "À toi de lancer l'appel",
    "Ton appli d'appels est ouverte. Appuie sur « Appeler », ou compose le numéro.",
)
NO_APP = (
    "L'appel n'est pas parti",
    "Aucune appli de ce PC ne peut appeler. Relie d'abord ton téléphone à ton PC.",
)
CARD_TEXTS = (
    *(*LISTENING, *NOT_A_CALL, *CALLING, *IS_IT, *WHICH_ONE, *TOO_MANY),
    *(*NOT_FOUND, *NOT_CONNECTED, *NO_NUMBER, *TO_FINISH, *NO_APP, _CLOSE, _STOP),
)
# Au-delà, deux numéros côte à côte ne se liraient plus en entier sur leur bouton.
_MAX_NAMESAKE_CHARS = 20


class PhoneApp(Protocol):
    """L'appli d'appels, quand Iris y lance l'appel elle-même. Un `PhoneLink`."""

    @property
    def finished(self) -> Any:
        """Signal Qt : vrai si l'appel est parti, faux si la personne doit appuyer."""
        ...

    @property
    def has_called(self) -> bool:
        """Le dernier appel est parti, ou l'est peut-être. Même si Iris y a renoncé."""
        ...

    def stop(self) -> None:
        """N'appellera plus. Un appel déjà parti continue."""
        ...


class HandsFree(QObject):
    """Voir `HandsFreeControls`. Tout sur le fil Qt."""

    changed = Signal()

    def __init__(
        self,
        actions: AutonomousActions,
        wake: WakeWord,
        consents: ConsentManager,
        *,
        phone: PhoneApp | None = None,
        parent: QObject | None = None,
    ) -> None:
        """Prépare l'écoute, sans ouvrir le micro.

        Args:
            actions: Le module, qui connaît les contacts et lance l'appel.
            wake: L'écoute de « Hi Iris ».
            consents: Accord de la personne pour garder le micro ouvert.
            phone: L'appli où Iris lance l'appel. Sans elle, c'est la personne qui valide.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._actions, self._wake, self._consents = actions, wake, consents
        self._phone = phone
        # Construite au premier besoin : la plupart des gens n'allument jamais cette écoute.
        self._card: CornerCard | None = None
        self._is_awaiting = False
        self._choices: tuple[Contact, ...] = ()
        # Qui va être appelé, jusqu'à ce que l'appel parte. `_is_calling` : l'appli s'ouvre.
        self._next: Contact | None = None
        self._is_calling = False
        self._heard_for_ms = 0
        self._before_call = _timer(self, self._call_unless_heard)
        self._until_closed = _timer(self, self._close)
        wake.said.connect(self._on_said)
        wake.changed.connect(self.changed)
        if phone is not None:
            phone.finished.connect(self._on_call_finished)
        actions.changed.connect(self._follow)
        if actions.voice is not None:
            # L'oreille vient peut-être d'être téléchargée.
            actions.voice.changed.connect(self._follow)

    # ─── Réglage ──────────────────────────────────────────────────────────────

    def start(self) -> None:
        """Ouvre le micro, si la personne l'a permis et si le module est allumé."""
        self._follow()

    def stop(self) -> None:
        """Ferme le micro et n'appellera plus. Le réglage ne change pas."""
        self._wake.stop()
        self._close()
        self._stop_phone()

    @property
    def is_on(self) -> bool:
        """Voir `HandsFreeControls.is_on`."""
        return self._consents.is_granted(_CONSENT)

    @property
    def is_direct(self) -> bool:
        """Voir `HandsFreeControls.is_direct`."""
        return self._phone is not None

    @property
    def state(self) -> WakeState:
        """Voir `HandsFreeControls.state`."""
        return self._wake.state

    def set_on(self, on: bool) -> None:
        """Voir `HandsFreeControls.set_on`."""
        self._consents.set_consent(_CONSENT, granted=on)
        self._follow()
        self.changed.emit()

    def _follow(self) -> None:
        if self._is_allowed():
            self._wake.start()
        elif self._actions.is_talking:
            # Iris parle à la place de la personne : l'appli d'appels sert à cet appel-là.
            self._wake.stop()
            self._close()
        elif self._wake.state is not WakeState.OFF:
            self.stop()
        elif self._actions.status is not ModuleStatus.RUNNING:
            # Module éteint pendant qu'un appel demandé d'un clic se prépare.
            self._stop_phone()

    def _is_allowed(self) -> bool:
        is_running = self._actions.status is ModuleStatus.RUNNING
        return self.is_on and is_running and not self._actions.is_talking

    # ─── Ce que dit la personne ───────────────────────────────────────────────

    def _on_said(self, sentence: str) -> None:
        voice = self._actions.voice
        if voice is not None and voice.state in (VoiceState.LISTENING, VoiceState.WRITING):
            # Elle dicte une demande dans la fenêtre d'Iris.
            return
        if not self._is_allowed():
            self.stop()
            return
        words = after_wake_word(sentence)
        said = sentence if words is None else words
        if (self._next is not None or self._choices) and is_no(said):
            self._close()
        elif words and who_to_call(words):
            # Une demande entière se cherche dans tout le carnet, pas dans ce qui était proposé.
            self._look_for(who_to_call(words))
        elif chosen := self._chosen(said):
            self._call_soon(chosen)
        elif words is not None or self._is_awaiting:
            self._understand(said, is_asked=self._is_awaiting)

    def _chosen(self, said: str) -> Contact | None:
        """Le contact proposé que la réponse désigne : « oui » s'il est seul, ou son nom."""
        if len(self._choices) == 1 and is_yes(said):
            return self._choices[0]
        found = to_call(name_in_answer(said), self._choices)
        return found[0] if len(found) == 1 else None

    def _understand(self, words: str, *, is_asked: bool) -> None:
        if name := who_to_call(words):
            self._look_for(name)
        elif not words:
            self._show(LISTENING, _READING_MS)
            self._is_awaiting = True
        elif is_asked:
            self._show(NOT_A_CALL, _READING_MS)

    def _look_for(self, name: str) -> None:
        contacts = self._actions.contacts
        found = to_call(name, contacts)
        if len(found) == 1:
            self._call_soon(found[0])
            return
        if not found and named(name, contacts):
            self._show(NO_NUMBER, _READING_MS, topic=name)
            return
        choices = found or closest(name, contacts)
        if not choices:
            self._show(NOT_FOUND if self._has_account() else NOT_CONNECTED, _READING_MS, topic=name)
            return
        shown = choices[:MAX_CHOICES]
        buttons = [(_label(one, choices), partial(self._call_soon, one)) for one in shown]
        if len(choices) == 1:
            self._show(IS_IT, _CHOOSING_MS, topic=choices[0].name, buttons=buttons)
        elif len(choices) > len(shown):
            self._show(TOO_MANY, _CHOOSING_MS, topic=str(len(choices)), buttons=buttons)
        else:
            self._show(WHICH_ONE, _CHOOSING_MS, buttons=buttons)
        self._choices = choices

    def _has_account(self) -> bool:
        accounts = self._actions.accounts
        known = () if accounts is None else accounts.accounts()
        return any(one.status is not ContactAccountStatus.ABSENT for one in known)

    # ─── L'appel ──────────────────────────────────────────────────────────────

    def _call_soon(self, contact: Contact) -> None:
        self._show(CALLING, None, topic=contact.name, buttons=[(_STOP, self._close)])
        # Le dernier demandé l'emporte, même sur un appel demandé d'un clic.
        self._stop_phone()
        self._next, self._heard_for_ms = contact, 0
        self._before_call.start(BEFORE_CALL_MS)

    def _call_unless_heard(self) -> None:
        if self._wake.is_hearing and self._heard_for_ms < _MAX_HEARING_MS:
            self._heard_for_ms += _HEAR_AGAIN_MS
            self._before_call.start(_HEAR_AGAIN_MS)
        elif (contact := self._next) is not None:
            self._call(contact)

    def _call(self, contact: Contact) -> None:
        if not self._is_allowed():
            self.stop()
        elif contact not in self._actions.contacts:
            # Modifié ou retiré du carnet entre-temps.
            self._look_for(contact.name)
        else:
            # La carte reste, avec « Annuler », tant que l'appli n'a pas répondu.
            self._is_calling = self._phone is not None
            is_open = self._actions.call(contact)
            if self._next is not contact:
                # Ouvrir l'appli peut laisser passer un clic sur « Annuler ».
                self._stop_phone()
            elif not is_open:
                self._show(NO_APP, _READING_MS)
            elif self._phone is None:
                self._actions.note_call(contact)
                self._show(TO_FINISH, _READING_MS)

    def _on_call_finished(self, is_called: bool) -> None:
        """Aussi pour un appel demandé d'un clic sur une fiche, sauf si c'est Iris qui y parle."""
        if self._actions.is_talking:
            return
        contact = self._next if self._is_calling else None
        self._is_calling = False
        if not is_called:
            self._show(TO_FINISH, _READING_MS)
            return
        if contact is not None:
            self._actions.note_call(contact)
        self._close()

    # ─── La carte ─────────────────────────────────────────────────────────────

    def _show(
        self,
        texts: tuple[str, str],
        for_ms: int | None,
        *,
        topic: str = "",
        buttons: Sequence[tuple[str, Callable[[], None]]] = (),
    ) -> None:
        """Remplace ce qui était en cours par cette carte, fermée au bout de `for_ms`."""
        self._forget()
        title, text = texts
        # Un bouton par ligne : un nom entier y tient, et le plus probable est mis en avant.
        sections = tuple(CardSection((CardAction(*button),)) for button in buttons)
        links = () if texts is CALLING else (CardAction(_CLOSE, self._close),)
        if self._card is None:
            self._card = CornerCard()
        self._card.show_card(CardContent(title, text, sections, links, topic), screen_box())
        if for_ms is not None:
            self._until_closed.start(for_ms)

    def _close(self) -> None:
        self._forget()
        if self._card is not None:
            self._card.hide()

    def _forget(self) -> None:
        self._before_call.stop()
        self._until_closed.stop()
        self._is_awaiting, self._choices, self._next = False, (), None
        if self._is_calling:
            self._is_calling = False
            self._stop_phone()

    def _stop_phone(self) -> None:
        if self._phone is not None:
            self._phone.stop()


def _label(contact: Contact, others: tuple[Contact, ...]) -> str:
    """Son nom, et son numéro si un autre porte le même."""
    has_namesake = sum(one.name.casefold() == contact.name.casefold() for one in others) > 1
    if not has_namesake:
        return contact.name
    is_long = len(contact.name) > _MAX_NAMESAKE_CHARS
    name = f"{contact.name[:_MAX_NAMESAKE_CHARS]}…" if is_long else contact.name
    return f"{name} · {contact.phone}"


def screen_box() -> ScreenBox:
    """L'écran principal, où se posent les cartes d'Iris."""
    screen = QGuiApplication.primaryScreen()
    area, ratio = screen.geometry(), screen.devicePixelRatio()
    return ScreenBox(
        area.left(), area.top(), round(area.width() * ratio), round(area.height() * ratio)
    )


def _timer(parent: QObject, then: Callable[[], None]) -> QTimer:
    timer = QTimer(parent)
    timer.setSingleShot(True)
    timer.timeout.connect(then)
    return timer
