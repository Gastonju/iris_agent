"""Une conversation au téléphone, où Iris parle à la place de la personne.

Écouter, écrire, demander la réplique à l'IA, la dire, et recommencer. Bloquant : jamais sur le fil
Qt. Le temps se compte en secondes de son, et non à l'horloge.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from threading import Event
from typing import Protocol

from modules.autonomous_actions.use_cases.call_talk import (
    Errand,
    Reply,
    Turn,
    hello,
    is_answering,
    sorry,
    wait,
)
from shared.actions import StepProblem
from shared.ask_ai import AiError, AiProblem
from shared.voice.ear import BYTES_PER_S, PIECE_S
from shared.voice.phone_tone import is_tone
from shared.voice.speech_end import SpeechEnd

logger = logging.getLogger(__name__)

# Le téléphone sonne, puis passe à la messagerie, bien avant.
_ANSWER_S = 75.0
# « Attendez, je regarde mon agenda. »
_PATIENCE_S = 45.0
# Quelqu'un qui ne s'arrête plus, ou une radio.
_MAX_SPEECH_S = 60.0
# Dit pendant la fin de la phrase d'Iris : souvent le début de la réponse.
_OVERLAP_S = 1.0
# Au-delà, l'interlocuteur raccrocherait.
_MAX_WAIT_S = 20.0
# Réponses de l'IA jetées parce que l'autre parlait encore. Une annonce en boucle viderait sinon
# le quota de la journée ; après, Iris parle quand même.
_MAX_THROWN = 5


class CallLine(Protocol):
    """Le son de l'appel. Tout peut lever `OSError`."""

    def hear(self) -> bytes:
        """Tout ce qui est arrivé depuis la dernière fois, ou un peu de silence. Bloque un instant.

        Au format de l'oreille.
        """
        ...

    def forget(self, keep_s: float) -> None:
        """Oublie ce qui est arrivé, sauf la fin."""
        ...

    def play(self, sound: Iterable[bytes]) -> None:
        """Fait entendre la voix d'Iris, jusqu'au bout ou jusqu'à l'arrêt de l'appel."""
        ...

    def is_over(self) -> bool:
        """L'autre a raccroché. Faux tant qu'on n'en est pas sûr."""
        ...

    def has_sound(self) -> bool:
        """Un vrai son est déjà arrivé du téléphone, et pas seulement du vide."""
        ...


class CallEnd(StrEnum):
    """Comment un appel s'est terminé."""

    # Iris a fait ce qu'on lui demandait et a dit au revoir.
    DONE = "done"
    NO_ANSWER = "no_answer"
    # Rien n'est arrivé du téléphone : quelqu'un a peut-être répondu. À la personne de continuer.
    NOTHING_HEARD = "nothing_heard"
    # L'autre a raccroché, ou ne parle plus.
    CUT = "cut"
    AI_FAILED = "ai_failed"
    # Le son, la voix ou l'oreille ne marche plus : seule la personne peut continuer.
    BROKEN = "broken"
    # L'appli n'a pas lancé l'appel.
    NOT_CALLED = "not_called"
    # La voix, l'oreille ou le micro ne marche pas : personne n'a été appelé.
    NOT_READY = "not_ready"
    # La personne est déjà au téléphone.
    ALREADY_ON_CALL = "already_on_call"
    # La personne a pris l'appel, ou l'a arrêté.
    TAKEN_OVER = "taken_over"
    STOPPED = "stopped"


@dataclass(frozen=True)
class CallResult:
    """Ce qu'un appel a donné."""

    end: CallEnd
    # Une phrase, seulement si `end` est `DONE`.
    text: str = field(default="", repr=False)


# Ce que la fiche en dit. Les autres fins ont été voulues.
PROBLEMS = {
    CallEnd.NO_ANSWER: StepProblem.NO_ANSWER,
    CallEnd.NOTHING_HEARD: StepProblem.NOTHING_HEARD,
    CallEnd.CUT: StepProblem.CALL_CUT,
    CallEnd.AI_FAILED: StepProblem.AI_FAILED,
    CallEnd.BROKEN: StepProblem.CALL_BROKEN,
    CallEnd.NOT_CALLED: StepProblem.NOT_CALLED,
    CallEnd.NOT_READY: StepProblem.NOT_READY,
    CallEnd.ALREADY_ON_CALL: StepProblem.ALREADY_ON_CALL,
}


@dataclass(frozen=True)
class CallTools:
    """Ce dont la conversation se sert."""

    line: CallLine
    # L'oreille : écrit un morceau de `PIECE_S` secondes au plus.
    write_down: Callable[[bytes], str]
    # La voix d'Iris, au fur et à mesure.
    speak: Callable[[str], Iterable[bytes]]
    # La prochaine réplique. Lève `AiError`.
    think: Callable[[Sequence[Turn]], Reply]
    # Chaque phrase, dès qu'elle est dite ou entendue.
    on_turn: Callable[[Turn], None]


