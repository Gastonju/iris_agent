"""Iris téléphone à la place de la personne : se préparer, appeler, parler, raccrocher.

Trois règles, à garder ensemble : l'appel ne part qu'une fois l'oreille, la voix et le micro prêts ;
une carte montre ce qui se dit, et un clic rend la parole à la personne ou raccroche ; le vrai micro
revient à la fin, quoi qu'il arrive. Un appel que la personne mène déjà n'est jamais touché.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from contextlib import suppress
from functools import partial
from threading import Event, Thread
from typing import Protocol

from PySide6.QtCore import QObject, QTimer, Signal

from modules.autonomous_actions.hands_free import PhoneApp, screen_box
from modules.autonomous_actions.use_cases.call_talk import Errand, Reply, Turn
from modules.autonomous_actions.use_cases.hold_call import (
    PROBLEMS,
    CallEnd,
    CallLine,
    CallResult,
    CallTools,
    hold_call,
)
from shared.action_texts import CALL_PROBLEMS
from shared.clean_text import one_line
from shared.i18n import tr, translator
from shared.launcher.actions_controls import TalkNeed
from shared.page_corner.corner_card import CardAction, CardContent, CardSection, CornerCard
from shared.voice.ear import Ear
from shared.voice.live_voice import LiveVoice
from shared.voice.spoken_text import spoken
from shared.voice.voice import Voice

logger = logging.getLogger(__name__)

_NAME = "ai-call"
# L'appli d'appels répond toujours avant, sauf si un autre appel l'a arrêtée.
_DIAL_TIMEOUT_S = 60.0
# Windows met un instant à dire partout que le vrai micro est de retour.
_MICROPHONE_BACK_MS = 1_000
# Un micro rebranché, ou Windows encore occupé juste après son démarrage.
_TRY_AGAIN_MS = 10_000
# Un casque branché ou retiré pendant l'appel : Windows passe à un autre micro, ouvert.
_MUTE_AGAIN_MS = 1_000
_READING_MS = 20_000
# Le temps que son « au revoir » arrive au bout de la ligne.
_GOODBYE_S = 1.5
# La personne parle déjà, ou doit prendre la suite : l'appel reste ouvert.
_LEFT_TO_THE_PERSON = (CallEnd.TAKEN_OVER, CallEnd.BROKEN, CallEnd.NOTHING_HEARD)
_SHOWN_TURNS = 3
_SHOWN_CHARS, _SHOWN_NAME_CHARS = 160, 24

# Textes sources en français. La carte les traduit et remplace `{topic}`.
_CLOSE, _CANCEL = "Fermer", "Annuler"
_TAKE_OVER, _HANG_UP = "Reprendre la main", "Raccrocher"
PREPARING = (
    "Iris se prépare à appeler {topic}",
    "Encore quelques secondes. Pendant l'appel, ton micro est coupé : c'est Iris qu'on entend.",
)
RINGING = (
    "Iris appelle {topic}",
    "Ça sonne. Dès que quelqu'un répond, Iris dit pour qui elle appelle, et que c'est une IA.",
)
TALKING = "Iris parle à {topic}"
YOUR_TURN = (
    "À toi de parler à {topic}",
    "Ton micro est de retour, Iris se tait. Pour finir, raccroche dans « Mobile connecté » ou sur "
    "ton téléphone.",
)
DONE = "Appel à {topic} terminé"
DONE_WITHOUT_RESULT = "C'est fait."
NOT_DONE = "Appel à {topic}"
STILL_ON = (
    "Raccroche toi-même",
    "Iris n'a pas réussi à raccrocher. Fais-le dans « Mobile connecté » ou sur ton téléphone.",
)
MICROPHONE_LEFT = (
    "Vérifie ton micro",
    "Iris n'a pas pu remettre ton micro après un appel : on ne t'entend peut-être plus. Rebranche-"
    "le, ou réactive-le dans Windows : Paramètres, Système, Son, Entrée.",
)
SOMEONE = "cette personne"
# Devant ce que dit l'autre, quand la fiche n'a pas de nom.
_OTHER = "L'autre"
_SAID = "{who} : {words}"
CARD_TEXTS = (
    *(*PREPARING, *RINGING, TALKING, *YOUR_TURN, DONE, DONE_WITHOUT_RESULT, NOT_DONE, *STILL_ON),
    *(*MICROPHONE_LEFT, SOMEONE, _OTHER, _SAID, _CLOSE, _CANCEL, _TAKE_OVER, _HANG_UP),
)


# La prochaine réplique d'Iris, d'après ce qui s'est dit. Lève `AiError`.
Think = Callable[[Sequence[Turn]], Reply]


class OpenLine(CallLine, Protocol):
    """Le son d'un appel, à fermer à la fin."""

    def close(self) -> None:
        """N'écoute plus."""
        ...


