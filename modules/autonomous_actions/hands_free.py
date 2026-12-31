"""« Hi Iris, appelle Martial » : l'appel part, sans clic. Éteint tant que personne ne l'allume.

Trois règles, à garder ensemble : seul un contact du carnet est appelé ; au moindre doute sur le
nom, Iris propose et n'appelle pas ; une carte dit qui va être appelé, avec le temps de l'arrêter.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication

from modules.autonomous_actions.autonomous_actions import AutonomousActions
from modules.autonomous_actions.use_cases.recipient import MAX_CHOICES, closest, to_call
from modules.autonomous_actions.use_cases.spoken_call import (
    after_wake_word,
    is_no,
    is_yes,
    who_to_call,
)
from modules.autonomous_actions.wake_word import WakeWord
from shared.actions import Contact
from shared.iris_memory.entities.consent import ConsentFeature
from shared.iris_memory.use_cases.manage_consent import ConsentManager
from shared.launcher.actions_controls import VoiceState, WakeState
from shared.module_status import ModuleStatus
from shared.page_corner.corner_card import CardAction, CardContent, CardSection, CornerCard
from shared.screen_area import ScreenBox

_CONSENT = ConsentFeature.HANDS_FREE_MICROPHONE
# De quoi lire le nom et dire « stop », sans faire attendre.
BEFORE_CALL_MS = 3_000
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
NOT_FOUND = ("« {topic} » n'est pas dans tes contacts", "Ajoute son numéro, puis redemande-moi.")
TO_FINISH = (
    "À toi de lancer l'appel",
    "Ton appli d'appels est ouverte. Appuie sur « Appeler », ou compose le numéro.",
)
NO_APP = (
    "L'appel n'est pas parti",
    "Aucune appli de ce PC ne peut appeler. Relie d'abord ton téléphone à ton PC.",
)
CARD_TEXTS = (
    *(*LISTENING, *NOT_A_CALL, *CALLING, *IS_IT, *WHICH_ONE, *NOT_FOUND, *TO_FINISH, *NO_APP),
    *(_CLOSE, _STOP),
)


class HandsFree(QObject):
    """Voir `HandsFreeControls`. Tout sur le fil Qt."""

    changed = Signal()

    def __init__(
        self,
        actions: AutonomousActions,
        wake: WakeWord,
        consents: ConsentManager,
        *,
        is_direct: bool,
        parent: QObject | None = None,
    ) -> None:
        """Prépare l'écoute, sans ouvrir le micro.

        Args:
            actions: Le module, qui connaît les contacts et lance l'appel.
            wake: L'écoute de « Hi Iris ».
            consents: Accord de la personne pour garder le micro ouvert.
            is_direct: Iris lance l'appel elle-même. Sinon, l'appli d'appels demande de valider.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._actions, self._wake, self._consents = actions, wake, consents
        self._is_direct = is_direct
        # Construite au premier besoin : la plupart des gens n'allument jamais cette écoute.
        self._card: CornerCard | None = None
        self._is_awaiting = False
        self._choices: tuple[Contact, ...] = ()
        self._next: Contact | None = None
        self._before_call = _timer(self, self._call)
        self._until_closed = _timer(self, self._close)
        wake.said.connect(self._on_said)
        wake.changed.connect(self.changed)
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

    @property
    def is_on(self) -> bool:
        """Voir `HandsFreeControls.is_on`."""
        return self._consents.is_granted(_CONSENT)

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
        if self.is_on and self._actions.status is ModuleStatus.RUNNING:
            self._wake.start()
        elif self._wake.state is not WakeState.OFF:
            self.stop()

    # ─── Ce que dit la personne ───────────────────────────────────────────────

    def _on_said(self, sentence: str) -> None:
        voice = self._actions.voice
        if voice is not None and voice.state in (VoiceState.LISTENING, VoiceState.WRITING):
            # Elle dicte une demande dans la fenêtre d'Iris.
            return
        words = after_wake_word(sentence)
        said = sentence if words is None else words
        if (self._next is not None or self._choices) and is_no(said):
            self._close()
        elif chosen := self._chosen(said):
            self._call_soon(chosen)
        elif words is not None or self._is_awaiting:
            self._understand(said, is_asked=self._is_awaiting)

    def _chosen(self, said: str) -> Contact | None:
        """Le contact proposé que la réponse désigne : « oui » s'il est seul, ou son nom."""
        if len(self._choices) == 1 and is_yes(said):
            return self._choices[0]
        found = to_call(who_to_call(said) or said.strip(" .,!?"), self._choices)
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
        choices = found[:MAX_CHOICES] or closest(name, contacts)
        if not choices:
            self._show(NOT_FOUND, _READING_MS, topic=name)
            return
        buttons = [(_label(one, choices), partial(self._call_soon, one)) for one in choices]
        if len(choices) == 1:
            self._show(IS_IT, _CHOOSING_MS, topic=choices[0].name, buttons=buttons)
        else:
            self._show(WHICH_ONE, _CHOOSING_MS, buttons=buttons)
        self._choices = choices

    # ─── L'appel ──────────────────────────────────────────────────────────────

    def _call_soon(self, contact: Contact) -> None:
        self._show(CALLING, None, topic=contact.name, buttons=[(_STOP, self._close)])
        self._next = contact
        self._before_call.start(BEFORE_CALL_MS)

    def _call(self) -> None:
        contact = self._next
        self._close()
        if contact is None:
            return
        if not self._actions.call(contact):
            self._show(NO_APP, _READING_MS)
        elif not self._is_direct:
            self._show(TO_FINISH, _READING_MS)

    def on_call_finished(self, is_called: bool) -> None:
        """L'appli d'appels a répondu. Faux : le bouton « Appeler » n'a pas pu être pressé."""
        if not is_called:
            self._show(TO_FINISH, _READING_MS)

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
        self._card.show_card(CardContent(title, text, sections, links, topic), _screen())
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


def _label(contact: Contact, others: tuple[Contact, ...]) -> str:
    """Son nom, et son numéro si un autre porte le même."""
    has_namesake = sum(one.name.casefold() == contact.name.casefold() for one in others) > 1
    return f"{contact.name} · {contact.phone}" if has_namesake else contact.name


def _screen() -> ScreenBox:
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