def hold_call(tools: CallTools, errand: Errand, language: str, stopped: Event) -> CallResult:
    """Mène l'appel, déjà lancé, jusqu'à l'au revoir. Ne raccroche pas.

    Args:
        tools: Le son, l'oreille, la voix et l'IA.
        errand: Pourquoi Iris appelle.
        language: Langue de l'appel (`fr` ou `en`).
        stopped: Levé pour se taire tout de suite.

    Raises:
        OSError, EarError, VoiceError: Iris ne peut plus entendre ou parler.
    """
    return _Conversation(tools, errand, language, stopped).hold()


class _Conversation:
    def __init__(self, tools: CallTools, errand: Errand, language: str, stopped: Event) -> None:
        self._tools, self._errand, self._language = tools, errand, language
        self._stopped = stopped
        self._speech = SpeechEnd()
        self._turns: list[Turn] = []
        self._spare = _MAX_THROWN

    def hold(self) -> CallResult:
        heard = self._listen(_ANSWER_S)
        if not heard:
            is_deaf = not (self._tools.line.has_sound() or self._tools.line.is_over())
            return self._ended(CallEnd.NOTHING_HEARD if is_deaf else CallEnd.NO_ANSWER)
        self._add(Turn(is_iris=False, text=heard))
        self._greet()
        while not self._is_finished():
            try:
                reply = self._reply()
            except AiError as error:
                self._say(sorry(self._errand.owner, self._language))
                logger.warning("L'IA n'a pas répondu pendant l'appel : %s.", error.problem)
                return self._ended(CallEnd.AI_FAILED)
            if reply is None:
                break
            self._say(reply.say)
            if reply.is_over:
                return self._ended(CallEnd.DONE, reply.result)
            heard = self._listen(_PATIENCE_S)
            if not heard:
                break
            self._answer(heard)
        return self._ended(CallEnd.CUT)

    def _ended(self, end: CallEnd, text: str = "") -> CallResult:
        return CallResult(CallEnd.STOPPED) if self._stopped.is_set() else CallResult(end, text)

    def _is_finished(self) -> bool:
        return self._stopped.is_set() or self._tools.line.is_over()

    def _add(self, turn: Turn) -> None:
        self._turns.append(turn)
        self._tools.on_turn(turn)

    def _answer(self, heard: str) -> None:
        self._add(Turn(is_iris=False, text=heard))
        if is_answering(heard):
            # Une annonce parlait avant, ou on vient de lui passer l'appel : à qui parle-t-il ?
            self._greet()

    # ─── Parler ───────────────────────────────────────────────────────────────

    def _greet(self) -> None:
        self._say(hello(self._errand.owner, self._language))

    def _reply(self) -> Reply | None:
        """La prochaine réplique, une fois que l'autre a vraiment fini. `None` : appel terminé."""
        while True:
            reply = self._thought()
            more = self._listen(0.0) if self._spare else ""
            if not more:
                return None if self._is_finished() else reply
            # Il cherchait ses mots : la réplique ne répond qu'au début.
            self._spare -= 1
            self._answer(more)

    def _thought(self) -> Reply:
        try:
            return self._tools.think(tuple(self._turns))
        except AiError as error:
            pause = error.retry_after_s
            if error.problem is not AiProblem.LIMIT_REACHED or not pause or pause > _MAX_WAIT_S:
                raise
            # La limite d'une minute, pas celle du jour : un seul nouvel essai, une fois passée.
            self._tools.line.play(self._tools.speak(wait(self._language)))
            if self._stopped.wait(pause):
                raise
        return self._tools.think(tuple(self._turns))

    def _say(self, text: str) -> None:
        if self._is_finished():
            return
        self._add(Turn(is_iris=True, text=text))
        self._tools.line.play(self._tools.speak(text))
        self._tools.line.forget(_OVERLAP_S)
        self._speech.forget()

    # ─── Écouter ──────────────────────────────────────────────────────────────

    def _listen(self, patience_s: float) -> str:
        """Ce que dit l'autre, jusqu'à ce qu'il se taise. Vide : rien, ou l'appel est terminé.

        Args:
            patience_s: Silence accepté avant ses premiers mots. Zéro : seulement s'il parle déjà.
        """
        words: list[str] = []
        waited_s = spoken_s = 0.0
        # Coupée parce qu'elle durait : la suite arrive.
        is_cut = False
        while not self._is_finished():
            sound = self._tools.line.hear()
            for piece in self._speech.add(sound):
                spoken_s += len(piece) / BYTES_PER_S
                is_cut = len(piece) >= PIECE_S * BYTES_PER_S
                if is_tone(piece):
                    # Ça sonne encore, ou c'est occupé.
                    continue
                if text := self._tools.write_down(piece).strip():
                    words.append(text)
            if self._speech.is_speaking and spoken_s < _MAX_SPEECH_S:
                continue
            if is_cut and not self._speech.is_silent and spoken_s < _MAX_SPEECH_S:
                continue
            waited_s += len(sound) / BYTES_PER_S
            if words or waited_s >= patience_s:
                break
        return " ".join(words) if not self._stopped.is_set() else ""
