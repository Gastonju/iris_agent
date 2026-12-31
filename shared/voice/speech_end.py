"""Sent quand quelqu'un a fini de parler, pour lui répondre sans lui couper la parole."""

from __future__ import annotations

from shared.voice.ear import BYTES_PER_S, PIECE_S, SAMPLE_BYTES, SAMPLE_RATE

_FRAME_S = 0.05
_FRAME_BYTES = int(_FRAME_S * SAMPLE_RATE) * SAMPLE_BYTES
# Silence qui termine une phrase. Plus court, Iris coupe quelqu'un qui cherche ses mots.
END_SILENCE_S = 0.7
# Plus court qu'un « oui » : un clic, un bruit de ligne.
_MIN_SPEECH_S = 0.15
# Gardé avant la voix, sinon la première syllabe manque.
_LEAD_S = 0.3
# Au-dessus du bruit de la ligne. Le plancher évite de prendre un silence parfait pour repère.
_TIMES_NOISE, _FLOOR = 3.0, 0.004
# Le bruit de la ligne se suit lentement quand il monte, tout de suite quand il baisse.
_NOISE_RISE = 0.02
_LOUDEST = 1.0


class SpeechEnd:
    """À nourrir avec le son, au format de l'oreille. Un objet par appel."""

    def __init__(self) -> None:
        """N'a encore rien entendu."""
        self._waiting = bytearray()
        self._heard = bytearray()
        self._noise = _FLOOR
        self._speech_s = self._silence_s = 0.0
        self._quietest = _LOUDEST

    @property
    def is_speaking(self) -> bool:
        """Quelqu'un parle, ou vient de se taire."""
        return self._speech_s >= _MIN_SPEECH_S

    @property
    def is_silent(self) -> bool:
        """Personne n'a parlé depuis la dernière phrase, assez longtemps pour qu'elle soit finie."""
        return not self.is_speaking and self._silence_s >= END_SILENCE_S

    def add(self, sound: bytes) -> list[bytes]:
        """Ajoute la suite. Rend les phrases finies, coupées à `PIECE_S` au plus."""
        self._waiting += sound
        ended: list[bytes] = []
        while len(self._waiting) >= _FRAME_BYTES:
            frame = bytes(self._waiting[:_FRAME_BYTES])
            del self._waiting[:_FRAME_BYTES]
            if (sentence := self._after(frame)) is not None:
                ended.append(sentence)
        return ended

    def forget(self) -> None:
        """Oublie ce qui est en cours, par exemple ce qui a été dit pendant qu'Iris parlait."""
        self._waiting.clear()
        self._start_again()

    def _after(self, frame: bytes) -> bytes | None:
        import numpy

        points = numpy.frombuffer(frame, numpy.float32)
        loudness = float(numpy.sqrt(numpy.square(points).mean()))
        self._heard += frame
        self._quietest = min(self._quietest, loudness)
        if loudness > max(_FLOOR, self._noise * _TIMES_NOISE):
            self._speech_s += _FRAME_S
            self._silence_s = 0.0
        else:
            step = 1.0 if loudness < self._noise else _NOISE_RISE
            self._noise += (loudness - self._noise) * step
            self._silence_s += _FRAME_S
        if not self.is_speaking:
            if self._silence_s >= _LEAD_S:
                self._speech_s, self._quietest = 0.0, _LOUDEST
                del self._heard[: -int(_LEAD_S * BYTES_PER_S)]
            return None
        is_long = len(self._heard) >= PIECE_S * BYTES_PER_S
        if self._silence_s < END_SILENCE_S and not is_long:
            return None
        if is_long:
            # Une voix reprend son souffle, un ventilateur jamais : ce qui n'a pas baissé une fois
            # en `PIECE_S` est le bruit de la pièce. Sans cela, Iris n'entendrait plus que lui.
            self._noise = max(self._noise, self._quietest)
        sentence = bytes(self._heard)
        self._start_again()
        return sentence

    def _start_again(self) -> None:
        self._heard.clear()
        self._speech_s = self._silence_s = 0.0
        self._quietest = _LOUDEST