class CallDevices(Protocol):
    """Le son de ce PC pendant un appel. Tout peut lever `OSError`, sauf `need`."""

    @property
    def need(self) -> TalkNeed | None:
        """Ce qui empêche Iris de se faire entendre dans un appel. Sur le fil Qt."""
        ...

    def mute_microphone(self) -> None:
        """Coupe le micro de la personne : seule Iris parle dans l'appel."""
        ...

    def give_microphone_back(self) -> bool:
        """Remet le micro de la personne. Sans effet s'il n'a pas été coupé. Ne lève rien.

        Returns:
            Faux s'il faut réessayer plus tard.
        """
        ...

    def is_left_muted(self) -> bool:
        """Le micro dont Windows se sert est encore coupé par Iris. Ne lève rien.

        Un casque débranché pendant l'appel reste à remettre, sans gêner la personne.
        """
        ...

    def is_on_call(self) -> bool:
        """Un appel est déjà en cours, qui n'est pas celui d'Iris. Bloquant."""
        ...

    def open_line(self, stopped: Event) -> OpenLine:
        """Ouvre le son du téléphone : y parler, et entendre l'autre.

        Args:
            stopped: Levé pour qu'Iris se taise.
        """
        ...

    def hang_up(self) -> bool:
        """Raccroche. Bloquant. Faux si l'appel semble durer encore. Ne lève rien."""
        ...


class _Call:
    """Un appel, du clic au dernier mot."""

    def __init__(
        self,
        errand: Errand,
        language: str,
        voice: LiveVoice,
        dial: Callable[[], bool],
        on_ended: Callable[[CallResult], None],
    ) -> None:
        self.errand, self.language, self.voice = errand, language, voice
        self.dial, self.on_ended = dial, on_ended
        # Iris se tait tout de suite.
        self.stopped = Event()
        # L'appli d'appels a répondu, ou il n'y a plus rien à en attendre.
        self.answered = Event()
        # `is_dialed` : l'appli a reçu le numéro. `is_placed` : elle a appelé.
        self.is_dialed = self.is_placed = self.is_taken = False
        # Pourquoi personne n'a été appelé, si l'appli ne dit jamais que l'appel est parti.
        self.not_placed = CallEnd.NOT_READY
        self.line: OpenLine | None = None
        # Le clic sur « Raccrocher » n'attend ni la voix ni l'IA.
        self.hanging_up: Thread | None = None
        # Iris n'a pas pu raccrocher un appel qui dure peut-être.
        self.is_still_on = False
        self.turns: list[Turn] = []


class AiCall(QObject):
    """Un appel à la fois. Tout sur le fil Qt, sauf ce que dit `_work`."""

    # Du fil de l'appel au fil Qt : l'appel, puis ce qu'il en est.
    _ready = Signal(object)
    _turned = Signal(object, object)
    _hung_up = Signal(object)
    _finished = Signal(object, object)

    def __init__(
        self,
        devices: CallDevices,
        phone: PhoneApp,
        ear: Ear,
        create_think: Callable[[Errand, str], Think],
        *,
        voice: Voice | None = None,
        create_voice: Callable[[str], LiveVoice] = LiveVoice,
        parent: QObject | None = None,
    ) -> None:
        """N'ouvre ni ne charge rien. Rend le micro si Iris s'est arrêtée au milieu d'un appel.

        Args:
            devices: Le son de ce PC.
            phone: L'appli où l'appel part.
            ear: Oreille d'Iris, partagée avec les autres écoutes.
            create_think: Prépare l'IA pour un but et une langue.
            voice: Dit quelles langues sont installées.
            create_voice: Prépare la voix d'Iris dans une langue.
            parent: Parent Qt, le cas échéant.
        """
        super().__init__(parent)
        self._devices, self._phone, self._ear = devices, phone, ear
        self._create_think, self._create_voice = create_think, create_voice
        self._voice = voice or Voice()
        self._call: _Call | None = None
        self._card: CornerCard | None = None
        self._until_closed = QTimer(self)
        self._until_closed.setSingleShot(True)
        self._until_closed.setInterval(_READING_MS)
        self._until_closed.timeout.connect(self._close_card)
        self._until_given_back = QTimer(self)
        self._until_given_back.setSingleShot(True)
        self._until_given_back.setInterval(_TRY_AGAIN_MS)
        self._until_given_back.timeout.connect(self._give_back_again)
        self._is_told = False
        self._until_muted_again = QTimer(self)
        self._until_muted_again.setInterval(_MUTE_AGAIN_MS)
        self._until_muted_again.timeout.connect(self._mute_again)
        phone.finished.connect(self._on_phone)
        self._ready.connect(self._on_ready)
        self._turned.connect(self._on_turned)
        self._hung_up.connect(self._on_hung_up)
        self._finished.connect(self._on_finished)
        self._give_back()

    @property
    def is_busy(self) -> bool:
        """Un appel se prépare, dure, ou se termine."""
        return self._call is not None

    def need_in(self, language: str) -> TalkNeed | None:
        """Ce qui manque à ce PC pour qu'Iris parle dans un appel.

        Args:
            language: Langue de l'appel. Vide : celle d'Iris.
        """
        if (need := self._devices.need) is not None:
            return need
        if not self._ear.is_installed:
            return TalkNeed.EAR
        return None if self._voice.speaks(language or translator.language) else TalkNeed.VOICE

    def start(
        self, errand: Errand, dial: Callable[[], bool], on_ended: Callable[[CallResult], None]
    ) -> None:
        """Prépare Iris, puis appelle. À n'appeler que sur un clic de la personne.

        Args:
            errand: Pourquoi Iris appelle.
            dial: Lance l'appel. Rend faux si aucune appli ne s'ouvre.
            on_ended: Reçoit une fois, sur le fil Qt, ce que l'appel a donné.
        """
        language = errand.language or translator.language
        voice = self._create_voice(language)
        self._call = call = _Call(errand, language, voice, dial, on_ended)
        self._ear.awake_for.add(_NAME)
        self._show(PREPARING, (_CANCEL, self.hang_up))
        Thread(target=self._work, args=(call,), name=_NAME, daemon=True).start()

    def take_over(self) -> None:
        """La personne parle elle-même : son micro revient, et l'appel continue."""
        call = self._call
        if call is None or call.stopped.is_set():
            return
        call.is_taken = True
        call.stopped.set()
        if call.line is not None:
            # Sans attendre l'IA : ce qui se dit maintenant ne regarde plus Iris.
            call.line.close()
        self._give_back()
        if self._devices.is_left_muted():
            self._tell_left_muted()
        else:
            self._show(YOUR_TURN, (_CLOSE, self._close_card), is_kept=False)

    def hang_up(self) -> None:
        """Arrête tout : Iris se tait, et l'appel se termine s'il est parti."""
        call = self._call
        if call is None or call.stopped.is_set():
            return
        self._phone.stop()
        if call.is_dialed:
            thread = Thread(target=self._hang_up_now, args=(call,), name="hang-up", daemon=True)
            thread.start()
            call.hanging_up = thread
        call.stopped.set()
        call.answered.set()
        self._close_card()

    def stop(self) -> None:
        """Comme `hang_up`, en attendant que ce soit fait : Iris se ferme peut-être."""
        call = self._call
        if call is None:
            return
        self.hang_up()
        if call.hanging_up is not None:
            call.hanging_up.join()
        self._give_back()
        # Un programme à part : il resterait ouvert après Iris.
        call.voice.close()

    # ─── Le micro de la personne ──────────────────────────────────────────────

    def _give_back(self) -> None:
        """Remet son micro, et réessaie jusqu'à y arriver."""
        self._until_muted_again.stop()
        if self._devices.give_microphone_back():
            self._until_given_back.stop()
            self._is_told = False
        else:
            self._until_given_back.start()

    def _give_back_again(self) -> None:
        self._give_back()
        if not self._is_told and self._devices.is_left_muted():
            self._tell_left_muted()

    def _tell_left_muted(self) -> None:
        """Sans cela, elle serait muette dans tous ses appels sans savoir pourquoi."""
        self._is_told = True
        logger.warning("Le micro n'est pas encore remis.")
        self._show(MICROPHONE_LEFT, (_CLOSE, self._close_card))

    def _mute_again(self) -> None:
        with suppress(OSError):
            self._devices.mute_microphone()

    # ─── Sur le fil de l'appel ────────────────────────────────────────────────

    def _work(self, call: _Call) -> None:
        result = CallResult(CallEnd.NOT_READY)
        try:
            self._ear.write_down([])
            if call.stopped.is_set():
                result = CallResult(CallEnd.STOPPED)
                return
            call.voice.open()
            if self._devices.is_on_call():
                # Le sien : Iris lui couperait le micro, puis raccrocherait à sa place.
                result = CallResult(CallEnd.ALREADY_ON_CALL)
                return
            call.line = line = self._devices.open_line(call.stopped)
            try:
                result = self._hold(call, line)
            finally:
                line.close()
        except Exception as error:
            # Le type seul : le message peut réciter ce qui s'est dit.
            logger.error("Appel par l'IA interrompu : %s.", type(error).__name__)
        finally:
            # Quoi qu'il arrive : sans cela, le micro de la personne ne reviendrait pas.
            self._finished.emit(call, result)
            call.voice.close()
            self._ear.awake_for.discard(_NAME)
            self._ear.rest()

    def _hold(self, call: _Call, line: OpenLine) -> CallResult:
        """Attend que l'appel parte, le mène, et raccroche s'il le faut."""
        self._ready.emit(call)
        if not call.answered.wait(_DIAL_TIMEOUT_S):
            # L'appel partirait sans Iris.
            self._phone.stop()
            call.answered.set()
        result = CallResult(call.not_placed)
        if call.is_placed:
            tools = self._tools(call, line)
            try:
                result = hold_call(tools, call.errand, call.language, call.stopped)
            except Exception as error:
                logger.error("Iris n'entend ou ne parle plus : %s.", type(error).__name__)
                result = CallResult(CallEnd.BROKEN)
        if result.end in (CallEnd.DONE, CallEnd.AI_FAILED):
            call.stopped.wait(_GOODBYE_S)
        if call.stopped.is_set():
            result = CallResult(CallEnd.TAKEN_OVER if call.is_taken else CallEnd.STOPPED)
        if call.is_dialed and result.end not in _LEFT_TO_THE_PERSON:
            self._make_sure_it_ended(call)
        return result

    def _tools(self, call: _Call, line: CallLine) -> CallTools:
        return CallTools(
            line,
            write_down=lambda piece: self._ear.write_down([piece])[0],
            speak=lambda text: call.voice.say(spoken(text, call.language)),
            think=self._create_think(call.errand, call.language),
            on_turn=lambda turn: self._turned.emit(call, turn),
        )

    def _make_sure_it_ended(self, call: _Call) -> None:
        if call.hanging_up is not None:
            call.hanging_up.join()
        else:
            # Même si la ligne semble finie : l'appli a pu cacher son bouton un instant.
            self._end_call(call)

    def _hang_up_now(self, call: _Call) -> None:
        self._end_call(call)
        self._hung_up.emit(call)

    def _end_call(self, call: _Call) -> None:
        if self._devices.hang_up():
            return
        # L'autre a peut-être raccroché le premier : la ligne le sait.
        is_over = call.line is not None and call.line.is_over()
        call.is_still_on = self._phone.has_called and not is_over

    # ─── De retour sur le fil Qt ──────────────────────────────────────────────

    def _on_ready(self, call: _Call) -> None:
        if call.stopped.is_set():
            return
        self._until_given_back.stop()
        try:
            self._devices.mute_microphone()
        except OSError as error:
            logger.error("Micro non coupé : %s.", type(error).__name__)
            call.answered.set()
            return
        self._until_muted_again.start()
        # Avant : ouvrir l'appli peut laisser passer un clic sur « Annuler ».
        call.is_dialed, call.not_placed = True, CallEnd.NOT_CALLED
        if not call.dial():
            call.is_dialed = False
            call.answered.set()
        elif call.stopped.is_set():
            self._phone.stop()

    def _on_phone(self, is_placed: bool) -> None:
        call = self._call
        if call is None or not call.is_dialed or call.answered.is_set():
            return
        call.is_placed = is_placed
        # Iris n'a rien pressé : un appel en cours serait celui de la personne, pas à raccrocher.
        call.is_dialed = is_placed or self._phone.has_called
        call.answered.set()
        if is_placed:
            self._show(RINGING, (_TAKE_OVER, self.take_over), (_HANG_UP, self.hang_up))

    def _on_turned(self, call: _Call, turn: Turn) -> None:
        if call.stopped.is_set():
            return
        call.turns.append(turn)
        said = "\n\n".join(self._shown(one) for one in call.turns[-_SHOWN_TURNS:])
        buttons = (_TAKE_OVER, self.take_over), (_HANG_UP, self.hang_up)
        self._show((TALKING, _as_is(said)), *buttons)

    def _on_hung_up(self, call: _Call) -> None:
        """Sans attendre l'IA, qui répond peut-être encore."""
        self._give_back()
        if call.is_still_on:
            self._show(STILL_ON, (_CLOSE, self._close_card))

    def _on_finished(self, call: _Call, result: CallResult) -> None:
        self._give_back()
        logger.info("Appel par l'IA : %s.", result.end)
        if call.hanging_up is not None:
            # Déjà dit, dès que l'appel a été raccroché.
            pass
        elif call.is_still_on:
            self._show(STILL_ON, (_CLOSE, self._close_card))
        elif result.end is CallEnd.DONE:
            text = _as_is(result.text) or DONE_WITHOUT_RESULT
            self._show((DONE, text), (_CLOSE, self._close_card), is_kept=False)
        elif (problem := PROBLEMS.get(result.end)) is not None:
            texts = NOT_DONE, CALL_PROBLEMS[problem]
            self._show(texts, (_CLOSE, self._close_card), is_kept=False)
        QTimer.singleShot(_MICROPHONE_BACK_MS, self, partial(self._end, call, result))

    def _end(self, call: _Call, result: CallResult) -> None:
        self._call = None
        call.on_ended(result)

    # ─── La carte ─────────────────────────────────────────────────────────────

    def _shown(self, turn: Turn) -> str:
        who = "Iris" if turn.is_iris else self._name() or tr(_OTHER)
        words = one_line(turn.text, _SHOWN_CHARS)
        return tr(_SAID).format(who=one_line(who, _SHOWN_NAME_CHARS), words=words)

    def _name(self) -> str:
        return "" if self._call is None else self._call.errand.recipient.strip()

    def _show(
        self,
        texts: tuple[str, str],
        *buttons: tuple[str, Callable[[], None]],
        is_kept: bool = True,
    ) -> None:
        """Remplace la carte. Sans `is_kept`, elle se ferme toute seule."""
        self._until_closed.stop()
        if self._card is None:
            self._card = CornerCard()
        content = CardContent(*texts, _sections(buttons), topic=self._name() or tr(SOMEONE))
        self._card.show_card(content, screen_box())
        if not is_kept:
            self._until_closed.start()

    def _close_card(self) -> None:
        self._until_closed.stop()
        if self._card is not None:
            self._card.hide()


def _sections(buttons: Sequence[tuple[str, Callable[[], None]]]) -> tuple[CardSection, ...]:
    return (CardSection(tuple(CardAction(*button) for button in buttons)),)


def _as_is(text: str) -> str:
    """Le même texte sur la carte, qui remplace ce qui est entre accolades."""
    return text.replace("{", "{{").replace("}", "}}")
